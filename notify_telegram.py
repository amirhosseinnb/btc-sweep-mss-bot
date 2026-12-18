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
READINESS_PATH = Path("data/paper_readiness.json")
MIN_SCORE_DEFAULT = 19
SITE_URL = "https://amirhosseinnb.github.io/btc-sweep-mss-bot/"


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


def send_telegram_message(text: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = _clean_chat_id(os.environ.get("TELEGRAM_CHAT_ID", ""))
    if not token or not chat_id:
        return False
    payload = rtl_fa(text)
    try:
        data = _api(
            token,
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": payload,
                "disable_web_page_preview": "true",
            },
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
    side_fa = "خرید (Long)" if str(side).lower() == "long" else "فروش (Short)"
    q_map = {
        "a_plus": "عالی A+",
        "good": "خوب",
        "review": "متوسط / بررسی",
        "weak": "ضعیف",
        "no_trade": "بدون معامله",
    }
    q = q_map.get((score_quality or "").lower(), score_quality or "—")
    return (
        "📡 AJV | سیگنال جدید Paper\n"
        "\n"
        f"نماد: {symbol}\n"
        f"سمت: {side_fa}\n"
        f"امتیاز: {int(score)} از ۲۴ ({q})\n"
        f"ورود: {entry}\n"
        f"حد ضرر (SL): {stop_loss}\n"
        f"حد سود (TP): {take_profit}\n"
        f"قوانین: {preset}\n"
        f"زمان کندل: {signal_time}\n"
        "\n"
        "این فقط سیگنال آزمایشی است.\n"
        "هیچ سفارش واقعی / پول واقعی ارسال نمی‌شود.\n"
        f"گزارش زنده: {SITE_URL}"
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
    ready_flag = "✅ سبز" if ready.get("phase2_ready") else "⏳ هنوز نه"
    ready_s = f"{ready_flag} ({ready.get('progress_pct', '—')}٪)"
    updated = (account.get("updated_at") or {}).get("label") or "—"
    return (
        "📊 AJV | گزارش روزانه حساب Demo مجازی\n"
        "\n"
        "وضعیت حساب آزمایشی (بدون پول واقعی):\n"
        f"• قوانین فعال: {preset}\n"
        f"• سرمایه شروع: {float(start):,.0f} USDT\n"
        f"• سرمایه الان: {float(equity):,.2f} USDT\n"
        f"• سود/زیان: {pnl_s} USDT\n"
        f"• معاملات بسته‌شده: {n_closed} (برد {n_wins} · WR {wr_s})\n"
        f"• معاملات باز: {n_open}\n"
        f"• قدرت سود (PF): {pf_s}\n"
        f"• بیشترین افت: {dd_s}\n"
        f"• آمادگی فاز بعد: {ready_s}\n"
        f"• آخرین به‌روزرسانی: {updated}\n"
        "\n"
        "یادآوری:\n"
        "• این حساب مجازی است و به صرافی وصل نیست\n"
        "• سفارش واقعی خاموش است\n"
        f"• جزئیات: {SITE_URL}"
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
    pf = account.get("profit_factor")
    pnl_s = f"{float(pnl):+,.2f}" if pnl is not None else "—"
    wr_s = f"{float(wr) * 100:.1f}%" if wr is not None else "—"
    pf_s = "∞" if pf is None else f"{float(pf):.2f}"
    ready_flag = "تأیید شده ✅" if readiness.get("phase2_ready") else "هنوز تأیید نشده ⏳"
    gates = readiness.get("gates") or []
    gate_lines = []
    for g in gates:
        mark = "✅" if g.get("ok") else "❌"
        gate_lines.append(f"{mark} {g.get('title_fa')}: {g.get('current')} / {g.get('target')}")
    gates_txt = "\n".join(gate_lines) if gate_lines else "—."

    part1 = (
        "📣 AJV | گزارش کامل وضعیت پروژه برای اعضا\n"
        "\n"
        "۱) پروژه چیست؟\n"
        "AJV (Amir · Javid · Vahid) یک سیستم معاملاتی قانون‌محور روی کریپتو است.\n"
        "تمرکز اصلی: BTCUSDT تایم‌فریم ۴ ساعته · ساعت America/New_York\n"
        "فلسفه: اول بقا، بعد سود · بدون Train مدل ML · فقط قوانین شفاف\n"
        "\n"
        "۲) الان در چه فازی هستیم؟\n"
        "فاز ۱ تحقیق + Paper تمام شده.\n"
        "فاز ۱٫۵ Demo مجازی فعال است.\n"
        "فاز ۲ صرافی (Testnet) از نظر گیت‌های داخلی آماده است،\n"
        "ولی به‌خاطر محدودیت منطقه‌ای Binance/Bybit هنوز به صرافی وصل نیستیم.\n"
        f"وضعیت آمادگی داخلی: {ready_flag} ({readiness.get('progress_pct', '—')}٪)\n"
        "\n"
        "۳) چه چیزهایی الان داریم؟\n"
        "• موتور قوانین Sweep / MSS / CRT / Divergence / Scoring\n"
        "• Preset اصلی javid (قوانین کامل)\n"
        "• Preset پژوهشی SFP\n"
        "• بک‌تست + Walk-Forward + گزارش سایت\n"
        "• Paper ژورنال چندنماد (BTC/ETH/SOL/BNB/LINK)\n"
        "• حساب Demo مجازی با کارمزد و اسلیپیج\n"
        "• هشدار تلگرام سیگنال قوی + گزارش روزانه Demo\n"
        f"• سایت زنده: {SITE_URL}"
    )

    part2 = (
        "📣 AJV | قوانین و اعداد فعلی\n"
        "\n"
        "۴) قوانین اصلی (preset javid):\n"
        "• HTF Bias + سشن London/NY\n"
        "• Liquidity Sweep + CRT reclaim\n"
        "• Divergence + Displacement در مسیر کامل\n"
        "• امتیاز ۲۴تایی (۱۲ فاکتور × ۰ تا ۲)\n"
        "• حداقل امتیاز ۱۶ · Weak رد می‌شود\n"
        "• حداقل R:R = ۲٫۵ · هدف نقدینگی\n"
        "• مدیریت معامله: Breakeven + Partial\n"
        "• ریسک حدود ۱٪ در Demo مجازی\n"
        "\n"
        "۵) وضعیت Demo مجازی الان:\n"
        f"• سرمایه: {float(equity):,.2f} USDT\n"
        f"• سود/زیان: {pnl_s} USDT\n"
        f"• معاملات بسته‌شده: {n_closed}\n"
        f"• Win-rate: {wr_s}\n"
        f"• Profit Factor: {pf_s}\n"
        "\n"
        "۶) گیت‌های آمادگی:\n"
        f"{gates_txt}"
    )

    part3 = (
        "📣 AJV | چه کار کرده‌ایم و بعد چه می‌کنیم؟\n"
        "\n"
        "۷) کارهایی که انجام شده:\n"
        "• پیاده‌سازی Rulebook قابل‌اجرا\n"
        "• بک‌تست چندساله و Walk-Forward\n"
        "• Paper فقط‌خواندنی + ژورنال شمسی\n"
        "• Demo مجازی بدون نیاز به API صرافی\n"
        "• اتصال تلگرام گروه برای شفافیت تیم\n"
        "• تلاش برای Binance/Bybit Testnet → به‌خاطر محدودیت منطقه متوقف شد\n"
        "\n"
        "۸) برنامه بعدی (معقول):\n"
        "• ادامه Paper + Demo مجازی و مانیتور روزانه در گروه\n"
        "• بدون پول واقعی تا دسترسی قانونی به صرافی تست\n"
        "• اگر صرافی مجاز باز شد: اتصال Testnet\n"
        "• Mainnet فقط بعد از پایداری طولانی Testnet\n"
        "\n"
        "۹) نکته مهم برای اعضا:\n"
        "این پروژه تضمین سود نیست.\n"
        "همه عددها آزمایشی‌اند و سفارش واقعی خاموش است.\n"
        f"جزئیات کامل: {SITE_URL}"
    )
    return [part1, part2, part3]


def format_sfp_briefing() -> str:
    return (
        "🆕 AJV | استراتژی جدید: SFP\n"
        "\n"
        "SFP یعنی Swing Failure Pattern.\n"
        "یک preset پژوهشی جدا از مسیر اصلی javid است.\n"
        "\n"
        "تعریف:\n"
        "• Bullish SFP: سایه زیر swing low نفوذ می‌کند، close بالای همان سطح برمی‌گردد\n"
        "• Bearish SFP: سایه بالای swing high نفوذ می‌کند، close زیر همان سطح برمی‌گردد\n"
        "• ورود روی همان کندل failure (بدون انتظار MSS)\n"
        "\n"
        "قوانین فعال SFP:\n"
        "• HTF Bias + سشن London/NY\n"
        "• CRT reclaim + Divergence\n"
        "• امتیاز ≥ ۱۶ (Weak رد می‌شود)\n"
        "• R:R ≥ ۲٫۵ · هدف نقدینگی\n"
        "• Displacement و CRT-sweep عمداً hard-gate نیستند\n"
        "\n"
        "نتیجهٔ پژوهشی فعلی:\n"
        "• نسبت به javid ضعیف‌تر مانده\n"
        "• برای مقایسه و تحقیق نگه داشته شده\n"
        "• مسیر اصلی تیم هنوز javid + Demo مجازی است\n"
        "\n"
        "در سایت تب SFP را هم می‌توانید ببینید.\n"
        f"{SITE_URL}"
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

    if score is None or float(score) < min_score:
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

    if args.demo_daily:
        # Sync demo numbers first when possible.
        try:
            from demo_trader import sync_demo_account

            sync_demo_account(days=400, resolve_paper=True)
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

    if args.test:
        if not token or not chat:
            print("Need TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID")
            raise SystemExit(1)
        chat_clean = _clean_chat_id(chat)
        print(f"Using chat_id={chat_clean!r}")
        try:
            ok = send_telegram_message(
                "✅ AJV تست تلگرام\n"
                "اگر این را می‌بینی، اتصال گروه درست است.\n"
                "گزارش روزانه Demo مجازی هم از همین مسیر می‌آید.\n"
                "سفارش واقعی ارسال نمی‌شود.\n"
                f"{SITE_URL}"
            )
        except Exception as exc:  # noqa: BLE001
            print(f"failed: {exc}")
            raise SystemExit(1)
        print("sent" if ok else "failed")
        raise SystemExit(0 if ok else 1)

    p.print_help()


if __name__ == "__main__":
    main()
