"""
Read-only Nobitex client (API Key / Ed25519).

Does not place orders. Private key never leaves the local machine.
Public market prices need no key. Signed calls are local-only.
"""

from __future__ import annotations

import argparse
import base64
import os
import time
from pathlib import Path

import requests
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

BASE_URL = "https://apiv2.nobitex.ir"
USER_AGENT = "AJV/NobitexReadOnly-1.0"
PUBLIC_SYMBOLS: tuple[str, ...] = (
    "BTCUSDT",
    "ETHUSDT",
    "SOLUSDT",
    "BNBUSDT",
    "LINKUSDT",
)


def _load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw or raw.startswith("#") or "=" not in raw:
            continue
        key, value = raw.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _keys() -> tuple[str, str]:
    _load_dotenv()
    public = (os.environ.get("NOBITEX_PUBLIC_KEY") or "").strip()
    private = (os.environ.get("NOBITEX_PRIVATE_KEY") or "").strip()
    if not public or not private:
        raise RuntimeError("Set NOBITEX_PUBLIC_KEY and NOBITEX_PRIVATE_KEY in .env")
    return public, private


def keys_configured() -> bool:
    try:
        _keys()
        return True
    except RuntimeError:
        return False


def _sign(private_key_b64: str, timestamp: str, method: str, full_path: str, body: bytes) -> str:
    padded = private_key_b64 + ("=" * ((4 - len(private_key_b64) % 4) % 4))
    key = Ed25519PrivateKey.from_private_bytes(base64.urlsafe_b64decode(padded))
    payload = timestamp.encode("utf-8") + method.encode("ascii") + full_path.encode("utf-8") + body
    return base64.urlsafe_b64encode(key.sign(payload)).decode("ascii")


def signed_request(method: str, path: str, body: bytes = b"") -> dict:
    public, private = _keys()
    timestamp = str(int(time.time()))
    signature = _sign(private, timestamp, method.upper(), path, body)
    headers = {
        "User-Agent": USER_AGENT,
        "Nobitex-Key": public,
        "Nobitex-Signature": signature,
        "Nobitex-Timestamp": timestamp,
    }
    if body:
        headers["Content-Type"] = "application/json"
    resp = requests.request(
        method.upper(),
        f"{BASE_URL}{path}",
        headers=headers,
        data=body or None,
        timeout=20,
    )
    if resp.status_code >= 400:
        detail = ""
        try:
            payload = resp.json()
            if isinstance(payload, dict):
                detail = str(payload.get("detail") or payload.get("message") or "")
        except ValueError:
            detail = ""
        extra = f" | {detail}" if detail else ""
        raise RuntimeError(f"Nobitex HTTP {resp.status_code}{extra}")
    data = resp.json()
    if not isinstance(data, dict):
        raise RuntimeError(f"Unexpected Nobitex payload: {data}")
    return data


def signed_get(path: str) -> dict:
    return signed_request("GET", path)


def get_profile() -> dict:
    return signed_get("/users/profile")


def get_wallets() -> dict:
    """Read wallet list without deposit addresses."""
    try:
        return signed_get("/users/wallets/list?includeDepositAddresses=false")
    except Exception:
        body = b'{"includeDepositAddresses":false}'
        return signed_request("POST", "/users/wallets/list", body)


def public_orderbook(symbol: str = "BTCUSDT") -> dict:
    resp = requests.get(
        f"{BASE_URL}/v3/orderbook/{symbol}",
        headers={"User-Agent": USER_AGENT},
        timeout=20,
    )
    resp.raise_for_status()
    return resp.json()


def public_last_price(symbol: str = "BTCUSDT") -> float:
    book = public_orderbook(symbol)
    price = float(book.get("lastTradePrice"))
    if price <= 0:
        raise RuntimeError(f"Nobitex lastTradePrice invalid for {symbol}: {book.get('lastTradePrice')}")
    return price


def public_last_prices(symbols: tuple[str, ...] = PUBLIC_SYMBOLS) -> dict[str, float]:
    out: dict[str, float] = {}
    for symbol in symbols:
        out[symbol] = public_last_price(symbol)
    return out


def compare_public_prices(
    symbols: tuple[str, ...] = PUBLIC_SYMBOLS,
    engine_prices: dict[str, float] | None = None,
) -> list[dict]:
    """Compare Nobitex public last trade vs engine/Binance marks. No API key."""
    from download_data import fetch_ticker_price

    rows: list[dict] = []
    for symbol in symbols:
        row: dict = {"symbol": symbol, "ok": False}
        try:
            nobitex = public_last_price(symbol)
            engine = None
            if engine_prices and symbol in engine_prices:
                engine = float(engine_prices[symbol])
            else:
                engine = float(fetch_ticker_price(symbol))
            diff = nobitex - engine
            pct = (diff / engine * 100.0) if engine else None
            row.update(
                {
                    "ok": True,
                    "nobitex": round(nobitex, 6 if nobitex < 100 else 2),
                    "engine": round(engine, 6 if engine < 100 else 2),
                    "diff": round(diff, 6 if abs(diff) < 100 else 2),
                    "diff_pct": None if pct is None else round(pct, 4),
                }
            )
        except Exception as exc:  # noqa: BLE001
            row["error"] = str(exc)[:180]
        rows.append(row)
    return rows


def format_compare_lines(rows: list[dict] | None = None) -> str:
    rows = rows if rows is not None else compare_public_prices()
    lines: list[str] = []
    for row in rows:
        symbol = row.get("symbol") or "—"
        if not row.get("ok"):
            lines.append(f"{symbol}: نوبیتکس الان خوانده نشد")
            continue
        nobitex = float(row["nobitex"])
        engine = float(row["engine"])
        diff = float(row["diff"])
        pct = row.get("diff_pct")
        pct_s = "—" if pct is None else f"{float(pct):+.3f}%"
        digits = 2 if max(nobitex, engine) >= 100 else 4
        lines.append(
            f"{symbol}: نوبیتکس {nobitex:,.{digits}f}  |  موتور {engine:,.{digits}f}  |  "
            f"اختلاف {diff:+,.{digits}f} ({pct_s})"
        )
    return "\n".join(lines) if lines else "نوبیتکس: داده‌ای نیست"


def local_wallet_summary() -> dict:
    """Local-only nonzero wallet summary. Do not publish balances."""
    payload = get_wallets()
    wallets = payload.get("wallets") or []
    nonzero = []
    for item in wallets:
        if not isinstance(item, dict):
            continue
        try:
            active = float(item.get("activeBalance") or item.get("balance") or 0)
        except (TypeError, ValueError):
            active = 0.0
        if abs(active) <= 0:
            continue
        currency = str(item.get("currency") or "").upper()
        nonzero.append({"currency": currency, "active": active})
    return {
        "ok": payload.get("status") == "ok",
        "wallet_count": len(wallets),
        "nonzero_count": len(nonzero),
        "nonzero": nonzero,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Nobitex read-only checks")
    parser.add_argument("--wallets", action="store_true", help="Local wallet summary; do not publish")
    parser.add_argument("--compare", action="store_true", help="Compare public Nobitex vs engine prices")
    args = parser.parse_args()

    if args.compare or not args.wallets:
        book = public_orderbook("BTCUSDT")
        print(f"public BTCUSDT last={book.get('lastTradePrice')} status={book.get('status')}")
        print(format_compare_lines())

    if args.wallets or not args.compare:
        profile = get_profile()
        print(f"profile ok | status={profile.get('status')}")
        if args.wallets:
            summary = local_wallet_summary()
            print(
                f"wallets ok | total={summary['wallet_count']} | "
                f"nonzero={summary['nonzero_count']}"
            )
            for row in summary["nonzero"]:
                print(f"  {row['currency']}: {row['active']}")


if __name__ == "__main__":
    main()
