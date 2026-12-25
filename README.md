# AJV — Phase 1 Research Demo

**Amir · Javid · Vahid**

سیستم معاملاتی قانون‌محور (ICT/SMC) با بک‌تست، مدیریت ریسک، امتیاز confluence، و مانیتور زنده فقط‌خواندنی. تمرکز پایش و Demo مجازی روی نزدک، اس‌اند‌پی و داوجونز است.

> دموی عمومی:  
> **https://amirhosseinnb.github.io/btc-sweep-mss-bot/**  
>
> خانه سایت لندینگ است. عملیات زنده، Demo، ژورنال، بازارها، SMT، قوانین و آموزش هر کدام صفحهٔ جدا دارند.  
> داده حدوداً **هر ۲ ساعت** آپدیت می‌شود و سفارش واقعی ارسال نمی‌شود.

## هدف

به‌جای معامله احساسی، مجموعه‌ای از قانون‌های مشخص را روی داده‌های گذشته بازار تست می‌کنیم تا ببینیم آیا این منطق ارزش ادامه دارد یا نه.

وضعیت فعلی:

- سفارش واقعی به صرافی یا بروکر ارسال نمی‌شود
- تمرکز پایش و Demo مجازی روی `NAS100` / `US500` / `US30` در تایم‌فریم ۴ ساعته است
- بیت‌کوین پایهٔ شواهد و گیت فاز ۲ می‌ماند
- گزارش SMT فقط پژوهشی است و فیلتر ورود Demo نیست

## ساختار کامل (۱۷ بخش)

سند مرجع پیاده‌سازی:

- [`docs/AJV_STRUCTURE.md`](docs/AJV_STRUCTURE.md) — نگاشت کامل ساختار پیشنهادی به کد
- [`docs/PHILOSOPHY.md`](docs/PHILOSOPHY.md) — فلسفهٔ معاملاتی AJV

پوشش فعلی: Philosophy، Price Action (BOS/CHOCH)، ICT (FVG/OB/OTE/PD)، Market Structure، Sweep، CRT، Divergence، Confluence، Long/Short، Entry، SL/TP، Risk، 24-Point Score، No-Trade، Trade Management، Backtesting.

## منطق ورود

1. قیمت یک سقف/کف مهم را لحظه‌ای رد می‌کند (Liquidity Sweep)
2. بعد برمی‌گردد و ساختار بازار را می‌شکند (MSS / BOS-CHOCH)
3. فیلترها و (اختیاری) امتیاز ۲۴تایی بررسی می‌شوند
4. حد ضرر پشت نقطهٔ sweep است و هدف سود حداقل ۲ برابر ریسک است
5. در هر معامله فقط ۱٪ سرمایه ریسک می‌شود

## پیاده‌سازی فعلی

- موتور استراتژی Sweep / MSS + فیلترهای ICT/PA
- امتیاز confluence ۲۴تایی (`scoring.py`)
- No-Trade gate و Trade Management (BE / partial / trail)
- بک‌تست آفلاین با کارمزد + اسلیپیج + اسپرد
- مدیریت ریسک (ضرر روزانه / ضررهای متوالی)
- اعتبارسنجی چندنماد و Walk-Forward
- Paper Trader فقط‌خواندنی
- دموی عمومی AJV روی GitHub Pages

## مسیر بعدی

1. **الان:** Demo مجازی شاخص‌ها بدون پول واقعی، به‌همراه Paper و مانیتور زنده  
2. **بعد:** دموی بروکر فقط بعد از شواهد بیشتر حساب مجازی شاخص‌ها  
3. **آینده:** اتصال واقعی فقط اگر آمار پایدار بود

## اجرای محلی

```bash
pip install -r requirements.txt
python download_data.py --symbol BTCUSDT --timeframe 4h --days 730
python download_data.py --symbol NAS100 --timeframe 4h --days 730
python download_data.py --symbol US500 --timeframe 4h --days 730
python download_data.py --symbol US30 --timeframe 4h --days 730
python run.py --csv data/btcusdt_4h.csv --preset best
python run.py --csv data/btcusdt_4h.csv --preset full
python run.py --csv data/btcusdt_4h.csv --preset javid
python run.py --csv data/btcusdt_4h.csv --preset sfp
python validate.py
python paper_trader.py --once
python paper_trader.py --multi
python paper_journal.py --seed --resolve --days 400
python demo_trader.py --days 400
python update_live_site.py
python build_performance_json.py
python make_share_report.py
```

Paper و دموی زنده به‌طور پیش‌فرض روی preset **`javid`** (قوانین کامل + امتیاز ۲۴تایی + R:R≥۲٫۵) اجرا می‌شوند.  
`paper_journal.py` ژورنال سیگنال/نتیجه و گیت آمادگی فاز ۲ را می‌سازد — **Train مدل ML نداریم**.  
`demo_trader.py` حساب **Demo مجازی** می‌سازد (۱۰٬۰۰۰ USDT، ریسک ۱٪، کارمزد/اسلیپیج) بدون API صرافی و بدون دور زدن گیت‌ها.  
مسیر: Paper → Demo مجازی → (بعد از `phase2_ready`) **Futures Testnet** → Live.

### Binance Futures Testnet

1. در [testnet.binancefuture.com](https://testnet.binancefuture.com/) حساب تست بساز و API Key بگیر  
2. محیطی:

```bash
set BINANCE_TESTNET_API_KEY=...
set BINANCE_TESTNET_API_SECRET=...
set ENABLE_TESTNET_ORDERS=1
python testnet_trader.py --status
python testnet_trader.py --symbol BTCUSDT --live
```

بدون `ENABLE_TESTNET_ORDERS=1` فقط dry-run است. Mainnet عمداً پشتیبانی نمی‌شود.  
هشدار تلگرام اختیاری (گروه مشترک تیم):

1. با [@BotFather](https://t.me/BotFather) یک بات بساز و `TELEGRAM_BOT_TOKEN` بگیر  
2. بات را به گروه AJV اضافه کن (اجازهٔ ارسال پیام بده)  
3. در گروه یک پیام بفرست / بات را منشن کن  
4. Chat ID گروه را پیدا کن:
   ```bash
   set TELEGRAM_BOT_TOKEN=...
   python notify_telegram.py --discover
   ```
5. تست محلی:
   ```bash
   set TELEGRAM_CHAT_ID=-100...
   python notify_telegram.py --test
   ```
6. همان دو مقدار را در GitHub → Settings → Secrets → Actions بگذار:
   `TELEGRAM_BOT_TOKEN` و `TELEGRAM_CHAT_ID`  
سیگنال زندهٔ جدید انجین (امتیاز ≥۱۶ طبق javid) همان موقع به گروه می‌رود. گزارش روزانه Demo جداست و روزی یک‌بار ارسال می‌شود.  
گزارش روزانهٔ Demo مجازی هم یک‌بار در روز (UTC) می‌آید.  
پیام‌های فارسی با RTL ارسال می‌شوند.

```bash
set TELEGRAM_BOT_TOKEN=...
set TELEGRAM_CHAT_ID=...
python notify_telegram.py --demo-daily
python notify_telegram.py --demo-daily --force   # ارسال دوبارهٔ همان روز
python notify_telegram.py --project-briefing     # گزارش کامل وضعیت برای اعضا
python telegram_bot.py --announce --once         # اعلام دستورات در گروه
python telegram_bot.py --once                    # پاسخ به /status /rules /sfp /site
python telegram_bot.py --loop                    # اجرای محلی پیوسته
```

دستورهای گروه: `/help` `/status` `/demo` `/rules` `/sfp` `/site`  
سؤال آزاد: بات را منشن کنید یا به پیامش ریپلای بزنید (مثلاً `@bot وضعیت دمو چطوره؟`).  
(بات حدوداً هر ۲ دقیقه در CI آپدیت‌ها را می‌خواند؛ برای پاسخ فوری محلی `--loop` بزنید.)

`make_share_report.py` فقط `performance.json` را تازه می‌کند و HTML سایت را بازنویسی نمی‌کند.

### Presetها

| Preset | توضیح |
|---|---|
| `best` | HTF + session — baseline پایدار |
| `best_fvg` | همان + ورود از FVG |
| `full` | CRT reclaim + divergence + scoring + trade manage |
| `javid` | قوانین و منابع: CRT + displacement + div + امتیاز ≥۱۶ (رد Weak) + TP نقدینگی |
| `sfp` | Swing Failure: ورود روی کندل failure + امتیاز ≥۱۶ + reclaim + div + R:R≥۲٫۵ |

جزئیات قوانین: [`docs/RULEBOOK.md`](docs/RULEBOOK.md)

## نکته مهم

این مخزن و دموی آن **تضمین سود نیستند**.  
فقط وضعیت فعلی پروژه، Demo مجازی، و نتایج آزمایش را شفاف نشان می‌دهند.
