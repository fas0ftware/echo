# Echo

![Version](https://img.shields.io/badge/version-0.1.0-blue)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)
![License](https://img.shields.io/badge/license-MIT-green)

A Telegram bot for a small business: it answers the questions that come every day and books appointments, day and night.
Named after the nymph who always answered. Speaks English or Turkish.

![A conversation with the bot](docs/chat.png)

## Try it without Telegram

```sh
git clone https://github.com/fas0ftware/echo && cd echo
python3 -m echobot example.toml chat
```

The whole conversation runs in your terminal: no token, no network, nothing kept.

## Run it

1. Copy `example.toml` to `echo.toml`: opening hours, services, questions and answers. `python3 -m echobot echo.toml check` explains mistakes.
2. Get a token from [@BotFather](https://t.me/BotFather) and put your own Telegram user number in `owners`.
3. `ECHO_TOKEN=... python3 -m echobot echo.toml run`

`python3 -m echobot --version` prints the installed version; it needs no settings file.

## What it does

- **Bookings** with buttons: service, day, time, name, phone. Only times that are really free are offered, and the last check
  and the write are one step, so two people never get the same slot.
- **Questions** are matched by word beginnings with folded letters (`FİYATLARINIZ` finds `fiyat`). No AI service: no cost per message, and
  it can only say what you wrote. What it does not know goes to the owner.
- A question in the middle of a booking gets its answer, and the booking goes on.
- **Customers** see and cancel their own bookings and get a reminder the day before.
- **The owner** gets new bookings and cancellations, and has `/today`, `/tomorrow`, `/close 2026-12-31`, `/open 2026-12-31`
  (`/bugun`, `/yarin`, `/kapat`, `/ac`).

## Kept safe

- The token comes only from the environment and never appears in an error or a log.
- Names and phone numbers stay in one local SQLite file only you can read, and are deleted 30 days after the visit (`keep_days`).
- At most 3 open bookings per person and 20 messages a minute; groups and other bots are ignored.
- Long polling: nothing on your side listens on the internet.

## Tests

```sh
pip install -r requirements-dev.txt
python -m pytest -q
```

## Roadmap

- More than one person taking appointments.
- Calendar file (.ics) for the owner.

## License

MIT
