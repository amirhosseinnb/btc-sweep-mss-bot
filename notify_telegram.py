"""
Optional Telegram alerts for high-quality paper signals (group-friendly).

Requires env:
  TELEGRAM_BOT_TOKEN
  TELEGRAM_CHAT_ID

No-op when secrets are missing. Dedupes via data/telegram_notified.json.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib import parse, request

STATE_PATH = Path("data/telegram_notified.json")
DEMO_ACCOUNT_PATH = Path("data/demo_account.json")
INDEX_DEMO_ACCOUNT_PATH = Path("data/index_demo_account.json")
INDEX_DEMO_TRADES_PATH = Path("data/index_demo_trades.csv")
READINESS_PATH = Path("data/paper_readiness.json")
MIN_SCORE_DEFAULT = 16  # javid rejects Weak; live engine signals at/above this are eligible
SITE_URL = "https://amirhosseinnb.github.io/btc-sweep-mss-bot/"
SIGNALS_PATH = Path("data/paper_signals.csv")
CHECKS_PATH = Path("data/paper_checks.csv")


def _load_state() -> dict:
    if not STATE_PATH.exists():
        return {"notified": []}
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"notified": []}


def _save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _key(symbol: str, signal_time: str, side: str) -> str:
    return f"{symbol}|{signal_time}|{side}"


def _api(token: str, method: str, params: Optional[dict] = None) -> dict:
    url = f"https://api.telegram.org/bot{token}/{method}"
    if params:
        body = parse.urlencode(params).encode("utf-8")
        req = request.Request(url, data=body, method="POST")
    else:
        req = request.Request(url, method="GET")
    with request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw)


def _clean_chat_id(raw: str) -> str:
    """Strip quotes/whitespace/bidi marks that break Telegram chat ids."""
    cleaned = (raw or "").strip().strip('"').strip("'")
    for ch in ("\u200f", "\u200e", "\u202a", "\u202b", "\u202c", "\u202d", "\u202e", "\ufeff"):
        cleaned = cleaned.replace(ch, "")
    return cleaned.strip()


def rtl_fa(text: str) -> str:
    """Force Persian/Telegram lines to render right-to-left."""
    rlm = "\u200f"
    out: list[str] = []
    for line in (text or "").splitlines():
        if not line.strip():
            out.append(line)
            continue
        # Don't double-prefix.
        if line.startswith(rlm):
            out.append(line)
        else:
            out.append(rlm + line)
    return "\n".join(out)


def send_telegram_message(
    text: str,
    *,
    chat_id: str | None = None,
    reply_to_message_id: int | None = None,
) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    target = _clean_chat_id(chat_id or os.environ.get("TELEGRAM_CHAT_ID", ""))
    if not token or not target:
        return False
    payload = rtl_fa(text)
    params: dict = {
        "chat_id": target,
        "text": payload,
        "disable_web_page_preview": "true",
    }
    if reply_to_message_id is not None:
        params["reply_to_message_id"] = str(int(reply_to_message_id))
    try:
        data = _api(
            token,
            "sendMessage",
            params,
        )
    except Exception as exc:  # noqa: BLE001
        # Surface Telegram body (e.g. "chat not found") for CI logs.
        detail = str(exc)
        try:
            from urllib.error import HTTPError

            if isinstance(exc, HTTPError) and exc.fp is not None:
                body = exc.read().decode("utf-8", errors="replace")
                detail = f"{exc} | {body[:400]}"
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(detail) from exc
    return bool(data.get("ok"))


def _chats_from_updates(updates: list[dict]) -> list[dict]:
    found: dict[str, dict] = {}
    for upd in updates:
        msg = (
            upd.get("message")
            or upd.get("edited_message")
            or upd.get("my_chat_member")
            or upd.get("channel_post")
            or {}
        )
        chat = msg.get("chat") or {}
        if not chat and isinstance(upd.get("my_chat_member"), dict):
            chat = (upd.get("my_chat_member") or {}).get("chat") or {}
        if not chat.get("id"):
            continue
        cid = str(chat["id"])
        found[cid] = {
            "id": cid,
            "type": chat.get("type"),
            "title": chat.get("title") or chat.get("username") or chat.get("first_name") or "",
        }
    return list(found.values())


def diagnose_bot(token: str) -> dict:
    """One getUpdates call only — Telegram deletes updates after they are fetched."""
    me = _api(token, "getMe")
    hook = _api(token, "getWebhookInfo")
    updates_payload = _api(token, "getUpdates", {"limit": "100", "timeout": "0"})
    updates = updates_payload.get("result") or []
    return {
        "me": me.get("result") or {},
        "webhook": hook.get("result") or {},
        "update_count": len(updates),
        "updates_ok": bool(updates_payload.get("ok")),
        "chats": _chats_from_updates(updates),
    }


def _fmt_gate_value(gate_id: str, value) -> str:
    if value is None:
        return "—"
    if gate_id in {"paper_win_rate", "wf_javid"}:
        try:
            return f"{float(value) * 100:.1f}%"
        except (TypeError, ValueError):
            return str(value)
    if isinstance(value, float):
        return f"{value:.2f}" if value < 100 else f"{value:,.2f}"
    return str(value)


def _index_focus_block() -> str:
    try:
        from core_strategy import generate_signals
        from live_diagnostics import diagnose_no_trade
        from market_symbols import INDEX_SYMBOLS, NAME_FA
        from paper_trader import fetch_closed_ohlcv, latest_mark_price, strategy_for_preset

        cfg = strategy_for_preset("javid")
        lines: list[str] = []
        for symbol in INDEX_SYMBOLS:
            name = NAME_FA.get(symbol, symbol)
            try:
                ohlcv = fetch_closed_ohlcv(symbol, "4h", 400)
                mark = latest_mark_price(symbol)
                _, signals = generate_signals(ohlcv, cfg)
                last_i = len(ohlcv) - 1
                active = [s for s in signals if s.index == last_i]
                no_trade = diagnose_no_trade(ohlcv, cfg)
                if active:
                    sig = active[0]
                    side = "خرید" if sig.side.value == "long" else "فروش"
                    lines.append(
                        f"{name} · {symbol}:  {mark:,.2f}  ·  سیگنال {side}  ·  امتیاز {int(sig.score)}"
                    )
                else:
                    reason = (no_trade.get("reasons_fa") or ["بدون معامله"])[0]
                    lines.append(f"{name} · {symbol}:  {mark:,.2f}  ·  {reason}")
            except Exception as exc:  # noqa: BLE001
                lines.append(f"{name} · {symbol}:  خوانده نشد ({str(exc)[:80]})")
        body = "\n".join(lines) if lines else "وضعیت شاخص‌ها موجود نیست"
    except Exception as exc:  # noqa: BLE001
        body = f"شاخص‌ها الان خوانده نشد: {str(exc)[:120]}"
    return (
        "🎯  تمرکز پایش:  نزدک / اس‌اند‌پی / داو\n"
        f"{body}\n"
        "بیت‌کوین پایهٔ شواهد و گیت فاز ۲ می‌ماند.\n"
        f"{_index_demo_block()}"
    )


def _index_demo_block() -> str:
    account = None
    for path in (INDEX_DEMO_ACCOUNT_PATH, Path("docs/index_demo_account.json")):
        if path.exists():
            try:
                account = json.loads(path.read_text(encoding="utf-8"))
                break
            except json.JSONDecodeError:
                account = None
    if not account:
        return "🎮  Demo مجازی شاخص‌ها هنوز ساخته نشده."
    equity = account.get("equity")
    pnl = account.get("total_pnl")
    start = account.get("initial_equity") or 10_000
    n_open = account.get("n_open") or 0
    n_closed = account.get("n_closed") or 0
    pnl_s = f"{float(pnl):+,.2f}" if pnl is not None else "—"
    return (
        "🎮  Demo مجازی شاخص‌ها · نزدک / اس‌اند‌پی / داو\n"
        f"💰  شروع:  {float(start):,.0f} مجازی\n"
        f"💼  سرمایه فعلی:  {float(equity):,.2f}\n"
        f"📈  سود / زیان:  {pnl_s}\n"
        f"📂  باز:  {n_open}   ·   بسته‌شده:  {n_closed}\n"
        "سفارش واقعی خاموش است."
    )


def _nobitex_report_block() -> str:
    try:
        from nobitex_client import format_compare_lines

        body = format_compare_lines()
    except Exception as exc:  # noqa: BLE001
        body = f"نوبیتکس الان خوانده نشد: {str(exc)[:120]}"
    return (
        "🏦  نوبیتکس · فقط خواندن قیمت\n"
        f"{body}\n"
        "سفارش واقعی روی نوبیتکس خاموش است."
    )


def _index_signal_line(symbol: str) -> str:
    try:
        from market_symbols import is_index_symbol

        if is_index_symbol(symbol):
            return "🎯  این سیگنال از تمرکز پایش شاخص است.\n"
    except Exception:  # noqa: BLE001
        return ""
    return ""


def _nobitex_signal_line(symbol: str, entry: float) -> str:
    try:
        from market_symbols import is_crypto_symbol
        from nobitex_client import public_last_price

        if not is_crypto_symbol(symbol):
            return ""
        last = public_last_price(str(symbol).upper())
        diff = last - float(entry)
        digits = 2 if last >= 100 else 4
        return (
            f"🏦  نوبیتکس الان:  {last:,.{digits}f}\n"
            f"↔️  اختلاف با ورود سیگنال:  {diff:+,.{digits}f}\n"
        )
    except Exception:  # noqa: BLE001
        return "🏦  نوبیتکس:  قیمت این نماد الان خوانده نشد\n"


def format_group_signal(
    *,
    symbol: str,
    side: str,
    entry: float,
    stop_loss: float,
    take_profit: float,
    score: float,
    score_quality: Optional[str],
    signal_time: str,
    preset: str,
) -> str:
    side_fa = "خرید 🟢" if str(side).lower() == "long" else "فروش 🔴"
    q_map = {
        "a_plus": "عالی (A+)",
        "good": "خوب",
        "review": "متوسط — نیاز به بررسی",
        "weak": "ضعیف",
        "no_trade": "بدون معامله",
    }
    q = q_map.get((score_quality or "").lower(), score_quality or "نامشخص")
    preset_fa = "قوانین کامل (javid)" if str(preset).lower() == "javid" else str(preset)
    return (
        "📡  AJV  ·  سیگنال Paper\n"
        "────────────────────\n"
        "\n"
        f"🪙  نماد:  {symbol}\n"
        f"📐  سمت:  {side_fa}\n"
        f"⭐  امتیاز:  {int(score)} از ۲۴  —  {q}\n"
        "\n"
        f"▶️  ورود:  {entry:,.2f}\n"
        f"🛡  حد ضرر:  {stop_loss:,.2f}\n"
        f"🎯  حد سود:  {take_profit:,.2f}\n"
        "\n"
        f"📘  قوانین:  {preset_fa}\n"
        f"🕒  زمان کندل:  {signal_time}\n"
        f"{_index_signal_line(symbol)}"
        f"{_nobitex_signal_line(symbol, float(entry))}"
        "\n"
        "────────────────────\n"
        "ℹ️  فقط سیگنال آزمایشی است.\n"
        "🚫  سفارش واقعی و پول واقعی ارسال نمی‌شود.\n"
        f"🔗  {SITE_URL}"
    )


def format_demo_daily_report(
    *,
    account: dict,
    readiness: Optional[dict] = None,
) -> str:
    equity = account.get("equity")
    pnl = account.get("total_pnl")
    wr = account.get("win_rate")
    pf = account.get("profit_factor")
    n_closed = account.get("n_closed")
    n_open = account.get("n_open")
    n_wins = account.get("n_wins")
    dd = account.get("max_drawdown")
    preset = account.get("preset") or "javid"
    start = account.get("initial_equity") or 10_000
    pnl_s = f"{float(pnl):+,.2f}" if pnl is not None else "—"
    wr_s = f"{float(wr) * 100:.1f}%" if wr is not None else "—"
    pf_s = "∞" if pf is None else f"{float(pf):.2f}"
    dd_s = f"{float(dd) * 100:.1f}%" if dd is not None else "—"
    ready = readiness or {}
    if ready.get("phase2_ready"):
        ready_s = f"✅  تأیید شده  ({ready.get('progress_pct', '—')}٪)"
    else:
        ready_s = f"⏳  در حال تکمیل  ({ready.get('progress_pct', '—')}٪)"
    updated = (account.get("updated_at") or {}).get("label") or "—"
    preset_fa = "قوانین کامل (javid)" if str(preset).lower() == "javid" else str(preset)
    engine = _engine_status_lines()
    return (
        "📊  AJV  ·  گزارش روزانه\n"
        "────────────────────\n"
        "\n"
        f"{_index_focus_block()}\n"
        "\n"
        "────────────────────\n"
        "حساب Demo مجازی کریپتو · پایهٔ شواهد — بدون پول واقعی\n"
        "\n"
        f"📘  قوانین فعال:  {preset_fa}\n"
        f"💰  سرمایه شروع:  {float(start):,.0f} USDT\n"
        f"💼  سرمایه فعلی:  {float(equity):,.2f} USDT\n"
        f"📈  سود / زیان:  {pnl_s} USDT\n"
        "\n"
        f"✅  معاملات بسته‌شده:  {n_closed}\n"
        f"🏆  تعداد برد:  {n_wins}\n"
        f"📉  درصد برد:  {wr_s}\n"
        f"📂  معاملات باز:  {n_open}\n"
        f"💪  قدرت سود (PF):  {pf_s}\n"
        f"⚠️  بیشترین افت:  {dd_s}\n"
        "\n"
        f"🧭  آمادگی فاز بعد:  {ready_s}\n"
        f"🕒  به‌روزرسانی:  {updated}\n"
        "\n"
        "────────────────────\n"
        "⚙️  وضعیت انجین\n"
        f"{engine}\n"
        "\n"
        "────────────────────\n"
        f"{_nobitex_report_block()}\n"
        "\n"
        "────────────────────\n"
        "ℹ️  حساب Demo مجازی است.\n"
        "🏦  نوبیتکس فقط برای خواندن قیمت استفاده می‌شود.\n"
        "🚫  سفارش واقعی خاموش است.\n"
        "📡  سیگنال جدید جداگانه همان لحظه به گروه می‌آید.\n"
        f"🔗  {SITE_URL}"
    )


def _engine_status_lines() -> str:
    last_check = "—"
    symbols_checked = 0
    if CHECKS_PATH.exists():
        try:
            import pandas as pd

            checks = pd.read_csv(CHECKS_PATH)
            if not checks.empty:
                last_check = str(checks.iloc[-1].get("checked_at_utc") or "—")
                if "checked_at_utc" in checks.columns:
                    last_day = str(checks.iloc[-1]["checked_at_utc"])[:10]
                    today = checks[checks["checked_at_utc"].astype(str).str.startswith(last_day)]
                    symbols_checked = int(today["symbol"].nunique()) if "symbol" in today.columns else 0
        except Exception:  # noqa: BLE001
            pass

    live_today = 0
    last_live = "هنوز سیگنال زنده‌ای ثبت نشده"
    if SIGNALS_PATH.exists():
        try:
            import pandas as pd

            sigs = pd.read_csv(SIGNALS_PATH)
            if not sigs.empty and "source" in sigs.columns:
                live = sigs[sigs["source"].astype(str) == "live_paper"]
                if not live.empty:
                    last = live.iloc[-1]
                    last_live = (
                        f"{last.get('symbol')} · {last.get('side')} · "
                        f"امتیاز {last.get('score')} · {last.get('signal_time')}"
                    )
                    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                    live_today = int(
                        live["checked_at_utc"].astype(str).str.startswith(day).sum()
                    ) if "checked_at_utc" in live.columns else 0
        except Exception:  # noqa: BLE001
            pass

    return (
        f"آخرین بررسی:  {last_check}\n"
        f"نمادهای بررسی‌شده امروز:  {symbols_checked or '—'}\n"
        f"سیگنال زنده امروز:  {live_today}\n"
        f"آخرین سیگنال زنده:  {last_live}"
    )


def format_project_briefing(
    *,
    account: Optional[dict] = None,
    readiness: Optional[dict] = None,
) -> list[str]:
    """Full team briefing split into Telegram-safe chunks."""
    account = account or {}
    readiness = readiness or {}
    equity = account.get("equity")
    pnl = account.get("total_pnl")
    wr = account.get("win_rate")
    n_closed = account.get("n_closed")
    n_wins = account.get("n_wins")
    pf = account.get("profit_factor")
    dd = account.get("max_drawdown")
    pnl_s = f"{float(pnl):+,.2f}" if pnl is not None else "—"
    wr_s = f"{float(wr) * 100:.1f}%" if wr is not None else "—"
    pf_s = "∞" if pf is None else f"{float(pf):.2f}"
    dd_s = f"{float(dd) * 100:.1f}%" if dd is not None else "—"
    if readiness.get("phase2_ready"):
        ready_flag = f"✅  تأیید شده  ({readiness.get('progress_pct', '—')}٪)"
    else:
        ready_flag = f"⏳  هنوز کامل نشده  ({readiness.get('progress_pct', '—')}٪)"

    gates = readiness.get("gates") or []
    gate_lines = []
    for g in gates:
        mark = "✅" if g.get("ok") else "❌"
        cur = _fmt_gate_value(str(g.get("id") or ""), g.get("current"))
        tgt = _fmt_gate_value(str(g.get("id") or ""), g.get("target"))
        gate_lines.append(f"{mark}  {g.get('title_fa')}\n     الان: {cur}   |   هدف: {tgt}")
    gates_txt = "\n\n".join(gate_lines) if gate_lines else "—"

    part1 = (
        "🗂  AJV  ·  معرفی پروژه برای اعضا\n"
        "────────────────────\n"
        "\n"
        "۱) پروژه چیست؟\n"
        "\n"
        "AJV مخفف Amir · Javid · Vahid است.\n"
        "یک سیستم معاملاتی قانون‌محور با تمرکز پایش روی شاخص‌های آمریکا.\n"
        "\n"
        "🎯  تمرکز پایش:  NAS100 / US500 / US30\n"
        "📎  پایهٔ شواهد:  BTCUSDT\n"
        "⏱  تایم‌فریم:  ۴ ساعته\n"
        "🌍  ساعت مرجع:  America/New_York\n"
        "\n"
        "فلسفه کار:\n"
        "• اول بقا، بعد سود\n"
        "• بدون آموزش مدل ML\n"
        "• فقط قوانین شفاف و قابل‌اجرا\n"
        "\n"
        "────────────────────\n"
        "\n"
        "۲) الان در چه فازی هستیم؟\n"
        "\n"
        "✅  فاز ۱ — تحقیق و Paper:  تکمیل شده\n"
        "✅  فاز ۱٫۵ — Demo مجازی:  فعال\n"
        "⏸  فاز ۲ — سفارش صرافی:  گیت داخلی سبز است،\n"
        "    نوبیتکس فقط‌خواندنی وصل است و سفارش خاموش می‌ماند\n"
        f"\n{_nobitex_report_block()}\n"
        "\n"
        f"🧭  آمادگی داخلی:  {ready_flag}\n"
        "\n"
        "────────────────────\n"
        "\n"
        "۳) چه چیزهایی آماده است؟\n"
        "\n"
        "• موتور قوانین Sweep / MSS / CRT / Divergence / Scoring\n"
        "• مسیر اصلی:  javid (قوانین کامل)\n"
        "• مسیر پژوهشی جدید:  SFP (Swing Failure Pattern)\n"
        "• بک‌تست چندساله + Walk-Forward\n"
        "• ژورنال Paper چندنماد (BTC / ETH / SOL / BNB / LINK)\n"
        "• تمرکز پایش زنده: NAS100 / US500 / US30\n"
        "• حساب Demo مجازی با کارمزد و اسلیپیج\n"
        "• گزارش سایت + هشدار تلگرام\n"
        f"\n🔗  {SITE_URL}"
    )

    part2 = (
        "📘  AJV  ·  قوانین و وضعیت عددی\n"
        "────────────────────\n"
        "\n"
        "۴) قوانین اصلی مسیر javid\n"
        "\n"
        "• هم‌راستایی با روند بالاتر (HTF Bias)\n"
        "• فقط سشن London / New York\n"
        "• Liquidity Sweep + بازگشت به CRT\n"
        "• Divergence و Displacement در مسیر کامل\n"
        "• امتیاز ۲۴تایی (۱۲ فاکتور × ۰ تا ۲)\n"
        "• حداقل امتیاز ۱۶ — سیگنال Weak رد می‌شود\n"
        "• حداقل نسبت سود به ضرر:  ۲٫۵\n"
        "• هدف‌گیری نقدینگی + مدیریت Breakeven / Partial\n"
        "• ریسک حدود ۱٪ در حساب Demo مجازی\n"
        "\n"
        "────────────────────\n"
        "\n"
        "۵) وضعیت فعلی Demo مجازی\n"
        "\n"
        f"💼  سرمایه:  {float(equity):,.2f} USDT\n"
        f"📈  سود / زیان:  {pnl_s} USDT\n"
        f"✅  معاملات بسته‌شده:  {n_closed}\n"
        f"🏆  تعداد برد:  {n_wins}\n"
        f"📉  درصد برد:  {wr_s}\n"
        f"💪  قدرت سود (PF):  {pf_s}\n"
        f"⚠️  بیشترین افت:  {dd_s}\n"
        "\n"
        "────────────────────\n"
        "\n"
        "۶) گیت‌های آمادگی\n"
        "\n"
        f"{gates_txt}"
    )

    part3 = (
        "🛤  AJV  ·  مسیر طی‌شده و برنامه بعدی\n"
        "────────────────────\n"
        "\n"
        "۷) چه کارهایی انجام شده؟\n"
        "\n"
        "• پیاده‌سازی Rulebook قابل‌اجرا در کد\n"
        "• بک‌تست و Walk-Forward روی دادهٔ چندساله\n"
        "• Paper فقط‌خواندنی + ژورنال با تاریخ شمسی\n"
        "• Demo مجازی بدون نیاز به API صرافی\n"
        "• اتصال تلگرام گروه برای شفافیت تیم\n"
        "• افزودن استراتژی پژوهشی SFP برای مقایسه\n"
        "• تلاش برای Testnet بین‌المللی — فعلاً به‌خاطر\n"
        "  محدودیت منطقه متوقف شده است\n"
        "\n"
        "────────────────────\n"
        "\n"
        "۸) برنامه بعدی (معقول و امن)\n"
        "\n"
        "• ادامه Paper + Demo مجازی\n"
        "• مانیتور روزانه وضعیت در همین گروه\n"
        "• بدون پول واقعی تا دسترسی قانونی به صرافی تست\n"
        "• در صورت باز شدن صرافی مجاز: اتصال Testnet\n"
        "• Mainnet فقط بعد از پایداری طولانی Testnet\n"
        "\n"
        "────────────────────\n"
        "\n"
        "۹) نکته مهم برای اعضا\n"
        "\n"
        "⚠️  این پروژه تضمین سود نیست.\n"
        "همه عددها آزمایشی‌اند و سفارش واقعی خاموش است.\n"
        "\n"
        f"🔗  جزئیات کامل:\n{SITE_URL}"
    )
    return [part1, part2, part3]


def format_help() -> str:
    return (
        "🤖  AJV  ·  راهنمای دستورات بات\n"
        "────────────────────\n"
        "\n"
        "اعضای گروه می‌توانند این دستورها را بفرستند:\n"
        "\n"
        "/help     راهنمای دستورات\n"
        "/status   وضعیت Demo، نوبیتکس و آمادگی فاز بعد\n"
        "/demo     گزارش حساب Demo مجازی\n"
        "/rules    خلاصه قوانین مسیر اصلی (javid)\n"
        "/sfp      توضیح استراتژی پژوهشی SFP\n"
        "/site     لینک گزارش زنده\n"
        "\n"
        "────────────────────\n"
        "ℹ️  سؤال آزاد داخل حیطهٔ پروژه:\n"
        "بات را منشن کنید یا به پیامش ریپلای بزنید.\n"
        "مثلاً Sweep، امتیاز، ریسک، Demo، فاز ۲، SFP، نوبیتکس\n"
        "🚫  سفارش واقعی ارسال نمی‌شود."
    )


def format_rules_brief() -> str:
    return (
        "📘  AJV  ·  خلاصه قوانین مسیر اصلی (javid)\n"
        "────────────────────\n"
        "\n"
        "• هم‌راستایی با روند بالاتر (HTF Bias)\n"
        "• فقط سشن London / New York\n"
        "• Liquidity Sweep + بازگشت به CRT\n"
        "• Divergence و Displacement در مسیر کامل\n"
        "• امتیاز ۲۴تایی (۱۲ فاکتور × ۰ تا ۲)\n"
        "• حداقل امتیاز ۱۶ — سیگنال Weak رد می‌شود\n"
        "• حداقل نسبت سود به ضرر: ۲٫۵\n"
        "• هدف نقدینگی + مدیریت Breakeven / Partial\n"
        "• ریسک حدود ۱٪ در حساب Demo مجازی\n"
        "\n"
        "این مسیر اصلی تیم است.\n"
        f"🔗  {SITE_URL}"
    )


def format_site() -> str:
    return (
        "🔗  AJV  ·  گزارش زنده پروژه\n"
        "────────────────────\n"
        "\n"
        f"{SITE_URL}\n"
        "\n"
        "خانه سایت لندینگ است. بخش‌ها جدا هستند:\n"
        "• عملیات زنده\n"
        "• Demo مجازی\n"
        "• ژورنال Paper\n"
        "• گزارش بازارها\n"
        "• گزارش SMT\n"
        "• قوانین و آموزش"
    )


def format_sfp_briefing() -> str:
    return (
        "🆕  AJV  ·  استراتژی پژوهشی جدید: SFP\n"
        "────────────────────\n"
        "\n"
        "SFP مخفف Swing Failure Pattern است.\n"
        "یک preset جدا برای تحقیق و مقایسه —\n"
        "نه جایگزین مسیر اصلی تیم.\n"
        "\n"
        "────────────────────\n"
        "\n"
        "📌  تعریف ساده\n"
        "\n"
        "🟢  Bullish SFP\n"
        "سایه زیر کف سوئینگ نفوذ می‌کند،\n"
        "اما قیمت بالای همان سطح بسته می‌شود.\n"
        "\n"
        "🔴  Bearish SFP\n"
        "سایه بالای سقف سوئینگ نفوذ می‌کند،\n"
        "اما قیمت زیر همان سطح بسته می‌شود.\n"
        "\n"
        "▶️  ورود روی همان کندل failure است\n"
        "(بدون انتظار برای تأیید MSS).\n"
        "\n"
        "────────────────────\n"
        "\n"
        "⚙️  قوانین فعال SFP\n"
        "\n"
        "• هم‌راستایی HTF + سشن London / NY\n"
        "• CRT reclaim + Divergence\n"
        "• امتیاز حداقل ۱۶ (Weak رد می‌شود)\n"
        "• نسبت سود به ضرر حداقل ۲٫۵\n"
        "• هدف نقدینگی\n"
        "• Displacement و CRT-sweep فعلاً hard-gate نیستند\n"
        "\n"
        "────────────────────\n"
        "\n"
        "📊  جمع‌بندی پژوهشی\n"
        "\n"
        "• در بک‌تست فعلی از javid ضعیف‌تر مانده است\n"
        "• برای مقایسه و یادگیری نگه داشته شده\n"
        "• مسیر اصلی تیم همچنان:\n"
        "  javid + Paper + Demo مجازی\n"
        "\n"
        "در سایت، تب SFP را هم می‌توانید ببینید.\n"
        f"\n🔗  {SITE_URL}"
    )


def send_sfp_briefing() -> dict:
    status = {
        "attempted": False,
        "sent": False,
        "skipped_reason": None,
        "at_utc": datetime.now(timezone.utc).isoformat(),
        "kind": "sfp_briefing",
    }
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = _clean_chat_id(os.environ.get("TELEGRAM_CHAT_ID", ""))
    if not token or not chat_id:
        status["skipped_reason"] = "missing_telegram_secrets"
        return status
    status["attempted"] = True
    try:
        ok = send_telegram_message(format_sfp_briefing())
        status["sent"] = bool(ok)
        if not ok:
            status["skipped_reason"] = "telegram_http_failed"
    except Exception as exc:  # noqa: BLE001
        status["skipped_reason"] = f"error:{exc}"
    return status


def send_project_briefing(
    *,
    account_path: Path = DEMO_ACCOUNT_PATH,
    readiness_path: Path = READINESS_PATH,
) -> dict:
    status = {
        "attempted": False,
        "sent": False,
        "parts_sent": 0,
        "skipped_reason": None,
        "at_utc": datetime.now(timezone.utc).isoformat(),
        "kind": "project_briefing",
    }
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = _clean_chat_id(os.environ.get("TELEGRAM_CHAT_ID", ""))
    if not token or not chat_id:
        status["skipped_reason"] = "missing_telegram_secrets"
        return status

    account = {}
    readiness = {}
    if account_path.exists():
        account = json.loads(account_path.read_text(encoding="utf-8"))
    if readiness_path.exists():
        readiness = json.loads(readiness_path.read_text(encoding="utf-8"))

    parts = format_project_briefing(account=account, readiness=readiness)
    status["attempted"] = True
    sent = 0
    try:
        for part in parts:
            if send_telegram_message(part):
                sent += 1
            else:
                status["skipped_reason"] = "telegram_http_failed"
                break
        status["parts_sent"] = sent
        status["sent"] = sent == len(parts)
        if status["sent"]:
            state = _load_state()
            state["last_project_briefing_utc"] = status["at_utc"]
            _save_state(state)
    except Exception as exc:  # noqa: BLE001
        status["skipped_reason"] = f"error:{exc}"
        status["parts_sent"] = sent
    return status


def format_index_demo_launch(account: dict) -> str:
    return (
        "🎮  AJV  ·  Demo مجازی شاخص‌ها فعال شد\n"
        "────────────────────\n"
        "\n"
        "تمرکز اجرا:  NAS100 / US500 / US30\n"
        f"💰  سرمایه شروع:  {float(account.get('initial_equity') or 10000):,.0f} مجازی\n"
        f"💼  سرمایه فعلی:  {float(account.get('equity') or 0):,.2f}\n"
        f"📂  معاملات بسته‌شده:  {account.get('n_closed') or 0}\n"
        f"📈  سود / زیان تاریخی شبیه‌سازی:  {float(account.get('total_pnl') or 0):+,.2f}\n"
        "\n"
        "از این به بعد هر ورود و خروج مجازی همین سه نماد جداگانه خبر داده می‌شود.\n"
        "🚫  سفارش واقعی و پول واقعی خاموش است.\n"
        f"🔗  {SITE_URL}"
    )


def format_index_demo_trade(row: dict, account: dict, *, event: str) -> str:
    symbol = str(row.get("symbol") or "")
    side = "خرید" if str(row.get("side") or "").lower() == "long" else "فروش"
    entry = row.get("entry_fill")
    if event == "open":
        return (
            "🟢  AJV  ·  ورود Demo مجازی شاخص\n"
            "────────────────────\n"
            "\n"
            f"🪙  نماد:  {symbol}\n"
            f"📐  سمت:  {side}\n"
            f"▶️  ورود مجازی:  {float(entry):,.2f}\n"
            f"🛡  حد ضرر:  {float(row.get('stop_loss')):,.2f}\n"
            f"🎯  حد سود:  {float(row.get('take_profit')):,.2f}\n"
            f"💼  سرمایه Demo شاخص:  {float(account.get('equity') or 0):,.2f}\n"
            "\n"
            "🚫  این معامله مجازی است؛ سفارش واقعی ارسال نشد.\n"
            f"🔗  {SITE_URL}"
        )
    pnl = row.get("pnl_usdt")
    pnl_s = f"{float(pnl):+,.2f}" if pnl is not None and str(pnl) != "nan" else "—"
    result = "برد" if str(row.get("win")).lower() in {"true", "1"} else "باخت"
    exit_fill = row.get("exit_fill")
    exit_s = f"{float(exit_fill):,.2f}" if exit_fill is not None and str(exit_fill) != "nan" else "—"
    return (
        "🏁  AJV  ·  خروج Demo مجازی شاخص\n"
        "────────────────────\n"
        "\n"
        f"🪙  نماد:  {symbol}\n"
        f"📐  سمت:  {side}\n"
        f"⏹  خروج مجازی:  {exit_s}\n"
        f"📈  سود / زیان:  {pnl_s}\n"
        f"📌  نتیجه:  {result}\n"
        f"💼  سرمایه Demo شاخص:  {float(account.get('equity') or 0):,.2f}\n"
        "\n"
        "🚫  این معامله مجازی است؛ سفارش واقعی ارسال نشد.\n"
        f"🔗  {SITE_URL}"
    )


def maybe_notify_index_demo_events() -> dict:
    """Notify launch once, then every new virtual index Demo open/close."""
    status = {
        "attempted": False,
        "sent": 0,
        "skipped_reason": None,
        "at_utc": datetime.now(timezone.utc).isoformat(),
        "kind": "index_demo",
    }
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        status["skipped_reason"] = "missing_telegram_secrets"
        return status
    if not INDEX_DEMO_ACCOUNT_PATH.exists():
        status["skipped_reason"] = "missing_index_demo_account"
        return status

    status["attempted"] = True
    account = json.loads(INDEX_DEMO_ACCOUNT_PATH.read_text(encoding="utf-8"))
    state = _load_state()
    seen = set(state.get("index_demo_events") or [])
    sent = 0

    try:
        import pandas as pd

        trades = (
            pd.read_csv(INDEX_DEMO_TRADES_PATH)
            if INDEX_DEMO_TRADES_PATH.exists()
            else pd.DataFrame()
        )
    except Exception as exc:  # noqa: BLE001
        status["skipped_reason"] = f"bad_index_demo_trades:{exc}"
        return status

    current_keys: list[str] = []
    if not trades.empty:
        for _, row in trades.iterrows():
            key_base = str(row.get("trade_key") or f"{row.get('symbol')}|{row.get('signal_time')}")
            st = str(row.get("status") or "")
            current_keys.append(f"{key_base}|{st}")

    if not state.get("index_demo_launched"):
        try:
            launched = send_telegram_message(format_index_demo_launch(account))
        except Exception as exc:  # noqa: BLE001
            status["skipped_reason"] = f"error:{exc}"
            return status
        if launched:
            sent += 1
            state["index_demo_launched"] = True
            seen.update(current_keys)
            state["index_demo_events"] = sorted(seen)
            _save_state(state)
        else:
            status["skipped_reason"] = "telegram_http_failed"
            return status

    if not trades.empty:
        trades = trades.sort_values("signal_time")
        for _, row in trades.iterrows():
            key_base = str(row.get("trade_key") or f"{row.get('symbol')}|{row.get('signal_time')}")
            st = str(row.get("status") or "")
            event_key = f"{key_base}|{st}"
            if event_key in seen:
                continue
            event = "open" if st == "open" else "close"
            if st not in {"open", "closed"}:
                seen.add(event_key)
                continue
            try:
                ok = send_telegram_message(format_index_demo_trade(row.to_dict(), account, event=event))
            except Exception as exc:  # noqa: BLE001
                status["skipped_reason"] = f"error:{exc}"
                break
            if ok:
                sent += 1
                seen.add(event_key)
            else:
                status["skipped_reason"] = "telegram_http_failed"
                break

    state["index_demo_events"] = sorted(seen)[-400:]
    _save_state(state)
    status["sent"] = sent
    return status


def maybe_notify_demo_daily(
    *,
    account_path: Path = DEMO_ACCOUNT_PATH,
    readiness_path: Path = READINESS_PATH,
    force: bool = False,
) -> dict:
    """Send at most one Demo daily digest per UTC day (unless force=True)."""
    status = {
        "attempted": False,
        "sent": False,
        "skipped_reason": None,
        "at_utc": datetime.now(timezone.utc).isoformat(),
        "kind": "demo_daily",
    }
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        status["skipped_reason"] = "missing_telegram_secrets"
        return status

    if not account_path.exists():
        status["skipped_reason"] = "missing_demo_account"
        return status

    try:
        account = json.loads(account_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        status["skipped_reason"] = "bad_demo_account_json"
        return status

    readiness = None
    if readiness_path.exists():
        try:
            readiness = json.loads(readiness_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            readiness = None

    day_key = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    state = _load_state()
    sent_days = set(state.get("demo_daily_dates") or [])
    if (not force) and day_key in sent_days:
        status["skipped_reason"] = "already_sent_today"
        return status

    text = format_demo_daily_report(account=account, readiness=readiness)
    status["attempted"] = True
    try:
        ok = send_telegram_message(text)
        status["sent"] = bool(ok)
        if ok:
            sent_days.add(day_key)
            state["demo_daily_dates"] = sorted(sent_days)[-60:]
            state["last_demo_daily_utc"] = status["at_utc"]
            _save_state(state)
        else:
            status["skipped_reason"] = "telegram_http_failed"
    except Exception as exc:  # noqa: BLE001
        status["skipped_reason"] = f"error:{exc}"
    return status


def maybe_notify_paper_signal(
    *,
    symbol: str,
    side: str,
    entry: float,
    stop_loss: float,
    take_profit: float,
    score: Optional[float],
    score_quality: Optional[str],
    signal_time: str,
    min_score: int = MIN_SCORE_DEFAULT,
    preset: str = "javid",
) -> dict:
    """Notify when score >= min_score. Returns status dict for logs/CI."""
    status = {
        "attempted": False,
        "sent": False,
        "skipped_reason": None,
        "at_utc": datetime.now(timezone.utc).isoformat(),
    }
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        status["skipped_reason"] = "missing_telegram_secrets"
        return status

    if score is None or float(score) < float(min_score):
        status["skipped_reason"] = f"score_below_{min_score}"
        return status

    state = _load_state()
    notified = set(state.get("notified") or [])
    key = _key(symbol, signal_time, side)
    if key in notified:
        status["skipped_reason"] = "already_notified"
        return status

    text = format_group_signal(
        symbol=symbol,
        side=side,
        entry=entry,
        stop_loss=stop_loss,
        take_profit=take_profit,
        score=float(score),
        score_quality=score_quality,
        signal_time=signal_time,
        preset=preset,
    )
    status["attempted"] = True
    try:
        ok = send_telegram_message(text)
        status["sent"] = bool(ok)
        if ok:
            notified.add(key)
            state["notified"] = list(notified)[-200:]
            state["last_sent_utc"] = status["at_utc"]
            _save_state(state)
        else:
            status["skipped_reason"] = "telegram_http_failed"
    except Exception as exc:  # noqa: BLE001
        status["skipped_reason"] = f"error:{exc}"
    return status


def notify_pending_live_signals(
    *,
    signals_path: Path = SIGNALS_PATH,
    min_score: int = MIN_SCORE_DEFAULT,
) -> dict:
    """Send Telegram alerts for live paper signals that are not yet notified."""
    status = {
        "attempted": False,
        "sent": 0,
        "skipped": 0,
        "pending": 0,
        "skipped_reason": None,
        "at_utc": datetime.now(timezone.utc).isoformat(),
        "kind": "live_signals",
    }
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        status["skipped_reason"] = "missing_telegram_secrets"
        return status
    if not signals_path.exists():
        status["skipped_reason"] = "missing_signals"
        return status

    import pandas as pd

    df = pd.read_csv(signals_path)
    if df.empty:
        return status
    if "source" in df.columns:
        df = df[df["source"].astype(str) == "live_paper"].copy()
    status["pending"] = int(len(df))
    status["attempted"] = True
    for _, row in df.iterrows():
        result = maybe_notify_paper_signal(
            symbol=str(row.get("symbol") or ""),
            side=str(row.get("side") or ""),
            entry=float(row.get("entry") or 0.0),
            stop_loss=float(row.get("stop_loss") or 0.0),
            take_profit=float(row.get("take_profit") or 0.0),
            score=None if pd.isna(row.get("score")) else float(row.get("score")),
            score_quality=None if pd.isna(row.get("score_quality")) else str(row.get("score_quality")),
            signal_time=str(row.get("signal_time") or ""),
            min_score=min_score,
            preset=str(row.get("preset") or "javid"),
        )
        if result.get("sent"):
            status["sent"] += 1
        else:
            status["skipped"] += 1
    return status


def main() -> None:
    import argparse

    p = argparse.ArgumentParser(description="AJV Telegram notify / discover helpers")
    p.add_argument("--test", action="store_true", help="Send a test ping to TELEGRAM_CHAT_ID")
    p.add_argument(
        "--demo-daily",
        action="store_true",
        help="Send virtual Demo daily digest (once per UTC day)",
    )
    p.add_argument(
        "--notify-signals",
        action="store_true",
        help="Send Telegram alerts for new live paper signals",
    )
    p.add_argument(
        "--notify-index-demo",
        action="store_true",
        help="Notify index virtual Demo launch and trade events",
    )
    p.add_argument(
        "--project-briefing",
        action="store_true",
        help="Send full project status briefing to the group",
    )
    p.add_argument(
        "--sfp-briefing",
        action="store_true",
        help="Send SFP strategy note to the group",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="With --demo-daily, send even if already sent today",
    )
    p.add_argument(
        "--discover",
        action="store_true",
        help="List recent chat ids seen by the bot (needs TELEGRAM_BOT_TOKEN)",
    )
    p.add_argument(
        "--clear-webhook",
        action="store_true",
        help="Delete webhook so getUpdates/discover works",
    )
    p.add_argument(
        "--post-file",
        type=str,
        default="",
        help="Send raw UTF-8 text file contents to the group (RTL applied)",
    )
    args = p.parse_args()

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    if args.clear_webhook:
        if not token:
            print("Set TELEGRAM_BOT_TOKEN first.")
            raise SystemExit(1)
        data = _api(token, "deleteWebhook", {"drop_pending_updates": "false"})
        print("webhook cleared" if data.get("ok") else data)
        return

    if args.discover:
        if not token:
            print("Set TELEGRAM_BOT_TOKEN first.")
            raise SystemExit(1)
        diag = diagnose_bot(token)
        me = diag["me"]
        print(
            f"Bot: @{me.get('username')} | privacy_read_all={me.get('can_read_all_group_messages')}"
        )
        wh = diag["webhook"].get("url") or ""
        if wh:
            print(f"WARNING: webhook is set ({wh}) — getUpdates may stay empty.")
            print("Clear it with: python notify_telegram.py --clear-webhook")
        print(f"Pending updates: {diag['update_count']}")
        chats = diag.get("chats") or []
        if not chats:
            print(
                "\nNo chats yet. Do ALL of these, then retry:\n"
                "  1) BotFather → /setprivacy → Disable\n"
                "  2) Add @bot to the GROUP\n"
                "  3) In the GROUP send: @your_bot_username hi\n"
                "  4) Also open PRIVATE chat with the bot and send /start\n"
                "Alternative: add @RawDataBot or @getidsbot to the group and read chat id."
            )
            raise SystemExit(2)
        print("Chats the bot can see:")
        for c in chats:
            mark = " ← GROUP/SUPERGROUP" if str(c["id"]).startswith("-") else ""
            print(f"  id={c['id']}  type={c['type']}  title={c['title']}{mark}")
        return

    if args.notify_signals:
        st = notify_pending_live_signals()
        print(st)
        raise SystemExit(0 if st.get("skipped_reason") in {None, "missing_telegram_secrets", "missing_signals"} else 1)

    if args.notify_index_demo:
        try:
            from demo_trader import sync_index_demo_account

            sync_index_demo_account(days=700, resolve_paper=True)
        except Exception as exc:  # noqa: BLE001
            print(f"index demo sync skipped: {exc}")
        st = maybe_notify_index_demo_events()
        print(st)
        raise SystemExit(0 if st.get("skipped_reason") in {None, "missing_telegram_secrets"} else 1)

    if args.demo_daily:
        # Sync demo numbers first when possible.
        try:
            from demo_trader import sync_demo_account

            from demo_trader import sync_index_demo_account

            sync_demo_account(days=400, resolve_paper=True)
            sync_index_demo_account(days=700, resolve_paper=False)
        except Exception as exc:  # noqa: BLE001
            print(f"demo sync skipped: {exc}")
        st = maybe_notify_demo_daily(force=bool(args.force))
        print(st)
        raise SystemExit(0 if st.get("sent") or st.get("skipped_reason") == "already_sent_today" else 1)

    if args.project_briefing:
        try:
            from demo_trader import sync_demo_account

            sync_demo_account(days=400, resolve_paper=False)
        except Exception as exc:  # noqa: BLE001
            print(f"demo sync skipped: {exc}")
        st = send_project_briefing()
        print(st)
        raise SystemExit(0 if st.get("sent") else 1)

    if args.sfp_briefing:
        st = send_sfp_briefing()
        print(st)
        raise SystemExit(0 if st.get("sent") else 1)

    if args.post_file:
        if not token or not chat:
            print("Need TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID")
            raise SystemExit(1)
        path = Path(args.post_file)
        if not path.exists():
            print(f"post file not found: {path}")
            raise SystemExit(1)
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            print("post file is empty")
            raise SystemExit(1)
        # Telegram hard limit ~4096; split on blank lines if needed.
        chunks: list[str] = []
        if len(text) <= 3900:
            chunks = [text]
        else:
            buf: list[str] = []
            size = 0
            for para in text.split("\n\n"):
                add = len(para) + (2 if buf else 0)
                if buf and size + add > 3900:
                    chunks.append("\n\n".join(buf))
                    buf = [para]
                    size = len(para)
                else:
                    buf.append(para)
                    size += add
            if buf:
                chunks.append("\n\n".join(buf))
        sent = 0
        for chunk in chunks:
            if send_telegram_message(chunk):
                sent += 1
        print({"ok": sent == len(chunks), "parts": len(chunks), "sent": sent})
        raise SystemExit(0 if sent == len(chunks) else 1)

    if args.test:
        if not token or not chat:
            print("Need TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID")
            raise SystemExit(1)
        chat_clean = _clean_chat_id(chat)
        print(f"Using chat_id={chat_clean!r}")
        try:
            ok = send_telegram_message(
                "✅  AJV  ·  تست اتصال تلگرام\n"
                "────────────────────\n"
                "\n"
                "اتصال گروه برقرار است.\n"
                "\n"
                "از این به بعد گزارش‌ها با قالب مرتب و RTL ارسال می‌شوند:\n"
                "• سیگنال Paper با امتیاز بالا\n"
                "• گزارش روزانه Demo مجازی\n"
                "• اطلاع‌رسانی وضعیت پروژه\n"
                "\n"
                "🚫  سفارش واقعی ارسال نمی‌شود.\n"
                f"🔗  {SITE_URL}"
            )
        except Exception as exc:  # noqa: BLE001
            print(f"failed: {exc}")
            raise SystemExit(1)
        print("sent" if ok else "failed")
        raise SystemExit(0 if ok else 1)

    p.print_help()


if __name__ == "__main__":
    main()
