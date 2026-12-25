"""
AJV Telegram group assistant.

Phase 1: slash commands (/help /status /demo /rules /sfp /site)
Phase 2: free-text Q&A when the bot is @mentioned or replied to.
         Answers cover the project domain via curated knowledge retrieval
         (rules, Demo, SFP, phases, risk, …) — not open-world chat.

Requires:
  TELEGRAM_BOT_TOKEN
  TELEGRAM_CHAT_ID   (only this chat is answered)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from notify_telegram import (
    DEMO_ACCOUNT_PATH,
    READINESS_PATH,
    SITE_URL,
    _api,
    _clean_chat_id,
    format_demo_daily_report,
    format_help,
    format_project_briefing,
    format_rules_brief,
    format_sfp_briefing,
    format_site,
    send_telegram_message,
)
from telegram_kb import answer_from_kb, domain_fallback, normalize_question

OFFSET_PATH = Path("data/telegram_updates_offset.json")


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _load_offset() -> int:
    data = _load_json(OFFSET_PATH)
    try:
        return int(data.get("offset") or 0)
    except (TypeError, ValueError):
        return 0


def _save_offset(offset: int) -> None:
    OFFSET_PATH.parent.mkdir(parents=True, exist_ok=True)
    OFFSET_PATH.write_text(
        json.dumps(
            {
                "offset": int(offset),
                "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def get_bot_identity(token: str) -> dict:
    me = (_api(token, "getMe").get("result") or {})
    return {
        "id": me.get("id"),
        "username": (me.get("username") or "").lower(),
    }


def _parse_command(text: str) -> str | None:
    raw = (text or "").strip()
    if not raw.startswith("/"):
        return None
    first = raw.split()[0]
    cmd = first[1:].split("@", 1)[0].lower().strip()
    return cmd or None


def _is_addressed_to_bot(msg: dict, bot: dict) -> bool:
    """True if message mentions the bot or replies to a bot message."""
    bot_id = bot.get("id")
    bot_user = (bot.get("username") or "").lower()
    text = msg.get("text") or ""

    # Reply to bot
    reply = msg.get("reply_to_message") or {}
    reply_from = reply.get("from") or {}
    if bot_id is not None and reply_from.get("id") == bot_id:
        return True
    if bot_user and (reply_from.get("username") or "").lower() == bot_user:
        return True

    # @mention in entities
    for ent in msg.get("entities") or []:
        if ent.get("type") not in {"mention", "text_mention"}:
            continue
        if ent.get("type") == "text_mention":
            user = ent.get("user") or {}
            if bot_id is not None and user.get("id") == bot_id:
                return True
            continue
        offset = int(ent.get("offset") or 0)
        length = int(ent.get("length") or 0)
        chunk = text[offset : offset + length].lstrip("@").lower()
        if bot_user and chunk == bot_user:
            return True

    # Fallback plain @username
    if bot_user and f"@{bot_user}" in text.lower():
        return True
    return False


def _strip_mention(text: str, bot_username: str) -> str:
    if not bot_username:
        return text
    return re.sub(rf"@{re.escape(bot_username)}", " ", text, flags=re.IGNORECASE).strip()


def _answer_for_command(cmd: str) -> str | None:
    account = _load_json(DEMO_ACCOUNT_PATH)
    readiness = _load_json(READINESS_PATH)

    if cmd in {"help", "start", "commands", "دستورات"}:
        return format_help()
    if cmd in {"status", "وضعیت", "demo", "دمو"}:
        return format_demo_daily_report(account=account, readiness=readiness)
    if cmd in {"rules", "rule", "javid", "قوانین"}:
        return format_rules_brief()
    if cmd in {"sfp", "اس‌اف‌پی"}:
        return format_sfp_briefing()
    if cmd in {"site", "web", "سایت", "گزارش"}:
        return format_site()
    if cmd in {"about", "project", "پروژه"}:
        return format_project_briefing(account=account, readiness=readiness)[0]
    return None


def _answer_free_text(question: str) -> str:
    """Answer domain questions: live status first, then knowledge retrieval."""
    q = normalize_question(question)
    account = _load_json(DEMO_ACCOUNT_PATH)
    readiness = _load_json(READINESS_PATH)

    # Live / dynamic topics stay on fresh JSON — not static KB copy
    if any(
        k in q
        for k in (
            "وضعیت",
            "status",
            "سرمایه",
            "سود",
            "زیان",
            "equity",
            "win rate",
            "winrate",
            "برد",
            "آمادگی الان",
            "phase2_ready",
        )
    ) or (
        any(k in q for k in ("دمو", "demo"))
        and any(k in q for k in ("وضعیت", "چطور", "چقدر", "گزارش", "حساب", "الان"))
    ):
        return format_demo_daily_report(account=account, readiness=readiness)

    if any(k in q for k in ("نزدک", "nasdaq", "nas100", "اس اند پی", "اس‌اند‌پی", "us500", "داوجونز", "us30", "شاخص")):
        try:
            from notify_telegram import _index_focus_block

            return _index_focus_block()
        except Exception as exc:  # noqa: BLE001
            return f"وضعیت شاخص‌ها الان خوانده نشد: {str(exc)[:120]}"

    if any(k in q for k in ("نوبیتکس", "nobitex", "قیمت نوبیتکس")):
        try:
            from nobitex_client import format_compare_lines

            return (
                "🏦  AJV  ·  قیمت نوبیتکس\n"
                "────────────────────\n"
                "\n"
                f"{format_compare_lines()}\n"
                "\n"
                "فقط خواندن قیمت است. سفارش واقعی خاموش است."
            )
        except Exception as exc:  # noqa: BLE001
            return f"قیمت نوبیتکس الان خوانده نشد: {str(exc)[:120]}"

    if any(
        k in q
        for k in (
            "پروژه چیه",
            "پروژه چیست",
            "درباره پروژه",
            "چی داریم",
            "چیکار کردین",
            "چیکار کردید",
            "معرفی پروژه",
            "about ajv",
        )
    ):
        return format_project_briefing(account=account, readiness=readiness)[0]

    # Prefer polished long briefs for these known topics
    if any(k in q for k in ("sfp", "اس اف پی", "اس‌اف‌پی", "swing failure", "شکست سوئینگ")):
        return format_sfp_briefing()
    if any(k in q for k in ("قوانین javid", "مسیر javid", "مسیر اصلی", "استراتژی اصلی")):
        return format_rules_brief()
    if any(k in q for k in ("سایت", "لینک سایت", "آدرس سایت", "گزارش زنده")):
        return format_site()
    if any(k in q for k in ("کمک", "راهنما", "دستورات", "چطور بپرسم", "help")):
        return format_help()

    kb = answer_from_kb(question)
    if kb:
        return kb
    return domain_fallback()


def process_updates(*, allowed_chat_id: str, bot: dict, timeout: int = 0) -> dict:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        return {"ok": False, "reason": "missing_token", "handled": 0}

    offset = _load_offset()
    params = {"timeout": str(int(timeout)), "limit": "50"}
    if offset > 0:
        params["offset"] = str(offset)

    payload = _api(token, "getUpdates", params)
    updates = payload.get("result") or []
    handled = 0
    ignored = 0
    free_text = 0
    max_update_id = offset - 1 if offset else 0

    for upd in updates:
        update_id = int(upd.get("update_id") or 0)
        max_update_id = max(max_update_id, update_id)
        msg = upd.get("message") or upd.get("edited_message") or {}
        chat = msg.get("chat") or {}
        chat_id = _clean_chat_id(str(chat.get("id") or ""))
        text = msg.get("text") or ""
        message_id = msg.get("message_id")
        from_user = msg.get("from") or {}

        if not chat_id or chat_id != allowed_chat_id:
            ignored += 1
            continue
        # Ignore the bot's own messages
        if bot.get("id") is not None and from_user.get("id") == bot.get("id"):
            ignored += 1
            continue
        if not text.strip():
            ignored += 1
            continue

        cmd = _parse_command(text)
        answer: str | None = None

        if cmd:
            answer = _answer_for_command(cmd)
            if answer is None:
                answer = (
                    "❓  دستور شناخته نشد.\n"
                    "\n"
                    "برای دیدن لیست دستورات:\n"
                    "/help"
                )
        elif _is_addressed_to_bot(msg, bot):
            cleaned = _strip_mention(text, bot.get("username") or "")
            if not cleaned.strip():
                answer = format_help()
            else:
                answer = _answer_free_text(cleaned)
                free_text += 1
        else:
            ignored += 1
            continue

        ok = send_telegram_message(
            answer or format_help(),
            chat_id=chat_id,
            reply_to_message_id=int(message_id) if message_id is not None else None,
        )
        if ok:
            handled += 1

    if updates:
        _save_offset(max_update_id + 1)

    return {
        "ok": True,
        "updates": len(updates),
        "handled": handled,
        "free_text": free_text,
        "ignored": ignored,
        "next_offset": _load_offset(),
        "at_utc": datetime.now(timezone.utc).isoformat(),
    }


def announce_commands(bot_username: str = "") -> bool:
    mention = f"@{bot_username}" if bot_username else "@بات"
    return send_telegram_message(
        "🤖  AJV  ·  بات پاسخ‌گو (حیطهٔ پروژه)\n"
        "────────────────────\n"
        "\n"
        "۱) دستورهای سریع:\n"
        "/help   /status   /demo   /rules   /sfp   /site\n"
        "\n"
        "۲) سؤال آزاد داخل حیطهٔ AJV:\n"
        f"بات را منشن کنید یا به پیامش ریپلای بزنید.\n"
        "\n"
        "موضوع‌ها مثلاً:\n"
        "Sweep / MSS · امتیاز ۲۴تایی · javid · SFP\n"
        "ریسک · No-Trade · Paper · Demo · فاز ۲ · صرافی\n"
        "\n"
        f"مثال:\n"
        f"{mention} امتیاز ۲۴تایی چیه؟\n"
        f"{mention} قانون طلایی ورود چیه؟\n"
        f"{mention} وضعیت دمو چطوره؟\n"
        "\n"
        "────────────────────\n"
        "ℹ️  جواب‌ها از روی اسناد و وضعیت همین پروژه است.\n"
        "🚫  سفارش واقعی ارسال نمی‌شود.\n"
        f"🔗  {SITE_URL}"
    )


def main() -> None:
    p = argparse.ArgumentParser(description="AJV Telegram group assistant")
    p.add_argument("--once", action="store_true", help="Poll getUpdates once and exit")
    p.add_argument("--loop", action="store_true", help="Long-poll forever (local use)")
    p.add_argument("--announce", action="store_true", help="Announce bot usage")
    p.add_argument("--timeout", type=int, default=0, help="getUpdates timeout seconds")
    args = p.parse_args()

    allowed = _clean_chat_id(os.environ.get("TELEGRAM_CHAT_ID", ""))
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token or not allowed:
        print("Need TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID")
        raise SystemExit(1)

    try:
        _api(token, "deleteWebhook", {"drop_pending_updates": "false"})
    except Exception as exc:  # noqa: BLE001
        print(f"webhook clear warning: {exc}")

    bot = get_bot_identity(token)
    print(f"bot=@{bot.get('username')} id={bot.get('id')}")

    if args.announce:
        ok = announce_commands(bot.get("username") or "")
        print("announce sent" if ok else "announce failed")
        if not args.once and not args.loop:
            raise SystemExit(0 if ok else 1)

    if args.loop:
        print(f"Listening on chat {allowed} …")
        while True:
            try:
                result = process_updates(
                    allowed_chat_id=allowed,
                    bot=bot,
                    timeout=max(args.timeout, 25),
                )
                print(result)
            except Exception as exc:  # noqa: BLE001
                print(f"poll error: {exc}")
                time.sleep(3)
        return

    result = process_updates(allowed_chat_id=allowed, bot=bot, timeout=args.timeout)
    print(result)
    raise SystemExit(0 if result.get("ok") else 1)


if __name__ == "__main__":
    main()
