"""
Execute javid paper signals on Binance Futures *Testnet* only.

Safety:
  - Hard-locked testnet client
  - Requires BINANCE_TESTNET_API_KEY / SECRET + ENABLE_TESTNET_ORDERS=1
  - Default CLI is dry-run
  - One symbol position at a time, leverage 1x, risk 1%
  - Never touches mainnet
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from binance_testnet import (
    BinanceFuturesTestnet,
    TestnetCredentials,
    public_status,
    testnet_orders_enabled,
)
from jalali import dual_date
from paper_journal import SIGNALS_PATH, load_signal_log

LOG_PATH = Path("data/testnet_orders.csv")
STATE_PATH = Path("data/testnet_state.json")
STATUS_PATH = Path("data/testnet_status.json")
PRESET = "javid"
DEFAULT_SYMBOL = "BTCUSDT"
RISK_PCT = 0.01
LEVERAGE = 1


def _load_log(path: Path = LOG_PATH) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path)


def _append_log(row: dict, path: Path = LOG_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame([row])
    if path.exists():
        frame.to_csv(path, mode="a", header=False, index=False)
    else:
        frame.to_csv(path, index=False)


def _already_sent(signal_time: str, symbol: str, path: Path = LOG_PATH) -> bool:
    df = _load_log(path)
    if df.empty:
        return False
    mask = (df["signal_time"].astype(str) == str(signal_time)) & (
        df["symbol"].astype(str).str.upper() == symbol.upper()
    )
    if "status" in df.columns:
        mask = mask & ~df["status"].astype(str).isin(["dry_run_skip", "error"])
    return bool(mask.any())


def _side_to_binance(side: str) -> tuple[str, str]:
    """Return (entry_side, exit_side)."""
    if str(side).lower() == "long":
        return "BUY", "SELL"
    return "SELL", "BUY"


def write_status(extra: dict | None = None) -> dict:
    payload = public_status()
    payload["updated_at"] = dual_date(datetime.now(timezone.utc), with_time=True)
    payload["preset"] = PRESET
    payload["risk_per_trade"] = RISK_PCT
    payload["leverage"] = LEVERAGE
    if extra:
        payload.update(extra)
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATUS_PATH.write_text(text, encoding="utf-8")
    for folder in (Path("docs"), Path("share")):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "testnet_status.json").write_text(text, encoding="utf-8")
    return payload


def candidate_signals(
    *,
    symbol: str = DEFAULT_SYMBOL,
    signals_path: Path = SIGNALS_PATH,
    limit: int = 5,
) -> pd.DataFrame:
    df = load_signal_log(signals_path)
    if df.empty:
        return df
    if "preset" in df.columns:
        df = df[df["preset"].astype(str).str.lower() == PRESET]
    df = df[df["symbol"].astype(str).str.upper() == symbol.upper()]
    # Prefer newest live paper signals; fall back to any javid row.
    if "source" in df.columns and (df["source"] == "live_paper").any():
        live = df[df["source"] == "live_paper"]
        if not live.empty:
            df = live
    df = df.sort_values("signal_time", ascending=False)
    return df.head(limit).reset_index(drop=True)


def execute_signal(
    *,
    client: BinanceFuturesTestnet,
    row: pd.Series,
    dry_run: bool,
) -> dict:
    symbol = str(row.get("symbol") or DEFAULT_SYMBOL).upper()
    side = str(row["side"])
    entry = float(row["entry"])
    stop = float(row["stop_loss"])
    tp = float(row["take_profit"])
    signal_time = str(row["signal_time"])
    entry_side, exit_side = _side_to_binance(side)

    result = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "signal_time": signal_time,
        "symbol": symbol,
        "side": side,
        "entry": entry,
        "stop_loss": stop,
        "take_profit": tp,
        "dry_run": dry_run,
        "network": "binance_futures_testnet",
        "preset": PRESET,
    }

    if _already_sent(signal_time, symbol):
        result["status"] = "already_sent"
        return result

    pos = client.position_risk(symbol)
    amt = float(pos.get("positionAmt") or 0)
    if abs(amt) > 0:
        result["status"] = "skipped_open_position"
        result["position_amt"] = amt
        return result

    equity = client.balance_usdt()
    qty = client.qty_for_risk(
        symbol=symbol,
        entry=entry,
        stop=stop,
        equity=equity,
        risk_pct=RISK_PCT,
    )
    result["equity_usdt"] = round(equity, 2)
    result["quantity"] = qty
    if qty <= 0:
        result["status"] = "qty_too_small"
        return result

    if dry_run or not testnet_orders_enabled():
        result["status"] = "dry_run"
        result["note_fa"] = "Dry-run — سفارشی ارسال نشد"
        _append_log({**result, "status": "dry_run_skip"})
        return result

    client.set_leverage(symbol, LEVERAGE)
    cid = f"ajv_{int(datetime.now(timezone.utc).timestamp())}"
    entry_order = client.place_market(
        symbol=symbol,
        side=entry_side,
        quantity=qty,
        client_order_id=f"{cid}_e",
    )
    sl_order = client.place_stop_market(
        symbol=symbol,
        side=exit_side,
        stop_price=stop,
        quantity=qty,
        client_order_id=f"{cid}_sl",
    )
    tp_order = client.place_take_profit_market(
        symbol=symbol,
        side=exit_side,
        stop_price=tp,
        quantity=qty,
        client_order_id=f"{cid}_tp",
    )
    result.update(
        {
            "status": "submitted",
            "entry_order_id": entry_order.get("orderId"),
            "sl_order_id": sl_order.get("orderId"),
            "tp_order_id": tp_order.get("orderId"),
            "entry_order": json.dumps(entry_order, ensure_ascii=False)[:500],
        }
    )
    _append_log(result)
    STATE_PATH.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return result


def run_once(
    *,
    symbol: str = DEFAULT_SYMBOL,
    dry_run: bool = True,
    live: bool = False,
) -> dict:
    status = write_status({"symbol": symbol, "mode": "dry_run" if dry_run and not live else "armed"})
    creds = TestnetCredentials.from_env()
    if not creds:
        status["last_action"] = "missing_credentials"
        write_status(status)
        return status

    # live=True means attempt real testnet orders (still requires ENABLE_TESTNET_ORDERS)
    effective_dry = dry_run or not live
    client = BinanceFuturesTestnet(creds)
    client.ping()
    bal = client.balance_usdt()
    status["usdt_balance"] = round(bal, 2)
    status["reachable"] = True

    cands = candidate_signals(symbol=symbol, limit=3)
    if cands.empty:
        status["last_action"] = "no_candidate_signal"
        write_status(status)
        return status

    # Newest first — try until one submits or all skipped
    actions = []
    for _, row in cands.iterrows():
        try:
            actions.append(execute_signal(client=client, row=row, dry_run=effective_dry))
        except Exception as exc:  # noqa: BLE001
            err = {
                "status": "error",
                "signal_time": str(row.get("signal_time")),
                "symbol": symbol,
                "error": str(exc)[:300],
                "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            }
            _append_log(err)
            actions.append(err)
        if actions[-1].get("status") in {"submitted", "dry_run"}:
            break

    status["last_action"] = actions[-1] if actions else None
    status["orders_enabled"] = (not effective_dry) and testnet_orders_enabled()
    write_status(status)
    return status


def main() -> None:
    p = argparse.ArgumentParser(description="Binance Futures Testnet executor (javid)")
    p.add_argument("--symbol", default=DEFAULT_SYMBOL)
    p.add_argument(
        "--live",
        action="store_true",
        help="Send real testnet orders (needs ENABLE_TESTNET_ORDERS=1)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Force dry-run even if live flag set",
    )
    p.add_argument("--status", action="store_true", help="Only refresh status JSON")
    args = p.parse_args()

    if args.status:
        st = write_status({"symbol": args.symbol})
        print(json.dumps(st, ensure_ascii=False, indent=2))
        return

    dry = (not args.live) or args.dry_run
    st = run_once(symbol=args.symbol, dry_run=dry, live=args.live and not args.dry_run)
    action = st.get("last_action")
    print(
        f"Testnet | reachable={st.get('reachable')} bal={st.get('usdt_balance')} "
        f"| orders_enabled={st.get('orders_enabled')} | action={action}"
    )


if __name__ == "__main__":
    main()
