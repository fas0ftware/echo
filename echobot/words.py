"""Everything the bot says."""

DAY_NAMES = {"en": ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"), "tr": ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")}

WORDS = {
    "en": {"book": "Book", "mine": "My bookings", "hours": "Opening hours", "prices": "Services", "back": "Stop", "yes": "Yes, book it",
           "hello": "Hello, this is {name}. Ask me anything, or pick one:", "which": "Which service?", "staff": "Who would you like?", "anyone": "Anyone", "busy": "{who} has no free time in the next days.", "day": "Which day?", "time": "What time on {day}?",
           "name": "Your name?", "phone": "A phone number we can reach you on?", "bad_phone": "That does not look like a phone number. Try 0555 123 45 67.",
           "check": "{service}\n{when}\n{who}, {phone}\n\nShall I book it?", "done": "Booked: {service}, {when}. See you then!",
           "taken": "Someone just took that time. Please choose again.", "many": "You already have {n} bookings. Cancel one first.",
           "full": "There is no free time in the next days. Please try again later.", "pick": "Please pick one of the buttons.", "stopped": "All right, stopped.",
           "none": "You have no bookings.", "list": "Your bookings (press to cancel):", "cancel": "Cancel", "cancelled": "Cancelled: {service}, {when}.",
           "unknown": "I am not sure about that. I passed your question on; you can also pick one of these:",
           "unknown_alone": "I am not sure about that. You can pick one of these:", "slow": "One moment please, that is a lot of messages.",
           "closed": "closed", "remind": "Reminder: {service}, {when}. To cancel, open “My bookings”.", "o_new": "New booking: {service}, {when}\n{who}, {phone}",
           "o_gone": "Cancelled by the customer: {service}, {when}\n{who}, {phone}", "o_ask": "Question I could not answer, from {who}:\n{text}",
           "o_none": "{day}: no bookings.", "o_help": "/today /tomorrow\n/close 2026-12-31\n/open 2026-12-31\n/calendar", "o_closed": "{day} is closed to new bookings. Already booked: {n}",
           "o_open": "{day} is open again.", "o_staff": "One person: add the name, as in {example}", "o_away": "{who} is away on {day}. Already booked: {n}",
           "o_back": "{who} is back on {day}.", "o_file": "Coming bookings: {n}. Open the file to add them to your calendar.", "someone": "someone"},
    "tr": {"book": "Randevu al", "mine": "Randevularım", "hours": "Çalışma saatleri", "prices": "Hizmetler", "back": "Vazgeç", "yes": "Evet, ayır",
           "hello": "Merhaba, burası {name}. Bana soru sorabilir ya da birini seçebilirsin:", "which": "Hangi hizmet?", "staff": "Kimden almak istersin?", "anyone": "Fark etmez", "busy": "Önümüzdeki günlerde {who} dolu.", "day": "Hangi gün?",
           "time": "{day} saat kaçta?", "name": "Adın?", "phone": "Sana ulaşabileceğimiz bir telefon numarası?",
           "bad_phone": "Bu bir telefon numarasına benzemiyor. 0555 123 45 67 gibi yaz.", "check": "{service}\n{when}\n{who}, {phone}\n\nAyırayım mı?",
           "done": "Randevun hazır: {service}, {when}. Görüşmek üzere!", "taken": "O saati az önce başkası aldı. Lütfen yeniden seç.",
           "many": "Zaten {n} randevun var. Önce birini iptal et.", "full": "Önümüzdeki günlerde boş saat yok. Lütfen daha sonra dene.",
           "pick": "Lütfen düğmelerden birini seç.", "stopped": "Tamam, vazgeçtik.", "none": "Randevun yok.", "list": "Randevuların (iptal için bas):",
           "cancel": "İptal", "cancelled": "İptal edildi: {service}, {when}.",
           "unknown": "Bundan emin değilim. Sorunu ilettim; istersen bunlardan birini seç:", "unknown_alone": "Bundan emin değilim. Bunlardan birini seçebilirsin:",
           "slow": "Bir dakika lütfen, çok mesaj geldi.", "closed": "kapalı", "remind": "Hatırlatma: {service}, {when}. İptal için “Randevularım”a bas.",
           "o_new": "Yeni randevu: {service}, {when}\n{who}, {phone}", "o_gone": "Müşteri iptal etti: {service}, {when}\n{who}, {phone}",
           "o_ask": "Cevaplayamadığım soru, soran {who}:\n{text}", "o_none": "{day}: randevu yok.", "o_help": "/bugun /yarin\n/kapat 2026-12-31\n/ac 2026-12-31\n/takvim",
           "o_closed": "{day} yeni randevuya kapandı. Önceden alınmış: {n}", "o_open": "{day} yeniden açık.", "o_staff": "Tek kişi için adını ekle: {example}", "o_away": "{day} günü {who} yok. Önceden alınmış: {n}",
           "o_back": "{day} günü {who} çalışıyor.", "o_file": "{n} randevu. Takvimine eklemek için dosyayı aç.", "someone": "biri"},
}
