import json
import sqlite3
import stat
import threading
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from echobot import __main__ as cli, __version__
from echobot.book import Book
from echobot.calendar import ics
from echobot.config import ConfigError, load, parse
from echobot.match import answer, fold
from echobot.talk import PER_MINUTE, Reply, Talk
from echobot.telegram import Telegram, TelegramError, message_of, run
from echobot.words import WORDS

EXAMPLE = Path(__file__).parent.parent / "example.toml"
OWNER = 99
NOW = datetime(2026, 12, 21, 7, 0, tzinfo=timezone.utc)     # Monday 10:00 in Istanbul
TOKEN = "123456:" + "x" * 35


def config(**change):
    return parse({"name": "Barber", "timezone": "Europe/Istanbul", "owners": [OWNER], "days_ahead": 7,
                  "hours": {"mon": "09:00-12:00, 13:00-15:00", "tue": "09:00-10:00"},
                  "services": [{"name": "Cut", "minutes": 30, "price": "400"}, {"name": "Long", "minutes": 60}],
                  "faq": [{"ask": ["where are you", "address"], "answer": "Main street"}]} | change)


@pytest.fixture
def talk():
    c = config()
    return Talk(c, Book(":memory:", c))


def say(talk, *texts, chat=1, now=NOW):
    for t in texts:
        out = talk.hear(chat, "Ada", t, now)
    return out


def flat(reply):
    return [b for row in reply.buttons for b in row]


def test_a_whole_booking(talk):
    assert "Barber" in say(talk, "/start")[0].text
    assert flat(say(talk, "Book")[0]) == ["Cut", "Long", "Stop"]
    assert flat(say(talk, "cut")[0]) == ["Mon 21.12", "Tue 22.12", "Mon 28.12", "Stop"]
    assert flat(say(talk, "Mon 21.12")[0]) == ["11:00", "11:30", "13:00", "13:30", "14:00", "14:30", "Stop"], "an hour's notice, no lunch"
    out = say(talk, "13:00", "Ada L", "0555 123 45 67")
    assert "Mon 21.12 13:00" in out[0].text and "05551234567" in out[0].text
    done = say(talk, "Yes, book it")
    assert done[0].text.startswith("Booked") and done[1].chat == OWNER and "Ada L" in done[1].text
    assert "13:00" not in flat(say(talk, "Book", "Cut", "Mon 21.12", chat=2)[0])
    assert "Ada L" in say(talk, "/today", chat=OWNER)[0].text


def test_two_people_one_slot(talk):
    for chat in (1, 2):
        say(talk, "Book", "Cut", "Mon 21.12", "13:00", "N", "05551234567", chat=chat)
    assert say(talk, "Yes, book it", chat=1)[0].text.startswith("Booked")
    second = say(talk, "Yes, book it", chat=2)[0]
    assert "just took" in second.text and "13:30" in flat(second) and "13:00" not in flat(second)


def test_long_services_do_not_overlap(talk):
    long, t = talk.c.services[1], datetime(2026, 12, 21, 13, 30, tzinfo=talk.c.zone)
    assert talk.book.add(1, long, t, "a", "1", NOW) == ("", "")
    times = [f"{x:%H:%M}" for x in talk.book.free(talk.c.services[0], t.date(), NOW)]
    assert times == ["11:00", "11:30", "13:00", "14:30"]
    assert [f"{x:%H:%M}" for x in talk.book.free(long, t.date(), NOW)] == ["11:00"]


def test_only_your_own_can_be_cancelled(talk):
    say(talk, "Book", "Cut", "Mon 21.12", "13:00", "N", "05551234567", "Yes, book it")
    button = flat(say(talk, "My bookings")[0])[0]
    assert button.startswith("Cancel #1")
    assert "no bookings" in say(talk, button, chat=2)[0].text
    out = say(talk, button)
    assert out[0].text.startswith("Cancelled") and out[1].chat == OWNER
    assert "no bookings" in say(talk, "My bookings")[0].text


def test_limits(talk):
    for i, t in enumerate(("11:30", "13:00", "14:00")):
        say(talk, "Book", "Cut", "Mon 21.12", t, "N", "05551234567", "Yes, book it", now=NOW + timedelta(minutes=i))
    assert "already have 3" in say(talk, "Book", now=NOW + timedelta(minutes=5))[0].text
    out = [talk.hear(5, "x", "address", NOW) for _ in range(PER_MINUTE + 5)]
    assert [len(o) for o in out[-5:]] == [1, 0, 0, 0, 0] and "moment" in out[-5][0].text
    assert talk.hear(5, "x", "address", NOW + timedelta(minutes=2))[0].text == "Main street"


def test_wrong_answers_ask_again(talk):
    say(talk, "Book")
    assert "pick one" in say(talk, "Haircut?")[0].text
    say(talk, "Cut")
    assert say(talk, "what is your address")[0].text.startswith("Main street\n\nWhich day")
    say(talk, "Tue 22.12", "09:30")
    assert say(talk, "12345")[0].text == "Your name?"
    assert "phone" in say(talk, "Ada", "call me")[0].text
    assert say(talk, "Stop")[0].text == "All right, stopped."
    assert talk.open == {}


def test_unknown_questions_reach_the_owner(talk):
    out = say(talk, "do you sell bicycles")
    assert out[1].chat == OWNER and "bicycles" in out[1].text
    assert len(say(talk, "bicycles", chat=OWNER)) == 1
    assert len(say(talk, "")) == 1, "a photo or a sticker bothers nobody"


def test_owner_commands_are_only_for_the_owner(talk):
    assert "Ask me" not in say(talk, "/close 2026-12-22", chat=OWNER)[0].text
    assert talk.book.is_closed(date(2026, 12, 22))
    assert say(talk, "/open 2026-12-22", chat=1)[0].text.startswith("I am not sure")
    assert talk.book.is_closed(date(2026, 12, 22))
    say(talk, "/open 2026-12-22", chat=OWNER)
    assert not talk.book.is_closed(date(2026, 12, 22))
    assert "/close" in say(talk, "/close soon", chat=OWNER)[0].text


def test_reminder_comes_once(talk):
    say(talk, "Book", "Cut", "Tue 22.12", "09:30", "N", "05551234567", "Yes, book it")
    assert [r.chat for r in talk.reminders(NOW)] == [1] and talk.reminders(NOW) == []
    say(talk, "Book", "Cut", "Mon 21.12", "13:00", "N", "05551234567", "Yes, book it")
    assert talk.reminders(NOW) == [], "booked for today: the confirmation is enough"
    assert talk.book.forget_old(NOW + timedelta(days=20)) == 0 and talk.book.forget_old(NOW + timedelta(days=40)) == 2


@pytest.mark.parametrize("text,want", [("Fiyatlarınız ne kadar?", "P"), ("FİYAT", "P"), ("adresınız nerede", "A"), ("kaça açılıyorsunuz", None),
                                       ("park yeri", "K"), ("parkur", None), ("", None), ("?!", None)])
def test_matching_turkish(text, want):
    faq = [(["fiyat", "ücret ne kadar"], "P"), (["adres", "neredesiniz"], "A"), (["park yeri var mı"], "K")]
    assert answer(text, faq) == want


def test_fold():
    assert fold("İIıi ŞĞÜÖÇ") == "iiii sguoc"


@pytest.mark.parametrize("change", [{"name": ""}, {"lang": "de"}, {"timezone": "Mars/Base"}, {"timezone": "../../etc/passwd"}, {"owners": ["me"]},
                                    {"hours": {"monday": "9-5"}}, {"hours": {"mon": "18:00-09:00"}}, {"hours": {"mon": "25:00-26:00"}},
                                    {"hours": {"mon": "09:00-12:00, 11:00-13:00"}}, {"services": [{"name": "x", "minutes": 0}]}, {"services": "x"},
                                    {"services": [{"name": "x", "minutes": 5}, {"name": "X", "minutes": 5}]}, {"faq": [{"ask": "x", "answer": "y"}]}])
def test_bad_settings_are_explained(change):
    with pytest.raises(ConfigError):
        config(**change)


def test_example_and_words():
    assert len(load(EXAMPLE).services) == 2 and WORDS["en"].keys() == WORDS["tr"].keys()
    for lang in WORDS:
        c = config(lang=lang)
        t, w = Talk(c, Book(":memory:", c)), WORDS[lang]
        first = flat(say(t, w["book"], "Cut")[0])[0]
        assert say(t, first, "13:00", "Ada", "05551234567", w["yes"])[0].text == w["done"].format(service="Cut", when=f"{first} 13:00")


def test_book_file_is_private(tmp_path):
    f = tmp_path / "echo.db"
    Book(f, config())
    assert stat.S_IMODE(f.stat().st_mode) == 0o600


def test_only_private_messages_from_people():
    ok = {"update_id": 1, "message": {"chat": {"id": 5, "type": "private"}, "from": {"first_name": "A"}, "text": "hi"}}
    assert message_of(ok) == (5, "A", "hi")
    for bad in (None, {}, {"message": 5}, {"message": {"chat": {"id": 5, "type": "group"}}}, {"message": {"chat": {"id": "5", "type": "private"}}},
                {"message": {"chat": {"id": 5, "type": "private"}, "from": {"is_bot": True}}}):
        assert message_of(bad) is None


@pytest.fixture
def server():
    seen, answers = [], {}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            method = self.path.split("/")[-1]
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            body = json.loads(raw) if self.headers["Content-Type"] == "application/json" else raw
            seen.append((method, body))
            queue = answers.get(method, [])
            code, data = queue.pop(0) if queue else (200, {"ok": True, "result": []})
            raw = json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, args=(0.05,), daemon=True).start()
    yield Telegram(TOKEN, f"http://127.0.0.1:{s.server_address[1]}"), seen, answers
    s.shutdown()
    s.server_close()


def test_the_loop(server, talk):
    bot, seen, answers = server
    msg = {"update_id": 7, "message": {"chat": {"id": 1, "type": "private"}, "text": "address"}}
    answers["getUpdates"] = [(502, {}), (200, {"ok": True, "result": [msg]})]
    answers["sendMessage"] = [(429, {"description": "slow", "parameters": {"retry_after": 3}}), (200, {"ok": True})]
    log, naps = [], []
    run(bot, talk, log=log.append, sleep=naps.append, clock=lambda: NOW, rounds=3)
    assert naps == [2, 3] and [m for m, _ in seen].count("sendMessage") == 2
    assert seen[-1][1]["offset"] == 8 and "parse_mode" not in seen[2][1]
    assert TOKEN not in " ".join(log)
    answers["getUpdates"] = [(401, {"description": "Unauthorized"})]
    with pytest.raises(TelegramError, match="refused the token"):
        run(bot, talk, rounds=1)


def test_token_never_shows():
    bot = Telegram(TOKEN, "http://127.0.0.1:1")
    with pytest.raises(TelegramError) as e:
        bot.send(Reply(1, "x"))
    assert TOKEN not in str(e.value) and TOKEN[7:] not in repr(e.value)
    with pytest.raises(TelegramError) as e:
        Telegram("my-secret")
    assert "my-secret" not in str(e.value)


def test_command_line(capsys, monkeypatch):
    assert cli.main([str(EXAMPLE), "check"]) == 0
    lines = iter(["1", "1", "1"])
    monkeypatch.setattr("builtins.input", lambda _: next(lines, None) or (_ for _ in ()).throw(EOFError))
    assert cli.main([str(EXAMPLE), "chat"]) == 0 and "Which day?" in capsys.readouterr().out
    monkeypatch.delenv("ECHO_TOKEN", raising=False)
    assert cli.main([str(EXAMPLE), "run"]) == 1


STAFF = [{"name": "Ayşe", "services": ["cut"]}, {"name": "Bo", "hours": {"mon": "11:00-13:30"}}]
BOOK_1 = ("0555 123 45 67", "Yes, book it")


@pytest.fixture
def team():
    c = config(staff=STAFF)
    return Talk(c, Book(":memory:", c))


def test_each_person_has_their_own_times(team):
    assert flat(say(team, "Book", "Cut")[0]) == ["Anyone", "Ayşe", "Bo", "Stop"]
    assert flat(say(team, "Bo")[0]) == ["Mon 21.12", "Mon 28.12", "Stop"], "Bo does not work on Tuesday"
    assert flat(say(team, "Mon 21.12")[0]) == ["11:00", "11:30", "13:00", "Stop"], "own hours, inside the opening hours"
    done = say(team, "13:00", "N", *BOOK_1)
    assert "Cut (Bo)" in done[0].text and "Cut (Bo)" in done[1].text
    assert "13:00" in flat(say(team, "Book", "Cut", "ayse", "Mon 21.12", chat=2)[0]), "the other one is still free"
    assert "13:00" not in flat(say(team, "Book", "Cut", "Bo", "Mon 21.12", chat=3)[0])
    assert flat(say(team, "Book", "Long", chat=4)[0])[0] == "Mon 21.12", "only Bo does it: nothing to choose"


def test_anyone_gets_the_person_with_the_emptier_day(team):
    book, cut, zone = team.book, team.c.services[0], team.c.zone
    at = [datetime(2026, 12, 21, h, m, tzinfo=zone) for h, m in ((11, 0), (11, 30), (13, 0))]
    assert [book.add(i, cut, t, "n", "1", NOW)[1] for i, t in enumerate(at)] == ["Ayşe", "Bo", "Ayşe"]
    assert book.add(8, cut, at[0], "n", "1", NOW) == ("", "Bo")
    assert book.add(9, cut, at[0], "n", "1", NOW) == ("taken", ""), "both are busy"
    assert at[0] not in book.free(cut, at[0].date(), NOW)


def test_one_person_can_be_away(team):
    monday = date(2026, 12, 21)
    assert "Bo is away on Mon 21.12" in say(team, "/close 2026-12-21 bo", chat=OWNER)[0].text
    cut = team.c.services[0]
    assert not team.book.free(cut, monday, NOW, "Bo") and team.book.free(cut, monday, NOW) and not team.book.is_closed(monday)
    say(team, "/close 2026-12-28 BO", chat=OWNER)
    full = say(team, "Book", "Cut", "Bo")[0]
    assert full.text.startswith("Bo has no free time") and "Ayşe" in flat(full)
    assert "is back" in say(team, "/open 2026-12-21 bo", chat=OWNER)[0].text and team.book.free(cut, monday, NOW, "Bo")
    assert "/close 2026-12-31 Ayşe" in say(team, "/close 2026-12-21 nobody", chat=OWNER)[0].text
    assert not team.book.is_closed(monday), "a wrong name must not close the whole day"


@pytest.mark.parametrize("staff", ["x", [{"name": ""}], [{"name": "A"}, {"name": "a"}], [{"name": "Anyone"}], [{"name": "A", "services": ["Paint"]}],
                                   [{"name": "A", "services": ["Cut"]}], [{"name": "A", "hours": {"monday": "9-5"}}], [{"name": "A", "hours": 5}]])
def test_bad_staff_is_explained(staff):
    with pytest.raises(ConfigError, match="staff"):
        config(staff=staff)


def test_a_book_from_version_0_1(tmp_path):
    f, at = tmp_path / "echo.db", datetime(2026, 12, 21, 13, 0, tzinfo=config().zone)
    old = sqlite3.connect(f)
    old.execute("CREATE TABLE bookings (id INTEGER PRIMARY KEY, chat INTEGER NOT NULL, service TEXT NOT NULL, start INTEGER NOT NULL, "
                "finish INTEGER NOT NULL, name TEXT NOT NULL, phone TEXT NOT NULL, reminded INTEGER NOT NULL DEFAULT 0)")
    old.execute("INSERT INTO bookings VALUES (1, 1, 'Cut', ?, ?, 'N', '1', 0)", (int(at.timestamp()), int(at.timestamp()) + 1800))
    old.commit()
    old.close()
    for _ in range(2):          # opening it again changes nothing
        book = Book(f, config(staff=STAFF))
    assert [b["staff"] for b in book.on(at.date())] == [""]
    assert at not in book.free(book.c.services[0], at.date(), NOW), "nobody knows whose it is, so everybody is busy"


def unfold(raw):
    return raw.decode().replace("\r\n ", "").split("\r\n")


def test_calendar_file():
    b = {"id": 3, "start": 1798020000, "finish": 1798021800, "service": "Cut; wash", "staff": "Ayşe", "name": "Ünal, " + "ş" * 60, "phone": "+90555"}
    raw = ics("Bar\nber", [b], NOW)
    assert all(len(x) <= 75 for x in raw.split(b"\r\n")) and raw.endswith(b"END:VCALENDAR\r\n") and b"\n" not in raw.replace(b"\r\n", b"")
    lines = unfold(raw)
    assert "SUMMARY:Cut\\; wash (Ayşe): Ünal\\, " + "ş" * 60 in lines and "X-WR-CALNAME:Bar\\nber" in lines
    assert "DTSTART:20261223T100000Z" in lines and "DTEND:20261223T103000Z" in lines and "UID:3-1798020000@echobot" in lines


def test_owner_asks_for_the_calendar(team, server):
    assert say(team, "/calendar", chat=OWNER)[0].file is None
    say(team, "Book", "Cut", "Bo", "Mon 21.12", "13:00", "Ada L", *BOOK_1)
    assert say(team, "/calendar ayse", chat=OWNER)[0].file is None
    assert all(r.file is None for r in say(team, "/calendar", chat=1)), "a customer never gets the list"
    reply = say(team, "/calendar bo", chat=OWNER)[0]
    assert "SUMMARY:Cut (Bo): Ada L" in unfold(reply.file[1])
    bot, seen, _ = server
    bot.send(reply)
    method, body = seen[-1]
    assert method == "sendDocument" and reply.file[1] in body and b'name="chat_id"\r\n\r\n99\r\n' in body and b'filename="bookings.ics"' in body


def test_calendar_from_the_command_line(tmp_path, capsys):
    db, out = tmp_path / "echo.db", tmp_path / "b.ics"
    assert cli.main([str(EXAMPLE), "ics", "--db", str(db), "--out", str(out)]) == 1 and not db.exists()
    Book(db, load(EXAMPLE))
    out.write_text("old")
    out.chmod(0o644)
    assert cli.main([str(EXAMPLE), "ics", "--db", str(db), "--out", str(out)]) == 0 and "0 bookings" in capsys.readouterr().out
    assert stat.S_IMODE(out.stat().st_mode) == 0o600 and out.read_bytes().startswith(b"BEGIN:VCALENDAR")


def test_version_needs_no_config(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--version"])
    assert e.value.code == 0
    assert capsys.readouterr().out == f"echobot {__version__}\n"
