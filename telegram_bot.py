"""
AJV Telegram command bot (group Q&A phase 1).

Listens with getUpdates polling and answers fixed commands:
  /help /status /demo /rules /sfp /site

Requires:
  TELEGRAM_BOT_TOKEN
  TELEGRAM_CHAT_ID   (only this chat is answered)

Designed for short CI/local polls — not a forever process unless --loop.
"""

from __future__ import annotations

import argparse
import json
import os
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
    format_rules_brief,
    format_sfp_briefing,
    format_site,
    send_telegram_message,
)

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


def _parse_command(text: str) -> str | None:
    raw = (text or "").strip()
    if not raw.startswith("/"):
        return None
    first = raw.split()[0]
    # /status@MyBot -> status
    cmd = first[1:].split("@", 1)[0].lower().strip()
    return cmd or None


def _answer_for_command(cmd: str) -> str | None:
    account = _load_json(DEMO_ACCOUNT_PATH)
    readiness = _load_json(READINESS_PATH)

    if cmd in {"help", "start", "commands", "دستورات"}:
        return format_help()
    if cmd in {"status", "وضعیت"}:
        # Compact status = demo daily report
        return format_demo_daily_report(account=account, readiness=readiness)
    if cmd in {"demo", "دمو"}:
        return format_demo_daily_report(account=account, readiness=readiness)
    if cmd in {"rules", "rule", "javid", "قوانین"}:
        return format_rules_brief()
    if cmd in {"sfp", "اس‌اف‌پی"}:
        return format_sfp_briefing()
    if cmd in {"site", "web", "سایت", "گزارش"}:
        return format_site()
    return None


def process_updates(*, allowed_chat_id: str, timeout: int = 0) -> dict:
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
    max_update_id = offset - 1 if offset else 0

    for upd in updates:
        update_id = int(upd.get("update_id") or 0)
        max_update_id = max(max_update_id, update_id)
        msg = upd.get("message") or upd.get("edited_message") or {}
        chat = msg.get("chat") or {}
        chat_id = _clean_chat_id(str(chat.get("id") or ""))
        text = msg.get("text") or ""
        message_id = msg.get("message_id")

        if not chat_id or chat_id != allowed_chat_id:
            ignored += 1
            continue

        cmd = _parse_command(text)
        if not cmd:
            ignored += 1
            continue

        answer = _answer_for_command(cmd)
        if answer is None:
            answer = (
                "❓  دستور شناخته نشد.\n"
                "\n"
                "برای دیدن لیست دستورات بفرستید:\n"
                "/help"
            )

        ok = send_telegram_message(
            answer,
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
        "ignored": ignored,
        "next_offset": _load_offset(),
        "at_utc": datetime.now(timezone.utc).isoformat(),
    }


def announce_commands() -> bool:
    return send_telegram_message(
        "🤖  AJV  ·  بات پاسخ‌گو فعال شد\n"
        "────────────────────\n"
        "\n"
        "از این به بعد در همین گروه می‌توانید بپرسید:\n"
        "\n"
        "/help     راهنما\n"
        "/status   وضعیت Demo و آمادگی\n"
        "/demo     گزارش حساب مجازی\n"
        "/rules    قوانین javid\n"
        "/sfp      استراتژی پژوهشی SFP\n"
        "/site     لینک سایت\n"
        "\n"
        "────────────────────\n"
        "ℹ️  فعلاً فقط دستورهای ثابت پشتیبانی می‌شوند.\n"
        f"🔗  {SITE_URL}"
    )


def main() -> None:
    p = argparse.ArgumentParser(description="AJV Telegram command bot")
    p.add_argument("--once", action="store_true", help="Poll getUpdates once and exit")
    p.add_argument("--loop", action="store_true", help="Long-poll forever (local use)")
    p.add_argument("--announce", action="store_true", help="Announce available commands")
    p.add_argument("--timeout", type=int, default=0, help="getUpdates timeout seconds")
    args = p.parse_args()

    allowed = _clean_chat_id(os.environ.get("TELEGRAM_CHAT_ID", ""))
    if not os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() or not allowed:
        print("Need TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID")
        raise SystemExit(1)

    # Clear webhook so getUpdates works.
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    try:
        _api(token, "deleteWebhook", {"drop_pending_updates": "false"})
    except Exception as exc:  # noqa: BLE001
        print(f"webhook clear warning: {exc}")

    if args.announce:
        ok = announce_commands()
        print("announce sent" if ok else "announce failed")
        if not args.once and not args.loop:
            raise SystemExit(0 if ok else 1)

    if args.loop:
        print(f"Listening on chat {allowed} …")
        while True:
            try:
                result = process_updates(allowed_chat_id=allowed, timeout=max(args.timeout, 25))
                print(result)
            except Exception as exc:  # noqa: BLE001
                print(f"poll error: {exc}")
                time.sleep(3)
        return

    # Default / --once
    result = process_updates(allowed_chat_id=allowed, timeout=args.timeout)
    print(result)
    raise SystemExit(0 if result.get("ok") else 1)


if __name__ == "__main__":
    main()
