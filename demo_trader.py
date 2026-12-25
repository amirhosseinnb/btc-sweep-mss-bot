"""
Virtual Demo account (Phase 1.5) — no exchange orders, no API keys.

Takes javid paper signals, sizes positions at 1% risk with fee/slippage like
the backtester, and tracks a virtual equity curve. Does NOT flip phase2_ready.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from backtester import _adverse_fill, _apply_fee, _position_size
from core_strategy import Side
from jalali import dual_date
from market_symbols import INDEX_SYMBOLS, is_crypto_symbol, is_index_symbol
from paper_journal import (
    SIGNALS_PATH,
    load_signal_log,
    resolve_signal_outcome,
    seed_historical_signals,
    update_signal_outcomes,
)
from paper_trader import fetch_closed_ohlcv
from run import load_ohlcv

DEMO_PRESET = "javid"
INITIAL_EQUITY = 10_000.0
RISK_PER_TRADE = 0.01
FEE_BPS = 4.0
SLIPPAGE_BPS = 2.0
SPREAD_BPS = 2.0

TRADES_PATH = Path("data/demo_trades.csv")
ACCOUNT_PATH = Path("data/demo_account.json")
EQUITY_PATH = Path("data/demo_equity.json")
INDEX_TRADES_PATH = Path("data/index_demo_trades.csv")
INDEX_ACCOUNT_PATH = Path("data/index_demo_account.json")
INDEX_EQUITY_PATH = Path("data/index_demo_equity.json")


def _side(side: str) -> Side:
    return Side.LONG if str(side).lower() == "long" else Side.SHORT


def _trade_key(symbol: str, signal_time: str) -> str:
    return f"{str(symbol).upper()}|{signal_time}"


def load_demo_trades(path: Path = TRADES_PATH) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path)


def _ohlcv_for(symbol: str, timeframe: str, days: int, cache: dict[str, pd.DataFrame]) -> pd.DataFrame:
    key = f"{symbol}_{timeframe}"
    if key in cache:
        return cache[key]
    local = Path("data") / f"{symbol.lower()}_{timeframe}.csv"
    if local.exists():
        cache[key] = load_ohlcv(local)
    else:
        cache[key] = fetch_closed_ohlcv(symbol, timeframe, days)
    return cache[key]


def ensure_index_paper_history(*, days: int = 700) -> int:
    """Seed historical javid index signals once so the index Demo has a ledger."""
    signals = load_signal_log(SIGNALS_PATH)
    has_index = False
    if not signals.empty and "symbol" in signals.columns:
        has_index = bool(signals["symbol"].astype(str).map(is_index_symbol).any())
    added = 0
    if not has_index:
        added = seed_historical_signals(
            symbols=INDEX_SYMBOLS,
            days=days,
            preset=DEMO_PRESET,
            max_per_symbol=40,
        )
    update_signal_outcomes(days=days)
    return added


def sync_index_demo_account(
    *,
    days: int = 700,
    resolve_paper: bool = True,
) -> dict:
    ensure_index_paper_history(days=days)
    return sync_demo_account(
        days=days,
        resolve_paper=resolve_paper,
        universe="index",
        trades_path=INDEX_TRADES_PATH,
        account_path=INDEX_ACCOUNT_PATH,
        equity_path=INDEX_EQUITY_PATH,
        public_name="index_demo_account.json",
    )


def sync_demo_account(
    *,
    signals_path: Path = SIGNALS_PATH,
    trades_path: Path = TRADES_PATH,
    days: int = 400,
    resolve_paper: bool = True,
    universe: str = "crypto",
    account_path: Path = ACCOUNT_PATH,
    equity_path: Path = EQUITY_PATH,
    public_name: str = "demo_account.json",
) -> dict:
    """
    Replay javid paper signals into a virtual demo ledger (chronological).

    Recomputes the full ledger from paper history each run so equity stays
    deterministic if signals/outcomes change.
    """
    if resolve_paper:
        update_signal_outcomes(signals_path=signals_path, days=days)

    signals = load_signal_log(signals_path)
    if signals.empty:
        account = _empty_account(universe=universe)
        return _write_outputs(
            account,
            trades=pd.DataFrame(),
            equity_points=[],
            account_path=account_path,
            equity_path=equity_path,
            trades_path=trades_path,
            public_name=public_name,
        )

    if "preset" in signals.columns:
        signals = signals[signals["preset"].astype(str).str.lower() == DEMO_PRESET].copy()
    if "symbol" in signals.columns:
        if universe == "index":
            signals = signals[signals["symbol"].map(lambda s: is_index_symbol(str(s)))].copy()
        else:
            signals = signals[signals["symbol"].map(lambda s: is_crypto_symbol(str(s)))].copy()
    signals = signals.sort_values("signal_time").reset_index(drop=True)

    cache: dict[str, pd.DataFrame] = {}
    equity = INITIAL_EQUITY
    peak = equity
    max_dd = 0.0
    rows: list[dict] = []
    equity_points: list[dict] = [
        {
            "time": datetime.now(timezone.utc).isoformat(),
            "equity": round(equity, 2),
            "event": "start",
        }
    ]
    # Prefer signal_time for curve start if available
    if not signals.empty:
        equity_points[0]["time"] = str(signals.iloc[0]["signal_time"])

    n_open = 0
    closed_pnls: list[float] = []
    wins = 0

    for _, sig in signals.iterrows():
        symbol = str(sig.get("symbol") or "BTCUSDT").upper()
        timeframe = str(sig.get("timeframe") or "4h")
        side_s = str(sig["side"])
        side = _side(side_s)
        entry_mid = float(sig["entry"])
        stop = float(sig["stop_loss"])
        tp = float(sig["take_profit"])
        signal_time = str(sig["signal_time"])

        fill_entry = _adverse_fill(
            side,
            entry_mid,
            is_entry=True,
            slippage_bps=SLIPPAGE_BPS,
            spread_bps=SPREAD_BPS,
        )
        size, risk_amount = _position_size(equity, RISK_PER_TRADE, fill_entry, stop)
        if size <= 0:
            continue
        entry_fee = _apply_fee(size * fill_entry, FEE_BPS)

        status = str(sig.get("outcome_status") or "pending")
        exit_reason = sig.get("exit_reason")
        exit_time = sig.get("exit_time")
        exit_mid = sig.get("exit_price")
        bars_held = sig.get("bars_held")

        # Re-resolve if paper still open/pending
        if status not in {"closed"}:
            ohlcv = _ohlcv_for(symbol, timeframe, days, cache)
            outcome = resolve_signal_outcome(
                side=side_s,
                entry=entry_mid,
                stop=stop,
                take_profit=tp,
                signal_time=pd.Timestamp(signal_time),
                ohlcv=ohlcv,
            )
            status = outcome["status"]
            exit_reason = outcome.get("exit_reason")
            exit_time = outcome.get("exit_time")
            exit_mid = outcome.get("exit_price")
            bars_held = outcome.get("bars_held")

        trade = {
            "trade_key": _trade_key(symbol, signal_time),
            "signal_time": signal_time,
            "symbol": symbol,
            "timeframe": timeframe,
            "preset": DEMO_PRESET,
            "side": side_s,
            "entry_mid": round(entry_mid, 6),
            "entry_fill": round(fill_entry, 6),
            "stop_loss": round(stop, 6),
            "take_profit": round(tp, 6),
            "size": round(size, 8),
            "risk_amount": round(risk_amount, 4),
            "entry_fee": round(entry_fee, 6),
            "score": sig.get("score"),
            "score_quality": sig.get("score_quality"),
            "source": sig.get("source"),
            "status": status,
            "exit_reason": exit_reason if pd.notna(exit_reason) else None,
            "exit_time": exit_time if pd.notna(exit_time) else None,
            "exit_mid": float(exit_mid) if exit_mid is not None and pd.notna(exit_mid) else None,
            "bars_held": int(bars_held) if bars_held is not None and pd.notna(bars_held) else None,
            "pnl_usdt": None,
            "pnl_r": None,
            "win": None,
            "equity_after": None,
        }

        if status == "closed" and (
            trade["exit_mid"] is not None or pd.notna(sig.get("pnl_r"))
        ):
            # Prefer paper pnl_r (includes BE/partial management) so Demo matches journal.
            if pd.notna(sig.get("pnl_r")):
                pnl_r_paper = float(sig["pnl_r"])
                exit_mid = (
                    float(trade["exit_mid"])
                    if trade["exit_mid"] is not None
                    else float(fill_entry)
                )
                fill_exit = _adverse_fill(
                    side,
                    exit_mid,
                    is_entry=False,
                    slippage_bps=SLIPPAGE_BPS,
                    spread_bps=SPREAD_BPS,
                )
                exit_fee = _apply_fee(size * fill_exit, FEE_BPS)
                pnl = risk_amount * pnl_r_paper - entry_fee - exit_fee
                pnl_r = (pnl / risk_amount) if risk_amount > 0 else 0.0
            else:
                fill_exit = _adverse_fill(
                    side,
                    float(trade["exit_mid"]),
                    is_entry=False,
                    slippage_bps=SLIPPAGE_BPS,
                    spread_bps=SPREAD_BPS,
                )
                exit_fee = _apply_fee(size * fill_exit, FEE_BPS)
                if side is Side.LONG:
                    gross = (fill_exit - fill_entry) * size
                else:
                    gross = (fill_entry - fill_exit) * size
                pnl = gross - entry_fee - exit_fee
                pnl_r = (pnl / risk_amount) if risk_amount > 0 else 0.0
            equity = equity + pnl
            peak = max(peak, equity)
            dd = (peak - equity) / peak if peak > 0 else 0.0
            max_dd = max(max_dd, dd)

            trade.update(
                {
                    "exit_fill": round(fill_exit, 6),
                    "exit_fee": round(exit_fee, 6),
                    "pnl_usdt": round(pnl, 4),
                    "pnl_r": round(pnl_r, 4),
                    "win": bool(pnl > 0),
                    "equity_after": round(equity, 2),
                    "status": "closed",
                }
            )
            closed_pnls.append(pnl)
            if pnl > 0:
                wins += 1
            equity_points.append(
                {
                    "time": str(trade["exit_time"] or signal_time),
                    "equity": round(equity, 2),
                    "event": "close",
                    "symbol": symbol,
                    "pnl": round(pnl, 2),
                }
            )
        elif status in {"open", "pending"}:
            n_open += 1
            trade["status"] = "open"
            trade["equity_after"] = round(equity, 2)
        else:
            # no_data etc. — skip booking
            continue

        rows.append(trade)

    trades_df = pd.DataFrame(rows)
    n_closed = len(closed_pnls)
    total_pnl = float(sum(closed_pnls)) if closed_pnls else 0.0
    win_rate = (wins / n_closed) if n_closed else 0.0
    gross_win = sum(x for x in closed_pnls if x > 0)
    gross_loss = abs(sum(x for x in closed_pnls if x < 0))
    profit_factor = (gross_win / gross_loss) if gross_loss > 0 else (float("inf") if gross_win > 0 else 0.0)

    now = dual_date(datetime.now(timezone.utc), with_time=True)
    account = {
        "mode": "virtual_demo",
        "orders_enabled": False,
        "exchange": None,
        "preset": DEMO_PRESET,
        "initial_equity": INITIAL_EQUITY,
        "equity": round(equity, 2),
        "total_pnl": round(total_pnl, 2),
        "max_drawdown": round(max_dd, 4),
        "n_trades": int(len(trades_df)),
        "n_closed": int(n_closed),
        "n_open": int(n_open),
        "n_wins": int(wins),
        "win_rate": round(win_rate, 4),
        "profit_factor": None if profit_factor == float("inf") else round(float(profit_factor), 4),
        "risk_per_trade": RISK_PER_TRADE,
        "fee_bps": FEE_BPS,
        "slippage_bps": SLIPPAGE_BPS,
        "spread_bps": SPREAD_BPS,
        "updated_at": now,
        "phase2_ready_note_fa": "این حساب Demo مجازی است و گیت آمادگی Testnet را دور نمی‌زند.",
        "warning_fa": "آمادگی فاز ۲ هنوز تأیید نشده — سفارش صرافی/Testnet خاموش است.",
        "universe": universe,
        "note_fa": (
            "حساب Demo مجازی شاخص‌ها روی NAS100 / US500 / US30 با کارمزد و اسلیپیج شبیه‌سازی‌شده؛ پول واقعی نیست."
            if universe == "index"
            else "حساب Demo مجازی روی سیگنال‌های javid با کارمزد و اسلیپیج شبیه‌سازی‌شده؛ پول واقعی نیست."
        ),
    }
    return _write_outputs(
        account,
        trades=trades_df,
        equity_points=equity_points,
        account_path=account_path,
        equity_path=equity_path,
        trades_path=trades_path,
        public_name=public_name,
    )


def _empty_account(*, universe: str = "crypto") -> dict:
    now = dual_date(datetime.now(timezone.utc), with_time=True)
    return {
        "mode": "virtual_demo",
        "orders_enabled": False,
        "exchange": None,
        "preset": DEMO_PRESET,
        "initial_equity": INITIAL_EQUITY,
        "equity": INITIAL_EQUITY,
        "total_pnl": 0.0,
        "max_drawdown": 0.0,
        "n_trades": 0,
        "n_closed": 0,
        "n_open": 0,
        "n_wins": 0,
        "win_rate": 0.0,
        "profit_factor": 0.0,
        "risk_per_trade": RISK_PER_TRADE,
        "fee_bps": FEE_BPS,
        "slippage_bps": SLIPPAGE_BPS,
        "spread_bps": SPREAD_BPS,
        "updated_at": now,
        "phase2_ready_note_fa": "این حساب Demo مجازی است و گیت آمادگی Testnet را دور نمی‌زند.",
        "warning_fa": "آمادگی فاز ۲ هنوز تأیید نشده — سفارش صرافی/Testnet خاموش است.",
        "universe": universe,
        "note_fa": (
            "هنوز سیگنال javid برای Demo مجازی شاخص‌ها نیست."
            if universe == "index"
            else "هنوز سیگنال javid برای Demo مجازی نیست."
        ),
    }


def _write_outputs(
    account: dict,
    *,
    trades: pd.DataFrame,
    equity_points: list[dict],
    account_path: Path = ACCOUNT_PATH,
    equity_path: Path = EQUITY_PATH,
    trades_path: Path = TRADES_PATH,
    public_name: str = "demo_account.json",
) -> dict:
    account_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(account, ensure_ascii=False, indent=2)
    account_path.write_text(text, encoding="utf-8")
    equity_path.write_text(
        json.dumps({"points": equity_points, "account": account}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if trades is not None and not trades.empty:
        trades.to_csv(trades_path, index=False)
    elif not trades_path.exists():
        pd.DataFrame().to_csv(trades_path, index=False)

    public = {
        **account,
        "recent_trades": _recent_trades(trades, limit=12),
        "equity_points": equity_points[-80:],
    }
    public_text = json.dumps(public, ensure_ascii=False, indent=2)
    for folder in (Path("docs"), Path("share")):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / public_name).write_text(public_text, encoding="utf-8")
    return public


def _recent_trades(trades: pd.DataFrame, limit: int = 12) -> list[dict]:
    if trades is None or trades.empty:
        return []
    df = trades.sort_values("signal_time", ascending=False).head(limit)
    out = []
    for _, r in df.iterrows():
        st = dual_date(r["signal_time"], with_time=True)
        out.append(
            {
                "symbol": r.get("symbol"),
                "side": r.get("side"),
                "status": r.get("status"),
                "entry_fill": r.get("entry_fill"),
                "exit_fill": r.get("exit_fill") if "exit_fill" in r and pd.notna(r.get("exit_fill")) else None,
                "pnl_usdt": r.get("pnl_usdt") if pd.notna(r.get("pnl_usdt")) else None,
                "pnl_r": r.get("pnl_r") if pd.notna(r.get("pnl_r")) else None,
                "win": bool(r["win"]) if pd.notna(r.get("win")) else None,
                "signal_time": st,
                "exit_reason": r.get("exit_reason") if pd.notna(r.get("exit_reason")) else None,
                "score": r.get("score") if pd.notna(r.get("score")) else None,
            }
        )
    return out


def load_demo_account() -> dict | None:
    if ACCOUNT_PATH.exists():
        return json.loads(ACCOUNT_PATH.read_text(encoding="utf-8"))
    public = Path("docs/demo_account.json")
    if public.exists():
        return json.loads(public.read_text(encoding="utf-8"))
    return None


def load_index_demo_account() -> dict | None:
    if INDEX_ACCOUNT_PATH.exists():
        return json.loads(INDEX_ACCOUNT_PATH.read_text(encoding="utf-8"))
    public = Path("docs/index_demo_account.json")
    if public.exists():
        return json.loads(public.read_text(encoding="utf-8"))
    return None


def main() -> None:
    p = argparse.ArgumentParser(description="Virtual Demo account sync (no exchange orders)")
    p.add_argument("--days", type=int, default=400)
    p.add_argument("--no-resolve", action="store_true", help="Skip paper outcome refresh")
    args = p.parse_args()
    account = sync_demo_account(days=args.days, resolve_paper=not args.no_resolve)
    index_account = sync_index_demo_account(days=max(args.days, 700), resolve_paper=False)
    pf = account.get("profit_factor")
    ipf = index_account.get("profit_factor")
    print(
        f"Demo virtual | equity={account['equity']} pnl={account['total_pnl']} "
        f"closed={account['n_closed']} open={account['n_open']} "
        f"WR={account['win_rate']:.1%} PF={pf if pf is not None else 'inf'} "
        f"| orders_enabled=False"
    )
    print(
        f"Index Demo virtual | equity={index_account['equity']} pnl={index_account['total_pnl']} "
        f"closed={index_account['n_closed']} open={index_account['n_open']} "
        f"WR={index_account['win_rate']:.1%} PF={ipf if ipf is not None else 'inf'} "
        f"| orders_enabled=False"
    )


if __name__ == "__main__":
    main()
