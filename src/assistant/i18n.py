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
            "• /today — your daily brief\n"
            "• /help — show this message\n"
            "\nOr just chat with me naturally."
        ),
        "thinking": "Thinking...",
        "transcribing": "🎙️ Transcribing your voice message...",
        "transcript_heading": "💬 I heard:",
        "transcription_empty": "I couldn't hear any speech in that. Try again?",
        "transcription_disabled": "Voice transcription isn't configured yet. Please send text for now.",
        "error_generic": "Something went wrong on my end. Try again?",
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
            "• /today — خلاصه‌ی روزانه\n"
            "• /help — این پیام\n"
            "\nیا فقط با من طبیعی صحبت کنید."
        ),
        "thinking": "در حال فکر کردن...",
        "transcribing": "🎙️ در حال تبدیل صدای شما به متن...",
        "transcript_heading": "💬 شنیدم:",
        "transcription_empty": "صدایی نشنیدم. دوباره امتحان کنید؟",
        "transcription_disabled": "تبدیل صدا هنوز تنظیم نشده. فعلاً متن بفرستید.",
        "error_generic": "یک خطایی در سمت من رخ داد. دوباره امتحان کنید؟",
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
            "• /today — ежедневный обзор\n"
            "• /help — это сообщение\n"
            "\nИли просто поговорите со мной."
        ),
        "thinking": "Думаю...",
        "transcribing": "🎙️ Распознаю ваше голосовое сообщение...",
        "transcript_heading": "💬 Я услышал:",
        "transcription_empty": "Я не услышал речь. Попробуйте ещё раз?",
        "transcription_disabled": "Распознавание голоса пока не настроено. Пока пишите текстом.",
        "error_generic": "Что-то пошло не так с моей стороны. Попробуйте ещё раз?",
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
            "• /today — 每日简报\n"
            "• /help — 显示此消息\n"
            "\n或者直接与我自然对话。"
        ),
        "thinking": "思考中...",
        "transcribing": "🎙️ 正在转录您的语音消息...",
        "transcript_heading": "💬 我听到：",
        "transcription_empty": "我没听到任何语音。请再试一次？",
        "transcription_disabled": "语音转录尚未配置。请先发送文字消息。",
        "error_generic": "我这边出了点问题。请再试一次？",
    },
}


def t(lang: str, key: str, **kwargs) -> str:
    lang = lang if lang in STRINGS else "en"
    template = STRINGS[lang].get(key) or STRINGS["en"].get(key, key)
    try:
        return template.format(**kwargs) if kwargs else template
    except Exception:
        return template
