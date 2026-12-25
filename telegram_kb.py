"""
Domain knowledge for AJV Telegram free-text Q&A.

Answers stay inside the project field (rules, Demo, SFP, phases, risk, …).
No external LLM — retrieval over curated chunks grounded on project docs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from notify_telegram import SITE_URL


@dataclass(frozen=True)
class KbChunk:
    id: str
    title: str
    keywords: tuple[str, ...]
    answer: str


def _chunk(id_: str, title: str, keywords: list[str], body: str) -> KbChunk:
    return KbChunk(
        id=id_,
        title=title,
        keywords=tuple(k.lower() for k in keywords),
        answer=body.strip() + f"\n\n🔗  {SITE_URL}",
    )


KB_CHUNKS: tuple[KbChunk, ...] = (
    _chunk(
        "what_is_ajv",
        "پروژه AJV چیست؟",
        [
            "ajv",
            "پروژه ajv",
            "درباره پروژه",
            "معرفی پروژه",
            "معرفی ajv",
            "تیم ajv",
            "amir",
            "vahid",
            "هدف پروژه",
        ],
        "🏷️  AJV  ·  معرفی\n"
        "────────────────────\n"
        "\n"
        "AJV = Amir · Javid · Vahid\n"
        "سیستم معاملاتی قانون‌محور (ICT/SMC)\n"
        "با بک‌تست، ریسک، امتیاز confluence و مانیتور زنده فقط‌خواندنی.\n"
        "\n"
        "فاز ۱: تحقیق و آزمایش قوانین — بدون سفارش واقعی.\n"
        "تمرکز پایش: نزدک / اس‌اند‌پی / داو روی ۴ ساعته.\n"
        "پایهٔ شواهد و گیت فاز ۲: BTCUSDT.",
    ),
    _chunk(
        "philosophy",
        "فلسفه معاملاتی",
        [
            "فلسفه",
            "اصول معامله",
            "اصول معاملاتی",
            "احساس",
            "قانون محور",
            "قانون‌محور",
            "بقا",
            "confluence",
            "philosophy",
        ],
        "🧭  AJV  ·  فلسفه\n"
        "────────────────────\n"
        "\n"
        "• معامله فقط با قانون — نه احساس و نه پیش‌بینی خبر\n"
        "• اول بقا، بعد سود\n"
        "• بدون confluence کافی → No Trade\n"
        "• تغییر قانون فقط بعد از بک‌تست و Walk-Forward\n"
        "• تا پایان فاز ۱ سفارش واقعی خاموش است",
    ),
    _chunk(
        "golden_rule",
        "قانون طلایی ورود",
        [
            "قانون طلایی",
            "ورود مجاز",
            "شرایط ورود",
            "entry rule",
            "sweep alone",
            "به تنهایی",
            "حداقل بحرانی",
            "critical gate",
            "لانگ",
            "شورت",
        ],
        "📌  AJV  ·  قانون طلایی\n"
        "────────────────────\n"
        "\n"
        "Sweep به‌تنهایی ورود نیست.\n"
        "\n"
        "🟢 LONG = Sweep Low + Reclaim + Displacement صعودی + MSS + Retracement\n"
        "🔴 SHORT = Sweep High + Reclaim + Displacement نزولی + MSS + Retracement\n"
        "\n"
        "حداقل بحرانی همیشه:\n"
        "Sweep + MSS + R:R ≥ ۱:۲",
    ),
    _chunk(
        "sweep_mss",
        "Sweep و MSS",
        [
            "sweep",
            "سوئیپ",
            "سویپ",
            "liquidity",
            "نقدینگی",
            "mss",
            "bos",
            "choch",
            "ساختار",
            "market structure",
            "شکست ساختار",
        ],
        "🌊  AJV  ·  Sweep و MSS\n"
        "────────────────────\n"
        "\n"
        "۱) Liquidity Sweep:\n"
        "قیمت سقف/کف مهم را لحظه‌ای می‌زند و برمی‌گردد.\n"
        "\n"
        "۲) MSS / BOS-CHOCH:\n"
        "بعد از sweep، ساختار بازار می‌شکند و جهت تأیید می‌شود.\n"
        "\n"
        "بدون این دو + R:R کافی، ورود مجاز نیست.",
    ),
    _chunk(
        "scoring",
        "امتیاز ۲۴تایی",
        [
            "امتیاز",
            "اسکور",
            "score",
            "scoring",
            "۲۴",
            "24",
            "confluence",
            "weak",
            "good",
            "a+",
            "باند",
            "min score",
            "حداقل امتیاز",
        ],
        "🧮  AJV  ·  امتیاز ۲۴تایی\n"
        "────────────────────\n"
        "\n"
        "۱۲ فاکتور × ۰ تا ۲ = حداکثر ۲۴\n"
        "(HTF، ساختار، Key Zone، CRT، Sweep، Divergence،\n"
        "Reclaim، Displacement، MSS/BOS، FVG/OB، هدف نقدینگی، R:R)\n"
        "\n"
        "باند تصمیم:\n"
        "• ۰–۱۱  No Trade\n"
        "• ۱۲–۱۵ Weak\n"
        "• ۱۶–۱۸ Review\n"
        "• ۱۹–۲۱ Good\n"
        "• ۲۲–۲۴ A+\n"
        "\n"
        "مسیر javid: حداقل ۱۶ + رد Weak",
    ),
    _chunk(
        "javid_rules",
        "مسیر javid",
        [
            "javid",
            "جاوید",
            "قوانین",
            "قانون",
            "rule",
            "rules",
            "preset javid",
            "مسیر اصلی",
            "استراتژی اصلی",
        ],
        "📘  AJV  ·  مسیر اصلی javid\n"
        "────────────────────\n"
        "\n"
        "• HTF Bias + سشن London / New York\n"
        "• CRT sweep + reclaim\n"
        "• Displacement + Divergence\n"
        "• امتیاز ≥ ۱۶ (Weak رد می‌شود)\n"
        "• R:R ≥ ۲٫۵ + هدف نقدینگی\n"
        "• مدیریت Breakeven / Partial\n"
        "• سقف ۱ معامله/روز + کول‌داون بعد از ضرر\n"
        "\n"
        "این preset مسیر اصلی Paper و Demo است.",
    ),
    _chunk(
        "sfp",
        "استراتژی SFP",
        [
            "sfp",
            "اس اف پی",
            "اس‌اف‌پی",
            "swing failure",
            "شکست سوئینگ",
            "failure pattern",
        ],
        "🆕  AJV  ·  SFP (Swing Failure Pattern)\n"
        "────────────────────\n"
        "\n"
        "مسیر پژوهشی جدا — جایگزین javid نیست.\n"
        "\n"
        "🟢 Bullish: سایه زیر کف، کلوز بالای همان سطح\n"
        "🔴 Bearish: سایه بالای سقف، کلوز زیر همان سطح\n"
        "\n"
        "ورود روی همان کندل failure (بدون انتظار MSS).\n"
        "فیلترها: HTF + سشن + CRT reclaim + Divergence +\n"
        "امتیاز ≥۱۶ + R:R ≥۲٫۵ + TP نقدینگی.\n"
        "\n"
        "در بک‌تست فعلی از javid ضعیف‌تر مانده؛ برای مقایسه نگه داشته شده.",
    ),
    _chunk(
        "risk",
        "ریسک و سایز",
        [
            "ریسک",
            "risk",
            "۱٪",
            "1%",
            "یک درصد",
            "ضرر روزانه",
            "ضرر متوالی",
            "سایز",
            "position",
            "اهرم",
            "leverage",
        ],
        "🛡️  AJV  ·  ریسک\n"
        "────────────────────\n"
        "\n"
        "• حداکثر ۱٪ سرمایه در هر معامله\n"
        "• حداقل R:R برابر ۲ (در javid: ۲٫۵)\n"
        "• حد ضرر روزانه (پیش‌فرض حدود ۳٪)\n"
        "• قفل بعد از ضررهای متوالی\n"
        "• در مسیر Testnet اهرم ۱× در نظر گرفته شده\n"
        "\n"
        "اول بقا، بعد سود.",
    ),
    _chunk(
        "no_trade",
        "No-Trade",
        [
            "no trade",
            "no-trade",
            "نوترید",
            "ورود ممنوع",
            "قفل",
            "کول داون",
            "کول‌داون",
            "cooldown",
            "سقف معامله",
        ],
        "⛔  AJV  ·  No-Trade\n"
        "────────────────────\n"
        "\n"
        "وقتی No-Trade فعال است، ورود جدید مجاز نیست.\n"
        "\n"
        "شامل:\n"
        "• قفل ضرر روزانه / ضرر متوالی\n"
        "• سقف معامله در روز\n"
        "• کول‌داون بعد از ضرر\n"
        "• فیلترهای استراتژی (سشن، HTF، CRT، امتیاز، …)\n"
        "\n"
        "بدون confluence کافی هم → No Trade.",
    ),
    _chunk(
        "ict_tools",
        "ابزارهای ICT / PA",
        [
            "ict",
            "fvg",
            "order block",
            "ob",
            "ote",
            "premium",
            "discount",
            "pd",
            "crt",
            "divergence",
            "دیورجنس",
            "آی سی تی",
            "price action",
            "پرایس اکشن",
        ],
        "🧩  AJV  ·  ابزارهای ICT / Price Action\n"
        "────────────────────\n"
        "\n"
        "پیاده‌سازی‌شده در کد:\n"
        "• FVG / Order Block / Premium-Discount / OTE\n"
        "• BOS / CHOCH و سوئینگ‌ها\n"
        "• CRT (رنج روز قبل NY + sweep/reclaim)\n"
        "• Divergence (Regular / Hidden RSI)\n"
        "\n"
        "این‌ها فیلتر و امتیاز می‌سازند؛\n"
        "جایگزین قانون طلایی Sweep+MSS نیستند.",
    ),
    _chunk(
        "trade_mgmt",
        "مدیریت معامله",
        [
            "مدیریت معامله",
            "breakeven",
            "بک ایون",
            "بریک ایون",
            "partial",
            "پارشیال",
            "trailing",
            "تریل",
            "trade management",
            "خروج",
        ],
        "🎛️  AJV  ·  مدیریت معامله\n"
        "────────────────────\n"
        "\n"
        "بعد از ورود فعال می‌شود:\n"
        "• Breakeven\n"
        "• Partial\n"
        "• Trailing (در بک‌تست قابل تنظیم)\n"
        "\n"
        "Paper و Demo مجازی هم برای خروج از سیگنال،\n"
        "مدیریت javid (BE + partial) را اعمال می‌کنند\n"
        "تا با بک‌تست هم‌تراز بمانند.",
    ),
    _chunk(
        "backtest",
        "بک‌تست و اعتبارسنجی",
        [
            "بک تست",
            "بک‌تست",
            "backtest",
            "validate",
            "walk forward",
            "walk-forward",
            "اعتبارسنجی",
            "wf",
            "چندنماد",
        ],
        "🧪  AJV  ·  بک‌تست\n"
        "────────────────────\n"
        "\n"
        "موتور آفلاین با کارمزد + اسلیپیج + اسپرد.\n"
        "اعتبارسنجی چندنماد و Walk-Forward در validate.py.\n"
        "\n"
        "Presetهای رایج:\n"
        "best · full · javid · sfp\n"
        "\n"
        "Train مدل ML نداریم — سیستم قانون‌محور است.",
    ),
    _chunk(
        "paper",
        "Paper Trader",
        [
            "paper",
            "پیپر",
            "ژورنال",
            "journal",
            "فقط خواندنی",
            "فقط‌خواندنی",
            "مانیتور",
        ],
        "📄  AJV  ·  Paper\n"
        "────────────────────\n"
        "\n"
        "مانیتور سیگنال فقط‌خواندنی روی قوانین javid.\n"
        "تمرکز پایش: NAS100 / US500 / US30\n"
        "کریپتو و پایهٔ شواهد: BTC / ETH / SOL / BNB / LINK\n"
        "\n"
        "سفارش واقعی ارسال نمی‌کند.\n"
        "ژورنال و گیت آمادگی فاز ۲ را می‌سازد.",
    ),
    _chunk(
        "demo",
        "Demo مجازی",
        [
            "دمو",
            "demo",
            "مجازی",
            "حساب مجازی",
            "۱۰۰۰۰",
            "10000",
            "کارمزد",
            "اسلیپیج",
            "slippage",
        ],
        "🎮  AJV  ·  Demo مجازی\n"
        "────────────────────\n"
        "\n"
        "دو حساب آزمایشی روی سیگنال‌های javid:\n"
        "• Demo شاخص‌ها: NAS100 / US500 / US30 · شروع ۱۰٬۰۰۰ مجازی\n"
        "• Demo کریپتو: پایهٔ شواهد\n"
        "ریسک ۱٪ و کارمزد/اسلیپیج شبیه‌سازی شده است.\n"
        "\n"
        "بدون API صرافی و بدون دور زدن گیت‌ها.\n"
        "هر ورود و خروج Demo شاخص به گروه خبر داده می‌شود.\n"
        "مسیر: Paper → Demo مجازی → (بعد از phase2_ready) Testnet → Live",
    ),
    _chunk(
        "phase2_gate",
        "آمادگی فاز ۲",
        [
            "فاز ۲",
            "فاز 2",
            "فاز۲",
            "phase2",
            "phase 2",
            "آمادگی فاز",
            "گیت آمادگی",
            "gate",
            "phase2_ready",
            "کی بریم تست",
            "کی بریم فاز",
        ],
        "🚦  AJV  ·  آمادگی فاز ۲\n"
        "────────────────────\n"
        "\n"
        "ورود به Futures Testnet فقط بعد از سبز شدن گیت‌ها:\n"
        "نمونه و win-rate در Paper، PF روی BTC،\n"
        "و Walk-Forward روی foldهای دارای معامله.\n"
        "\n"
        "برای عدد زنده همین الان:\n"
        "/status یا بپرسید «وضعیت دمو»",
    ),
    _chunk(
        "exchange",
        "صرافی و Testnet",
        [
            "صرافی",
            "testnet",
            "تست نت",
            "بایننس",
            "binance",
            "bybit",
            "بایبیت",
            "نوبیتکس",
            "nobitex",
            "سفارش واقعی",
            "api",
            "کلید",
        ],
        "🏦  AJV  ·  وضعیت صرافی\n"
        "────────────────────\n"
        "\n"
        "نوبیتکس فقط‌خواندنی وصل است.\n"
        "\n"
        "• قیمت عمومی BTC / ETH / SOL / BNB / LINK خوانده می‌شود\n"
        "• گزارش روزانه و سیگنال تلگرام اختلاف نوبیتکس با موتور را می‌گویند\n"
        "• کلید حساب فقط محلی است و موجودی در گروه منتشر نمی‌شود\n"
        "• Binance / Bybit به‌خاطر محدودیت منطقه‌ای برای سفارش باز نشدند\n"
        "• مسیر فعال معامله: Paper + Demo مجازی\n"
        "• سفارش واقعی نوبیتکس خاموش است",
    ),
    _chunk(
        "real_money",
        "پول واقعی / Live",
        [
            "پول واقعی",
            "live",
            "mainnet",
            "مین نت",
            "خطر",
            "ریسک واقعی",
            "سفارش زنده",
        ],
        "🚫  AJV  ·  پول واقعی\n"
        "────────────────────\n"
        "\n"
        "هنوز هیچ سفارش واقعی ارسال نمی‌شود.\n"
        "همه عددها آزمایشی‌اند (Paper / Demo مجازی).\n"
        "\n"
        "Live فقط بعد از پایداری Testnet در برنامه است.",
    ),
    _chunk(
        "presets",
        "Presetها",
        [
            "preset",
            "پریست",
            "best",
            "full",
            "مقایسه",
            "کدام مسیر",
        ],
        "🗂️  AJV  ·  Presetها\n"
        "────────────────────\n"
        "\n"
        "• best — baseline پایدار فاز ۱\n"
        "• full — CRT reclaim + divergence + scoring\n"
        "• javid — Rulebook کامل (مسیر اصلی تیم)\n"
        "• sfp — Swing Failure پژوهشی برای مقایسه\n"
        "\n"
        "Paper و Demo پیش‌فرض روی javid اجرا می‌شوند.",
    ),
    _chunk(
        "site",
        "سایت گزارش",
        [
            "سایت",
            "لینک",
            "آدرس",
            "گزارش زنده",
            "site",
            "web",
            "صفحه",
            "گیتهاب",
            "pages",
        ],
        "🔗  AJV  ·  گزارش زنده\n"
        "────────────────────\n"
        "\n"
        "خانه سایت یک لندینگ است. عملیات زنده، Demo، ژورنال،\n"
        "بازارها، SMT، قوانین و آموزش هر کدام صفحهٔ جدا دارند.\n"
        "داده حدوداً هر ۲ ساعت آپدیت می‌شود. SMT فقط گزارش است.",
    ),
    _chunk(
        "telegram_bot",
        "بات تلگرام",
        [
            "بات",
            "bot",
            "تلگرام",
            "telegram",
            "دستور",
            "کمک",
            "راهنما",
            "help",
            "چطور بپرسم",
            "چیکار کنم",
        ],
        "🤖  AJV  ·  بات گروه\n"
        "────────────────────\n"
        "\n"
        "دستورها:\n"
        "/help  /status  /demo  /rules  /sfp  /site\n"
        "\n"
        "سؤال آزاد داخل همین حیطه:\n"
        "بات را منشن کنید یا به پیامش ریپلای بزنید.\n"
        "مثال: وضعیت، قوانین، Sweep، امتیاز، Demo، فاز ۲",
    ),
    _chunk(
        "ml_train",
        "یادگیری ماشین",
        [
            "آموزش مدل",
            "train",
            "ml",
            "machine learning",
            "هوش مصنوعی",
            "مدل",
            "neural",
            "شبکه عصبی",
        ],
        "🧠  AJV  ·  ML؟\n"
        "────────────────────\n"
        "\n"
        "Train مدل یادگیری ماشین نداریم.\n"
        "سیستم کاملاً قانون‌محور است:\n"
        "قوانین کد شده → بک‌تست → Paper → Demo.",
    ),
    _chunk(
        "timeframe_symbol",
        "نماد و تایم‌فریم",
        [
            "تایم فریم",
            "تایم‌فریم",
            "timeframe",
            "4h",
            "۴ ساعته",
            "btc",
            "بیتکوین",
            "بیت کوین",
            "نماد",
            "symbol",
            "eth",
            "sol",
            "us100",
            "nas100",
            "us500",
            "us30",
            "نزدک",
            "nasdaq",
            "اس اند پی",
            "اس‌اند‌پی",
            "داوجونز",
            "داو جونز",
        ],
        "⏱️  AJV  ·  نماد و تایم‌فریم\n"
        "────────────────────\n"
        "\n"
        "تمرکز پایش: NAS100 نزدک · US500 اس‌اند‌پی · US30 داوجونز\n"
        "پایهٔ شواهد: BTCUSDT روی ۴ ساعته.\n"
        "ساعت پروژه: America/New_York\n"
        "\n"
        "Paper چندنماد: BTC / ETH / SOL / BNB / LINK\n"
        "شاخص‌ها الان اولویت مانیتور و گزارش هستند.",
    ),
)


_OFF_DOMAIN = (
    "آب و هوا",
    "آب‌وهوا",
    "فوتبال",
    "آشپزی",
    "جوک",
    "فیلم",
    "سیاست",
    "انتخابات",
    "پزشکی",
    "دارو",
    "weather",
    "recipe",
    "football",
)


def normalize_question(text: str) -> str:
    t = (text or "").lower()
    t = t.replace("ي", "ی").replace("ك", "ک")
    t = re.sub(r"[@/\\|_+\-]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _score_chunk(q: str, chunk: KbChunk) -> float:
    score = 0.0
    hits = 0
    best_kw_len = 0
    for kw in chunk.keywords:
        if not kw or len(kw) < 2:
            continue
        if kw in q:
            hits += 1
            best_kw_len = max(best_kw_len, len(kw))
            # Prefer specific phrases over short shared tokens
            score += 2.0 + min(len(kw), 28) / 6.0
    if hits == 0:
        return 0.0
    # Tiny tie-break: longer matched keyword wins among equal totals
    return score + best_kw_len / 100.0


def is_likely_off_domain(q: str) -> bool:
    if any(x in q for x in _OFF_DOMAIN):
        project_hits = sum(
            1
            for c in KB_CHUNKS
            for kw in c.keywords
            if len(kw) >= 3 and kw in q
        )
        return project_hits < 1
    return False


def answer_from_kb(question: str, *, min_score: float = 2.0) -> str | None:
    """Return best domain answer, or None if nothing solid matched."""
    q = normalize_question(question)
    if not q:
        return None
    if is_likely_off_domain(q):
        return None

    ranked: list[tuple[float, KbChunk]] = []
    for chunk in KB_CHUNKS:
        s = _score_chunk(q, chunk)
        if s >= min_score:
            ranked.append((s, chunk))
    if not ranked:
        return None

    ranked.sort(key=lambda x: x[0], reverse=True)
    best_score, best = ranked[0]

    parts = [best.answer]
    if len(ranked) > 1 and ranked[1][0] >= max(min_score + 1.0, best_score * 0.9):
        second = ranked[1][1]
        if second.id != best.id:
            parts.append(
                "────────────────────\n"
                f"مرتبط: {second.title}\n"
                "برای جزئیات همان موضوع را جدا بپرسید."
            )
    return "\n\n".join(parts)


def domain_fallback() -> str:
    return (
        "🤔  داخل حیطهٔ AJV چیزی دقیق پیدا نکردم.\n"
        "────────────────────\n"
        "\n"
        "می‌توانید دربارهٔ این‌ها بپرسید:\n"
        "• پروژه / فلسفه / قانون طلایی\n"
        "• Sweep · MSS · امتیاز ۲۴تایی\n"
        "• مسیر javid · SFP · Presetها\n"
        "• ریسک · No-Trade · مدیریت معامله\n"
        "• Paper · Demo · فاز ۲ · صرافی\n"
        "• بک‌تست · نماد/تایم‌فریم · سایت\n"
        "\n"
        "یا دستور بفرستید:\n"
        "/help   /status   /rules   /sfp   /site"
    )
