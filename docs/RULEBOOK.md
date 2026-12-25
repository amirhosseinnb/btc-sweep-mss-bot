# AJV Rulebook (executable)

منبع: اسناد Rulebook و منابع معاملاتی پروژه.  
این سند نگاشت قوانین به کد فعلی است.

## فلسفه

معامله فقط با قانون. اول بقا، بعد سود. بدون confluence کافی → No Trade.  
فاز ۱: بدون سفارش واقعی.

## زنجیرهٔ ایده‌آل

HTF Bias → Market Structure → Key Zone / PD → CRT Range → Liquidity Sweep → Divergence → Reclaim → Displacement → MSS/BOS → FVG/OB → Entry → SL → TP / Liquidity Target

## قانون طلایی

Sweep به‌تنهایی ورود نیست.

- **LONG** = Sweep Low + Reclaim + Bullish Displacement + MSS + Retracement  
- **SHORT** = Sweep High + Reclaim + Bearish Displacement + MSS + Retracement  
- حداقل بحرانی همیشه: **Sweep + MSS + R:R ≥ ۱:۲**

## امتیاز ۲۴تایی (۱۲ × ۰–۲)

| فاکتور | سقف | کد |
|---|---|---|
| HTF Bias | ۰–۲ | `scoring.py` |
| Market Structure | ۰–۲ | CHOCH / BOS / HTF |
| Key Zone | ۰–۲ | PD / OTE |
| CRT Range | ۰–۲ | sweep + reclaim |
| Liquidity Sweep | ۰–۲ | نفوذ ATR |
| Divergence | ۰–۲ | Regular=۲ / Hidden=۱ |
| Reclaim | ۰–۲ | CRT reclaim |
| Displacement | ۰–۲ | بدنه نسبت به ATR |
| MSS/BOS | ۰–۲ | تأیید شکست |
| FVG / OB | ۰–۲ | ناحیه ورود |
| Liquidity Target | ۰–۲ | هدف نقدینگی |
| Risk-to-Reward | ۰–۲ | ≥۲ و ≥۲.۵ |

### باند تصمیم

| امتیاز | کیفیت |
|---|---|
| ۰–۱۱ | No Trade |
| ۱۲–۱۵ | Weak |
| ۱۶–۱۸ | Review |
| ۱۹–۲۱ | Good |
| ۲۲–۲۴ | A+ |

Preset `javid`: `min_score=16` + `reject_weak_scores` + فیلترهای CRT sweep/reclaim + Displacement + Divergence + `risk_reward=2.5` + `tp_mode=liquidity` + سقف ۱ معامله/روز و کول‌داون ۲ بار.  
PD و FVG به‌صورت امتیاز Key Zone / FVG-OB ترجیح داده می‌شوند (نه همیشه hard-reject، تا نمونهٔ بک‌تست صفر نشود).

## Preset SFP (Swing Failure Pattern)

تعریف پیش‌فرض پژوهشی (قابل مقایسه با Sweep):

- **Bullish SFP:** سایه زیر swing low نفوذ می‌کند، close بالای همان سطح برمی‌گردد  
- **Bearish SFP:** سایه بالای swing high نفوذ می‌کند، close زیر همان سطح برمی‌گردد  

ورود روی همان کندل failure (`entry_mode=sfp_close`) — بدون انتظار MSS.  
کد: `sfp.py` · preset: `sfp` · HTF + session + CRT reclaim + Divergence + امتیاز ≥۱۶ (رد Weak) · R:R ≥ ۲٫۵ · TP نقدینگی.  
Displacement و CRT-sweep به‌عنوان hard-gate عمداً خاموش‌اند (نمونه را نزدیک صفر می‌کنند).

```bash
python run.py --csv data/btcusdt_4h.csv --preset sfp
```

## No-Trade

علاوه بر فیلترهای استراتژی: سقف معامله روزانه، کول‌داون بعد از ضرر، حد ضرر روزانه، قفل ضرر متوالی — `no_trade.py` / `risk.py`.

## مسیر اجرا

```bash
python run.py --csv data/btcusdt_4h.csv --preset javid
python run.py --csv data/btcusdt_4h.csv --preset sfp
python run.py --csv data/btcusdt_4h.csv --preset full
python validate.py
```

## وضعیت فاز ۱

پوشش اجرایی قوانین، بک‌تست، Walk-Forward، Paper فقط‌خواندنی، و گزارش UI کامل است.

## فاز ۱٫۵ — Demo مجازی

حساب مجازی روی سیگنال‌های `javid` با کارمزد/اسلیپیج شبیه‌سازی‌شده — `demo_trader.py`.  
بدون کلید صرافی، بدون Testnet، بدون سفارش واقعی. گیت‌های آمادگی را دور نمی‌زند.

Paper/Demo برای خروج از معامله همان مدیریت javid را اعمال می‌کنند (breakeven + partial) تا با بک‌تست هم‌تراز باشند — `paper_journal.resolve_signal_outcome`.  
نمادهای Paper: BTC / ETH / SOL / BNB / LINK.  
شاخص‌های مقایسه‌ای (Pepperstone): NAS100 نزدک · US500 اس‌اند‌پی · US30 داوجونز.  
Demo مجازی شاخص‌ها روی NAS100 / US500 / US30 جدا از Demo کریپتو اجرا می‌شود. سفارش واقعی خاموش است.

```bash
python demo_trader.py --days 400
python notify_telegram.py --demo-daily
```

گزارش روزانهٔ Demo به تلگرام (یک‌بار در روز UTC) با همان secrets گروه ارسال می‌شود.

دستورهای گروه (بات پاسخ‌گو — فاز ۱):

```text
/help   /status   /demo   /rules   /sfp   /site
```

کد: `telegram_bot.py` · polling هر ۵ دقیقه در CI.

## فاز ۲ — Binance Futures Testnet

فقط Testnet (نه mainnet):

```bash
# کلید از https://testnet.binancefuture.com/
set BINANCE_TESTNET_API_KEY=...
set BINANCE_TESTNET_API_SECRET=...
set ENABLE_TESTNET_ORDERS=1
python testnet_trader.py --status
python testnet_trader.py --symbol BTCUSDT          # dry-run
python testnet_trader.py --symbol BTCUSDT --live  # سفارش واقعی Testnet
```

کد: `binance_testnet.py` · `testnet_trader.py` — اهرم ۱×، ریسک ۱٪، قفل سخت روی host تست.

## خارج از این مرحله

Mainnet / پول واقعی — عمداً خاموش تا پایداری Testnet.
