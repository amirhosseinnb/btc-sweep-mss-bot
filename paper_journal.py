"""
Paper journal: append-only checks, resolve SL/TP outcomes, readiness gates.

No live orders. Used by CI + local paper runs to accumulate out-of-sample evidence
before Phase-2 Demo/Testnet.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import pandas as pd

from core_strategy import Side, generate_signals
from download_data import TIMEFRAME_MS
from jalali import dual_date
from market_symbols import PAPER_SYMBOLS, is_crypto_symbol
from paper_trader import (
    already_logged,
    append_signal_log,
    fetch_closed_ohlcv,
    signal_to_row,
    strategy_for_preset,
)

DEFAULT_SYMBOLS = PAPER_SYMBOLS
CHECKS_PATH = Path("data/paper_checks.csv")
SIGNALS_PATH = Path("data/paper_signals.csv")
OUTCOMES_PATH = Path("data/paper_outcomes.json")
READINESS_PATH = Path("data/paper_readiness.json")

# Forward-test gates before Phase-2 (Demo). Progress is tracked even when not met.
READINESS_GATES = {
    "min_closed_paper_trades": 30,
    "min_paper_win_rate": 0.55,
    "min_btc_javid_profit_factor": 1.5,
    "min_wf_javid_positive_ratio": 0.50,
}


def append_check_log(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame([row])
    if path.exists():
        frame.to_csv(path, mode="a", header=False, index=False)
    else:
        frame.to_csv(path, index=False)


def _side_from_row(side: str) -> Side:
    return Side.LONG if str(side).lower() == "long" else Side.SHORT


def resolve_signal_outcome(
    *,
    side: str,
    entry: float,
    stop: float,
    take_profit: float,
    signal_time: pd.Timestamp,
    ohlcv: pd.DataFrame,
    use_trade_manage: bool = True,
) -> dict:
    """
    Walk bars after signal; conservative: SL before TP if both touch.

    When use_trade_manage=True (default), applies the same javid-style
    breakeven + partial TP used in backtests so Paper/Demo match strategy reality.
    """
    from trade_management import TradeManageConfig, initial_state, manage_open_trade

    if ohlcv.empty:
        return {"status": "no_data", "exit_reason": None, "bars_held": 0}

    idx = ohlcv.index
    # Align timezone
    target = pd.Timestamp(signal_time)
    if target.tzinfo is None:
        target = target.tz_localize(idx.tz)
    else:
        target = target.tz_convert(idx.tz)

    after = ohlcv[idx > target]
    if after.empty:
        return {"status": "open", "exit_reason": None, "bars_held": 0}

    side_e = _side_from_row(side)
    risk = abs(entry - stop)
    if risk <= 0:
        return {"status": "no_data", "exit_reason": None, "bars_held": 0}

    manage_cfg = TradeManageConfig(enable=True) if use_trade_manage else TradeManageConfig(enable=False)
    # Unit size=1 so pnl maps directly to price*size; convert to R at the end.
    state = initial_state(side_e, entry, stop, size=1.0) if manage_cfg.enable else None
    current_stop = float(stop)
    realized = 0.0  # price PnL on closed size
    notes: list[str] = []

    for i, (ts, row) in enumerate(after.iterrows(), start=1):
        high = float(row["high"])
        low = float(row["low"])

        hit_sl = low <= current_stop if side_e is Side.LONG else high >= current_stop
        hit_tp = high >= take_profit if side_e is Side.LONG else low <= take_profit
        if hit_sl and hit_tp:
            exit_px, reason = current_stop, "stop_loss"
        elif hit_sl:
            exit_px, reason = current_stop, "stop_loss"
        elif hit_tp:
            exit_px, reason = take_profit, "take_profit"
        else:
            exit_px, reason = None, None

        if exit_px is not None:
            rem = state.remaining_size if state is not None else 1.0
            if side_e is Side.LONG:
                realized += (exit_px - entry) * rem
            else:
                realized += (entry - exit_px) * rem
            if state is not None:
                state.remaining_size = 0.0
            pnl_r = float(realized / risk)
            if notes:
                reason = f"{reason}|{','.join(dict.fromkeys(notes))}"
            return {
                "status": "closed",
                "exit_reason": reason,
                "exit_time": ts.isoformat(),
                "exit_price": float(exit_px),
                "bars_held": i,
                "pnl_r": pnl_r,
                "win": bool(pnl_r > 0),
            }

        if state is not None and manage_cfg.enable:
            action = manage_open_trade(
                side=side_e,
                entry=entry,
                stop_loss=current_stop,
                take_profit=take_profit,
                bar_high=high,
                bar_low=low,
                state=state,
                config=manage_cfg,
            )
            if action.new_stop is not None:
                current_stop = float(action.new_stop)
            if action.partial_price is not None and action.partial_size is not None:
                if side_e is Side.LONG:
                    realized += (action.partial_price - entry) * action.partial_size
                else:
                    realized += (entry - action.partial_price) * action.partial_size
            if action.notes:
                notes.extend(action.notes)

    return {"status": "open", "exit_reason": None, "bars_held": int(len(after))}


def load_signal_log(path: Path = SIGNALS_PATH) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path)
    if df.empty:
        return df
    if "outcome_status" not in df.columns:
        df["outcome_status"] = "pending"
    return df


def update_signal_outcomes(
    *,
    signals_path: Path = SIGNALS_PATH,
    ohlcv_cache: Optional[dict[str, pd.DataFrame]] = None,
    days: int = 400,
    force: bool = False,
) -> dict:
    """Resolve pending paper signals against closed candles; rewrite CSV with outcomes."""
    from run import load_ohlcv

    df = load_signal_log(signals_path)
    if force and not df.empty:
        df["outcome_status"] = "pending"
    if df.empty:
        summary = {
            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            "n_signals": 0,
            "n_closed": 0,
            "n_open": 0,
            "n_wins": 0,
            "win_rate": 0.0,
            "avg_pnl_r": 0.0,
        }
        OUTCOMES_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUTCOMES_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        return summary

    cache = dict(ohlcv_cache or {})
    closed_pnls: list[float] = []
    n_open = 0

    for i, row in df.iterrows():
        status = str(row.get("outcome_status") or "pending")
        if status == "closed":
            if pd.notna(row.get("pnl_r")):
                closed_pnls.append(float(row["pnl_r"]))
            continue

        symbol = str(row.get("symbol") or "BTCUSDT").upper()
        timeframe = str(row.get("timeframe") or "4h")
        key = f"{symbol}_{timeframe}"
        if key not in cache:
            local = Path("data") / f"{symbol.lower()}_{timeframe}.csv"
            if local.exists():
                cache[key] = load_ohlcv(local)
            else:
                cache[key] = fetch_closed_ohlcv(symbol, timeframe, days)

        outcome = resolve_signal_outcome(
            side=str(row["side"]),
            entry=float(row["entry"]),
            stop=float(row["stop_loss"]),
            take_profit=float(row["take_profit"]),
            signal_time=pd.Timestamp(row["signal_time"]),
            ohlcv=cache[key],
        )
        df.at[i, "outcome_status"] = outcome["status"]
        df.at[i, "exit_reason"] = outcome.get("exit_reason")
        df.at[i, "exit_time"] = outcome.get("exit_time")
        df.at[i, "exit_price"] = outcome.get("exit_price")
        df.at[i, "bars_held"] = outcome.get("bars_held")
        df.at[i, "pnl_r"] = outcome.get("pnl_r")
        df.at[i, "win"] = outcome.get("win")
        if outcome["status"] == "closed":
            closed_pnls.append(float(outcome["pnl_r"]))
        elif outcome["status"] == "open":
            n_open += 1

    signals_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(signals_path, index=False)

    wins = sum(1 for x in closed_pnls if x > 0)
    summary = {
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "n_signals": int(len(df)),
        "n_closed": int(len(closed_pnls)),
        "n_open": int(n_open),
        "n_wins": int(wins),
        "win_rate": (wins / len(closed_pnls)) if closed_pnls else 0.0,
        "avg_pnl_r": float(sum(closed_pnls) / len(closed_pnls)) if closed_pnls else 0.0,
    }
    OUTCOMES_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def summarize_core_paper_outcomes(signals_path: Path = SIGNALS_PATH) -> dict:
    """Paper stats for Phase-2 gates: crypto universe only (indices are research)."""
    df = load_signal_log(signals_path)
    if df.empty:
        return {
            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            "n_signals": 0,
            "n_closed": 0,
            "n_open": 0,
            "n_wins": 0,
            "win_rate": 0.0,
            "avg_pnl_r": 0.0,
            "universe": "crypto",
        }
    if "symbol" in df.columns:
        df = df[df["symbol"].map(lambda s: is_crypto_symbol(str(s)))].copy()
    closed = df[df.get("outcome_status", pd.Series(dtype=str)).astype(str) == "closed"] if "outcome_status" in df.columns else df.iloc[0:0]
    pnls = []
    if "pnl_r" in closed.columns:
        pnls = [float(x) for x in closed["pnl_r"].tolist() if pd.notna(x)]
    n_open = int((df["outcome_status"].astype(str) == "open").sum()) if "outcome_status" in df.columns else 0
    wins = sum(1 for x in pnls if x > 0)
    return {
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "n_signals": int(len(df)),
        "n_closed": int(len(pnls)),
        "n_open": n_open,
        "n_wins": int(wins),
        "win_rate": (wins / len(pnls)) if pnls else 0.0,
        "avg_pnl_r": float(sum(pnls) / len(pnls)) if pnls else 0.0,
        "universe": "crypto",
    }


def seed_historical_signals(
    *,
    symbols: tuple[str, ...] = DEFAULT_SYMBOLS,
    timeframe: str = "4h",
    days: int = 400,
    preset: str = "javid",
    log_path: Path = SIGNALS_PATH,
    max_per_symbol: int = 40,
) -> int:
    """Backfill closed-bar historical signals into the paper log (source=historical)."""
    from run import load_ohlcv

    added = 0
    checked_at = datetime.now(timezone.utc).isoformat()
    for symbol in symbols:
        local = Path("data") / f"{symbol.lower()}_{timeframe}.csv"
        if local.exists():
            ohlcv = load_ohlcv(local)
            if days > 0 and len(ohlcv) > 0:
                cutoff = ohlcv.index.max() - pd.Timedelta(days=days)
                ohlcv = ohlcv[ohlcv.index >= cutoff]
        else:
            ohlcv = fetch_closed_ohlcv(symbol, timeframe, days)
        cfg = strategy_for_preset(preset)
        _, signals = generate_signals(ohlcv, cfg)
        # Skip the newest bar (still "live"); seed older closed setups.
        for sig in signals[-max_per_symbol:]:
            if sig.index >= len(ohlcv) - 1:
                continue
            bar_time = ohlcv.index[sig.index]
            if already_logged(log_path, bar_time, symbol=symbol):
                continue
            row = signal_to_row(
                sig=sig,
                last_bar_time=bar_time,
                checked_at=checked_at,
                symbol=symbol,
                timeframe=timeframe,
                mark=float(ohlcv["close"].iloc[sig.index]),
                preset=preset,
            )
            row["source"] = "historical_seed"
            row["status"] = "paper_signal_only"
            append_signal_log(log_path, row)
            added += 1
    return added


def build_readiness(
    *,
    paper_outcomes: dict,
    markets_javid: list[dict],
    wf_javid: dict,
) -> dict:
    gates = READINESS_GATES
    btc = next((m for m in markets_javid if m.get("name") == "BTC"), None)
    btc_pf = float(btc["profit_factor"]) if btc and btc.get("profit_factor") is not None else 0.0
    # Empty OOS folds (0 trades) are not failures — exclude from WF ratio.
    wf_folds = list(wf_javid.get("folds") or [])
    active_folds = [f for f in wf_folds if int(f.get("trades") or 0) > 0]
    if active_folds:
        wf_total = len(active_folds)
        wf_pos = sum(1 for f in active_folds if float(f.get("pnl") or 0.0) > 0.0)
    else:
        wf_total = int(wf_javid.get("total_folds") or 0)
        wf_pos = int(wf_javid.get("positive_folds") or 0)
    wf_ratio = (wf_pos / wf_total) if wf_total else 0.0

    closed = int(paper_outcomes.get("n_closed") or 0)
    paper_wr = float(paper_outcomes.get("win_rate") or 0.0)

    def _progress(current: float, target: float) -> float:
        if target <= 0:
            return 1.0
        return float(min(1.0, max(0.0, current / target)))

    checks = [
        {
            "id": "paper_sample",
            "title_fa": f"حداقل {gates['min_closed_paper_trades']} معاملهٔ Paper بسته‌شده",
            "current": closed,
            "target": gates["min_closed_paper_trades"],
            "ok": closed >= gates["min_closed_paper_trades"],
            "progress": _progress(closed, gates["min_closed_paper_trades"]),
        },
        {
            "id": "paper_win_rate",
            "title_fa": f"Win-rate Paper ≥ {gates['min_paper_win_rate']:.0%}",
            "current": round(paper_wr, 4),
            "target": gates["min_paper_win_rate"],
            "ok": closed > 0 and paper_wr >= gates["min_paper_win_rate"],
            "progress": _progress(paper_wr, gates["min_paper_win_rate"]) if closed > 0 else 0.0,
        },
        {
            "id": "btc_javid_pf",
            "title_fa": f"Profit Factor قوانین کامل BTC ≥ {gates['min_btc_javid_profit_factor']}",
            "current": round(btc_pf, 4),
            "target": gates["min_btc_javid_profit_factor"],
            "ok": btc_pf >= gates["min_btc_javid_profit_factor"],
            "progress": _progress(btc_pf, gates["min_btc_javid_profit_factor"]),
        },
        {
            "id": "wf_javid",
            "title_fa": (
                f"نسبت فولد مثبت WF (با معامله) ≥ "
                f"{gates['min_wf_javid_positive_ratio']:.0%}"
            ),
            "current": round(wf_ratio, 4),
            "target": gates["min_wf_javid_positive_ratio"],
            "ok": wf_total > 0 and wf_ratio >= gates["min_wf_javid_positive_ratio"],
            "progress": _progress(wf_ratio, gates["min_wf_javid_positive_ratio"]),
            "detail": {
                "active_folds": wf_total,
                "positive_folds": wf_pos,
                "all_folds": int(wf_javid.get("total_folds") or len(wf_folds)),
            },
        },
    ]
    ready = all(c["ok"] for c in checks)
    progress_overall = sum(float(c["progress"]) for c in checks) / len(checks)
    now = dual_date(datetime.now(timezone.utc), with_time=True)
    payload = {
        "updated_at": now,
        "phase2_ready": ready,
        "progress_overall": round(progress_overall, 4),
        "progress_pct": int(round(progress_overall * 100)),
        "verdict_fa": (
            "آمادگی Demo/Testnet تأیید شد"
            if ready
            else "هنوز برای فاز بعد آماده نیست — جمع‌آوری شواهد Paper ادامه دارد"
        ),
        "gates": checks,
        "paper": paper_outcomes,
        "note_fa": "Train مدل ML انجام نمی‌شود؛ آمادگی فقط با شواهد قانون‌محور و Paper سنجیده می‌شود.",
    }
    READINESS_PATH.parent.mkdir(parents=True, exist_ok=True)
    READINESS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def run_multi_symbol_check(
    *,
    symbols: tuple[str, ...] = DEFAULT_SYMBOLS,
    timeframe: str = "4h",
    days: int = 400,
    preset: str = "javid",
    signals_path: Path = SIGNALS_PATH,
    checks_path: Path = CHECKS_PATH,
) -> list[dict]:
    """One paper pass across symbols: log checks + new signals."""
    from paper_trader import evaluate_once

    snapshots: list[dict] = []
    for symbol in symbols:
        snap = evaluate_once(
            symbol=symbol,
            timeframe=timeframe,
            days=days,
            log_path=signals_path,
            state_path=Path(f"data/paper_state_{symbol.lower()}.json"),
            preset=preset,
            checks_path=checks_path,
        )
        snapshots.append(snap)
    # Keep BTC as the canonical state file for older tools.
    btc = next((s for s in snapshots if s.get("symbol") == "BTCUSDT"), None)
    if btc:
        Path("data/paper_state.json").write_text(
            json.dumps(btc, indent=2, default=str), encoding="utf-8"
        )
    return snapshots


def main() -> None:
    import argparse

    p = argparse.ArgumentParser(description="Paper journal / readiness tools")
    p.add_argument("--seed", action="store_true", help="Seed historical signals into paper log")
    p.add_argument("--resolve", action="store_true", help="Resolve open paper outcomes")
    p.add_argument("--force-resolve", action="store_true", help="Recompute all outcomes from scratch")
    p.add_argument("--check", action="store_true", help="Run multi-symbol paper check")
    p.add_argument("--days", type=int, default=400)
    p.add_argument("--preset", default="javid")
    p.add_argument("--max-per-symbol", type=int, default=40)
    args = p.parse_args()

    if args.seed:
        n = seed_historical_signals(
            days=args.days,
            preset=args.preset,
            max_per_symbol=args.max_per_symbol,
        )
        print(f"Seeded {n} historical paper signals")
    if args.check:
        snaps = run_multi_symbol_check(days=args.days, preset=args.preset)
        print(f"Checked {len(snaps)} symbols")
    if args.resolve or args.force_resolve or args.seed or args.check:
        summary = update_signal_outcomes(days=args.days, force=bool(args.force_resolve))
        print(
            f"Outcomes | signals={summary['n_signals']} closed={summary['n_closed']} "
            f"open={summary['n_open']} WR={summary['win_rate']:.1%}"
        )


if __name__ == "__main__":
    main()
