from __future__ import annotations

SUPPORTED_LANGUAGES = {
    "en": "English",
    "fa": "فارسی",
    "ru": "Русский",
    "zh": "中文",
}

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "welcome": "Welcome! I'm your assistant. Let's get you set up.",
        "pick_language": "Please pick your language:",
        "language_set": "Great — we'll continue in English.",
        "consent_prompt": (
            "*Privacy notice:* your messages with this assistant are visible to the "
            "admin who operates it. By tapping *I agree*, you consent to this."
        ),
        "btn_agree": "I agree",
        "btn_decline": "I do not agree",
        "consent_declined": "No problem. You can come back later — just send /start.",
        "ask_name": "What should I call you?",
        "ask_timezone": (
            "What's your timezone? Send it like `Asia/Dubai`, `America/Los_Angeles`, "
            "or a city name and I'll try."
        ),
        "invalid_timezone": "Hmm, I couldn't recognize that timezone. Try a name like `Europe/London`.",
        "ask_birth_date": (
            "Now a fun part — I can send you a personalized daily astrology hint "
            "alongside your brief.\n\n"
            "What's your *birth date*? Send it as `YYYY-MM-DD` or `DD/MM/YYYY` "
            "(e.g. `1991-07-23`). Type `skip` if you'd rather not share."
        ),
        "invalid_birth_date": (
            "I couldn't parse that date. Try `YYYY-MM-DD` or `DD/MM/YYYY`, "
            "like `1991-07-23` or `23/07/1991`. Or type `skip`."
        ),
        "birth_date_saved": "Got it — {date}. That makes you {emoji} *{sign}*.",
        "ask_birth_time": (
            "And your *time of birth* (HH:MM, 24h)? This helps with more precise "
            "hints later. Type `skip` if unknown."
        ),
        "invalid_birth_time": (
            "I couldn't parse that time. Try 24h format like `14:30` or `07:45`. "
            "Or type `skip`."
        ),
        "ask_birth_city": (
            "Lastly, your *city of birth*? Just the name is fine "
            "(e.g. `Tehran`, `Dubai`). Type `skip` to skip."
        ),
        "birth_city_saved": "Noted — {city}.",
        "birth_city_saved_no_geo": "Saved as `{city}` (couldn't geocode, but that's OK).",
        "birth_info_skipped": "No problem — I'll skip the astrology section. You can set it up later with /astrology.",
        "pending_approval": (
            "Thanks {name}! Your account is pending admin approval. "
            "You'll get a message here once you're approved."
        ),
        "admin_notified_new_user": "👤 New user pending: {name} (@{username}, id={tid})",
        "approved": "✅ You're approved! Send me a message to get started.",
        "blocked": "Your account is blocked. Contact the admin if this is a mistake.",
        "not_approved_yet": "Your account hasn't been approved yet. Hang tight.",
        "help": (
            "I can help with:\n"
            "• /tasks — list your tasks\n"
            "• /reminders — list your active reminders\n"
            "• /today — your daily brief\n"
            "• /horoscope — today's astrology hint\n"
            "• /astrology — set up or change your birth info\n"
            "• /language — change language\n"
            "• /help — show this message\n"
            "\nOr just chat with me naturally — I can add tasks, set reminders, "
            "remember things about you, place calls, and search the web."
        ),
        "thinking": "Thinking...",
        "transcribing": "🎙️ Transcribing your voice message...",
        "transcript_heading": "💬 I heard:",
        "transcription_empty": "I couldn't hear any speech in that. Try again?",
        "transcription_disabled": "Voice transcription isn't configured yet. Please send text for now.",
        "error_generic": "Something went wrong on my end. Try again?",
        "horoscope_header": "{emoji} *{sign}* — {date}",
        "horoscope_unavailable": "Today's horoscope feed is unreachable. Try again in a bit.",
        "horoscope_no_sign": (
            "I don't know your sign yet. Send /astrology to share your birth date."
        ),
        "astrology_menu": (
            "Astrology settings\n"
            "• Sign: {sign_line}\n"
            "• Birth date: {date_line}\n"
            "• Birth time: {time_line}\n"
            "• Birth city: {city_line}\n"
            "• Daily hint: {enabled_line}\n\n"
            "Send `reset` to re-enter all birth info from scratch, "
            "`off` to disable daily hints, `on` to re-enable."
        ),
        "astrology_reset": "OK, let's re-do the astrology setup.",
        "astrology_disabled": "Daily astrology hints disabled. Send /astrology to turn them back on.",
        "astrology_enabled_msg": "Daily astrology hints enabled.",
    },
    "fa": {
        "welcome": "خوش آمدید! من دستیار شما هستم. بیایید شما را تنظیم کنیم.",
        "pick_language": "لطفاً زبان خود را انتخاب کنید:",
        "language_set": "عالی — به فارسی ادامه می‌دهیم.",
        "consent_prompt": (
            "*اطلاعیه حریم خصوصی:* پیام‌های شما با این دستیار برای ادمینی که آن را اداره می‌کند قابل مشاهده است. "
            "با زدن *موافقم*، با این موضوع موافقت می‌کنید."
        ),
        "btn_agree": "موافقم",
        "btn_decline": "موافق نیستم",
        "consent_declined": "مشکلی نیست. بعداً می‌توانید برگردید — فقط /start را بفرستید.",
        "ask_name": "چه اسمی صدایتان کنم؟",
        "ask_timezone": (
            "منطقه‌ی زمانی شما چیست؟ مثلاً `Asia/Dubai` یا `Asia/Tehran` بفرستید، "
            "یا نام شهرتان را بگویید تا حدس بزنم."
        ),
        "invalid_timezone": "این منطقه‌ی زمانی را نشناختم. چیزی مثل `Asia/Tehran` امتحان کنید.",
        "ask_birth_date": (
            "یک بخش جذاب — می‌توانم هر روز کنار خلاصه‌ی روزانه، یک نکته‌ی طالع‌بینی شخصی‌سازی‌شده هم بفرستم.\n\n"
            "*تاریخ تولد* شما چیست؟ مثل `1991-07-23` یا `23/07/1991` بفرستید. "
            "برای رد شدن `skip` تایپ کنید."
        ),
        "invalid_birth_date": (
            "تاریخ را نفهمیدم. فرمت `YYYY-MM-DD` یا `DD/MM/YYYY` مثل `1991-07-23` امتحان کنید. "
            "یا `skip` بنویسید."
        ),
        "birth_date_saved": "گرفتم — {date}. پس شما {emoji} *{sign}* هستید.",
        "ask_birth_time": (
            "و *ساعت تولد* (فرمت ۲۴ ساعته، HH:MM)? این برای نکات دقیق‌تر بعدی کمک می‌کند. "
            "اگر نمی‌دانید `skip` بنویسید."
        ),
        "invalid_birth_time": (
            "ساعت را نفهمیدم. فرمت ۲۴ ساعته مثل `14:30` یا `07:45`. یا `skip` بنویسید."
        ),
        "ask_birth_city": (
            "در آخر، *شهر تولد* شما کجاست؟ فقط نام کافی است "
            "(مثل `Tehran`، `Dubai`). برای رد شدن `skip` بنویسید."
        ),
        "birth_city_saved": "ثبت شد — {city}.",
        "birth_city_saved_no_geo": "به صورت `{city}` ذخیره شد (مختصات پیدا نشد ولی ایرادی ندارد).",
        "birth_info_skipped": "مشکلی نیست — بخش طالع‌بینی رد می‌شود. بعداً با /astrology می‌توانید تنظیم کنید.",
        "pending_approval": (
            "ممنون {name}! حساب شما در انتظار تأیید ادمین است. "
            "به محض تأیید، اینجا پیامی دریافت می‌کنید."
        ),
        "admin_notified_new_user": "👤 کاربر جدید در انتظار: {name} (@{username}، شناسه={tid})",
        "approved": "✅ شما تأیید شدید! پیامی بفرستید تا شروع کنیم.",
        "blocked": "حساب شما مسدود است. اگر اشتباه است با ادمین تماس بگیرید.",
        "not_approved_yet": "حساب شما هنوز تأیید نشده. کمی صبر کنید.",
        "help": (
            "می‌توانم کمک کنم با:\n"
            "• /tasks — فهرست کارهای شما\n"
            "• /reminders — یادآوری‌های فعال شما\n"
            "• /today — خلاصه‌ی روزانه\n"
            "• /horoscope — نکته‌ی طالع‌بینی امروز\n"
            "• /astrology — تنظیم یا تغییر اطلاعات تولد\n"
            "• /language — تغییر زبان\n"
            "• /help — این پیام\n"
            "\nیا فقط با من طبیعی صحبت کنید — می‌توانم کار اضافه کنم، "
            "یادآور بگذارم، چیزهایی را به یاد بسپارم، تماس بگیرم و وب را جستجو کنم."
        ),
        "thinking": "در حال فکر کردن...",
        "transcribing": "🎙️ در حال تبدیل صدای شما به متن...",
        "transcript_heading": "💬 شنیدم:",
        "transcription_empty": "صدایی نشنیدم. دوباره امتحان کنید؟",
        "transcription_disabled": "تبدیل صدا هنوز تنظیم نشده. فعلاً متن بفرستید.",
        "error_generic": "یک خطایی در سمت من رخ داد. دوباره امتحان کنید؟",
        "horoscope_header": "{emoji} *{sign}* — {date}",
        "horoscope_unavailable": "فید طالع‌بینی امروز در دسترس نیست. کمی بعد دوباره امتحان کنید.",
        "horoscope_no_sign": "هنوز برج شما را نمی‌دانم. با /astrology تاریخ تولدتان را بفرستید.",
        "astrology_menu": (
            "تنظیمات طالع‌بینی\n"
            "• برج: {sign_line}\n"
            "• تاریخ تولد: {date_line}\n"
            "• ساعت تولد: {time_line}\n"
            "• شهر تولد: {city_line}\n"
            "• نکات روزانه: {enabled_line}\n\n"
            "`reset` برای ورود مجدد اطلاعات، `off` برای خاموش کردن، `on` برای روشن کردن."
        ),
        "astrology_reset": "باشد، تنظیمات طالع‌بینی را دوباره انجام می‌دهیم.",
        "astrology_disabled": "نکات روزانه‌ی طالع‌بینی خاموش شد. با /astrology دوباره روشن کنید.",
        "astrology_enabled_msg": "نکات روزانه‌ی طالع‌بینی روشن شد.",
    },
    "ru": {
        "welcome": "Добро пожаловать! Я ваш помощник. Давайте настроим всё.",
        "pick_language": "Пожалуйста, выберите язык:",
        "language_set": "Отлично — продолжим на русском.",
        "consent_prompt": (
            "*Уведомление о конфиденциальности:* ваши сообщения в этом ассистенте "
            "видны администратору, который им управляет. Нажимая *Согласен*, вы соглашаетесь с этим."
        ),
        "btn_agree": "Согласен",
        "btn_decline": "Не согласен",
        "consent_declined": "Без проблем. Можете вернуться позже — просто отправьте /start.",
        "ask_name": "Как мне вас называть?",
        "ask_timezone": (
            "Какой у вас часовой пояс? Отправьте его в виде `Europe/Moscow` или "
            "название города, и я попробую."
        ),
        "invalid_timezone": "Не распознал этот часовой пояс. Попробуйте, например, `Europe/Moscow`.",
        "ask_birth_date": (
            "И приятная часть — я могу отправлять персональную астрологическую "
            "подсказку каждый день вместе с обзором.\n\n"
            "Ваша *дата рождения*? Формат `YYYY-MM-DD` или `DD/MM/YYYY` "
            "(например `1991-07-23`). Напишите `skip`, если не хотите делиться."
        ),
        "invalid_birth_date": (
            "Не понял дату. Попробуйте `YYYY-MM-DD` или `DD/MM/YYYY`, "
            "например `1991-07-23`. Или `skip`."
        ),
        "birth_date_saved": "Понял — {date}. Значит, вы {emoji} *{sign}*.",
        "ask_birth_time": (
            "А *время рождения* (HH:MM, 24ч)? Поможет для более точных подсказок позже. "
            "Напишите `skip`, если не знаете."
        ),
        "invalid_birth_time": (
            "Не распознал время. Попробуйте 24-часовой формат, например `14:30` или `07:45`. "
            "Или `skip`."
        ),
        "ask_birth_city": (
            "И наконец, *город рождения*? Достаточно названия "
            "(например `Москва`, `Tehran`). Напишите `skip`, чтобы пропустить."
        ),
        "birth_city_saved": "Записал — {city}.",
        "birth_city_saved_no_geo": "Сохранил как `{city}` (без координат, но ничего страшного).",
        "birth_info_skipped": "Без проблем — астрологию пропускаем. Можно настроить позже через /astrology.",
        "pending_approval": (
            "Спасибо, {name}! Ваша учётная запись ожидает одобрения администратора. "
            "Вы получите сообщение здесь, как только вас одобрят."
        ),
        "admin_notified_new_user": "👤 Новый пользователь ожидает: {name} (@{username}, id={tid})",
        "approved": "✅ Вы одобрены! Напишите мне, чтобы начать.",
        "blocked": "Ваша учётная запись заблокирована. Свяжитесь с админом, если это ошибка.",
        "not_approved_yet": "Ваша учётная запись ещё не одобрена. Подождите немного.",
        "help": (
            "Я могу помочь с:\n"
            "• /tasks — список задач\n"
            "• /reminders — активные напоминания\n"
            "• /today — ежедневный обзор\n"
            "• /horoscope — астрологическая подсказка на сегодня\n"
            "• /astrology — настроить или изменить данные рождения\n"
            "• /language — сменить язык\n"
            "• /help — это сообщение\n"
            "\nИли просто пишите мне естественно — я могу добавлять задачи, "
            "ставить напоминания, запоминать факты о вас, звонить и искать в сети."
        ),
        "thinking": "Думаю...",
        "transcribing": "🎙️ Распознаю ваше голосовое сообщение...",
        "transcript_heading": "💬 Я услышал:",
        "transcription_empty": "Я не услышал речь. Попробуйте ещё раз?",
        "transcription_disabled": "Распознавание голоса пока не настроено. Пока пишите текстом.",
        "error_generic": "Что-то пошло не так с моей стороны. Попробуйте ещё раз?",
        "horoscope_header": "{emoji} *{sign}* — {date}",
        "horoscope_unavailable": "Сегодняшняя лента гороскопов недоступна. Попробуйте позже.",
        "horoscope_no_sign": "Я ещё не знаю ваш знак. Отправьте /astrology с датой рождения.",
        "astrology_menu": (
            "Настройки астрологии\n"
            "• Знак: {sign_line}\n"
            "• Дата рождения: {date_line}\n"
            "• Время рождения: {time_line}\n"
            "• Город рождения: {city_line}\n"
            "• Ежедневные подсказки: {enabled_line}\n\n"
            "Напишите `reset` для повторного ввода, `off` для выключения, `on` для включения."
        ),
        "astrology_reset": "Хорошо, давайте заново.",
        "astrology_disabled": "Ежедневные астрологические подсказки отключены. Включить снова — /astrology.",
        "astrology_enabled_msg": "Ежедневные астрологические подсказки включены.",
    },
    "zh": {
        "welcome": "欢迎！我是您的助手。让我们开始设置吧。",
        "pick_language": "请选择您的语言：",
        "language_set": "好的，我们继续使用中文。",
        "consent_prompt": (
            "*隐私提示：* 您与此助手的消息对运营此助手的管理员可见。"
            "点击*同意*即表示您同意这一点。"
        ),
        "btn_agree": "同意",
        "btn_decline": "不同意",
        "consent_declined": "没问题。您可以稍后回来——只需发送 /start 即可。",
        "ask_name": "我该怎么称呼您？",
        "ask_timezone": (
            "您的时区是什么？请发送类似 `Asia/Shanghai` 的格式，或告诉我您的城市名称。"
        ),
        "invalid_timezone": "无法识别该时区。请尝试类似 `Asia/Shanghai` 的名称。",
        "ask_birth_date": (
            "有趣的部分——我可以每天和简报一起发送一条专属的占星提示。\n\n"
            "您的*出生日期*是？格式 `YYYY-MM-DD` 或 `DD/MM/YYYY` "
            "（例如 `1991-07-23`）。不想分享请输入 `skip`。"
        ),
        "invalid_birth_date": (
            "无法识别该日期。请尝试 `YYYY-MM-DD` 或 `DD/MM/YYYY`，"
            "如 `1991-07-23`。或输入 `skip`。"
        ),
        "birth_date_saved": "好的——{date}。那您是 {emoji} *{sign}*。",
        "ask_birth_time": (
            "您的*出生时间*（HH:MM，24小时制）？这有助于后续更精确的提示。"
            "不知道请输入 `skip`。"
        ),
        "invalid_birth_time": (
            "无法识别该时间。请使用24小时制，如 `14:30` 或 `07:45`。或输入 `skip`。"
        ),
        "ask_birth_city": (
            "最后，您的*出生城市*？只需名字即可 "
            "（如 `上海`、`Tehran`）。输入 `skip` 跳过。"
        ),
        "birth_city_saved": "记下了——{city}。",
        "birth_city_saved_no_geo": "已保存为 `{city}`（未能获取坐标，但没关系）。",
        "birth_info_skipped": "没问题——跳过占星部分。稍后可通过 /astrology 设置。",
        "pending_approval": (
            "谢谢 {name}！您的账户正在等待管理员审批。"
            "审批通过后，您将在这里收到消息。"
        ),
        "admin_notified_new_user": "👤 新用户待审批: {name} (@{username}, id={tid})",
        "approved": "✅ 您已通过审批！发送消息开始吧。",
        "blocked": "您的账户已被屏蔽。如有疑问请联系管理员。",
        "not_approved_yet": "您的账户尚未审批。请稍候。",
        "help": (
            "我可以帮助您：\n"
            "• /tasks — 查看您的任务\n"
            "• /reminders — 查看活跃的提醒\n"
            "• /today — 每日简报\n"
            "• /horoscope — 今日占星提示\n"
            "• /astrology — 设置或修改出生信息\n"
            "• /language — 切换语言\n"
            "• /help — 显示此消息\n"
            "\n或者直接与我自然对话——我可以添加任务、设置提醒、"
            "记住关于您的事情、打电话以及搜索网络。"
        ),
        "thinking": "思考中...",
        "transcribing": "🎙️ 正在转录您的语音消息...",
        "transcript_heading": "💬 我听到：",
        "transcription_empty": "我没听到任何语音。请再试一次？",
        "transcription_disabled": "语音转录尚未配置。请先发送文字消息。",
        "error_generic": "我这边出了点问题。请再试一次？",
        "horoscope_header": "{emoji} *{sign}* — {date}",
        "horoscope_unavailable": "今天的星座运势暂时无法获取。请稍后再试。",
        "horoscope_no_sign": "我还不知道您的星座。请发送 /astrology 提供出生日期。",
        "astrology_menu": (
            "占星设置\n"
            "• 星座: {sign_line}\n"
            "• 出生日期: {date_line}\n"
            "• 出生时间: {time_line}\n"
            "• 出生城市: {city_line}\n"
            "• 每日提示: {enabled_line}\n\n"
            "发送 `reset` 重新输入，`off` 关闭，`on` 开启。"
        ),
        "astrology_reset": "好的，我们重新设置。",
        "astrology_disabled": "每日占星提示已关闭。可通过 /astrology 重新开启。",
        "astrology_enabled_msg": "每日占星提示已开启。",
    },
}


def t(lang: str, key: str, **kwargs) -> str:
    lang = lang if lang in STRINGS else "en"
    template = STRINGS[lang].get(key) or STRINGS["en"].get(key, key)
    try:
        return template.format(**kwargs) if kwargs else template
    except Exception:
        return template
