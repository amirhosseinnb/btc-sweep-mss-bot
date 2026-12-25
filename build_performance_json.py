"""
Build docs/performance.json (+ share/) for the public UI market report.
Runs best + full-rulebook presets where data exists.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from backtester import Backtester
from jalali import dual_date
from live_diagnostics import (
    downsample_equity,
    jalali_month_calendar,
    market_warning,
    paper_journal_rows,
    paper_journal_summary,
)
from market_symbols import BACKTEST_CSVS, market_meta_from_csv
from paper_journal import (
    READINESS_PATH,
    build_readiness,
    summarize_core_paper_outcomes,
    update_signal_outcomes,
)
from rulebook import javid_backtest_config, javid_strategy_config, sfp_strategy_config
from run import load_ohlcv
from validate import best_backtest_config, best_strategy_config, walk_forward_folds


def _pf(v: float) -> float | None:
    if v == float("inf"):
        return None
    return float(v)


def _sfp_backtest():
    from backtester import BacktestConfig
    from trade_management import TradeManageConfig

    return BacktestConfig(
        initial_equity=10_000.0,
        risk_per_trade=0.01,
        fee_bps=4.0,
        slippage_bps=2.0,
        spread_bps=2.0,
        enable_risk_guards=True,
        max_trades_per_day=1,
        cooldown_bars_after_loss=2,
        trade_manage=TradeManageConfig(enable=True),
    )


def _run(csv_path: Path, preset: str) -> tuple[dict, object]:
    df = load_ohlcv(csv_path)
    if preset == "javid":
        cfg = javid_strategy_config()
        bt = javid_backtest_config()
    elif preset == "sfp":
        cfg = sfp_strategy_config()
        bt = _sfp_backtest()
    else:
        cfg = best_strategy_config()
        bt = best_backtest_config()
    result = Backtester(cfg, bt).run(df)
    m = result.metrics
    start = dual_date(df.index[0])
    end = dual_date(df.index[-1])
    meta = market_meta_from_csv(csv_path)
    row = {
        "symbol": meta["symbol"],
        "name": meta["name"],
        "name_fa": meta["name_fa"],
        "preset": preset,
        "bars": len(df),
        "start": start,
        "end": end,
        "trades": int(m["n_trades"]),
        "win_rate": float(m["win_rate"]),
        "pnl": float(m["total_pnl"]),
        "max_drawdown": float(m["max_drawdown"]),
        "profit_factor": _pf(float(m["profit_factor"])),
        "final_equity": float(m["final_equity"]),
    }
    warn = market_warning(row) if preset == "javid" else None
    if warn:
        row["warning_fa"] = warn
        row["caution"] = True
    else:
        row["caution"] = False
    return row, result


def _wf_pack(csv_path: Path, *, preset: str) -> dict:
    df = load_ohlcv(csv_path)
    if preset == "javid":
        folds_df = walk_forward_folds(
            df,
            strategy=javid_strategy_config(),
            backtest=javid_backtest_config(),
        )
    elif preset == "sfp":
        folds_df = walk_forward_folds(
            df,
            strategy=sfp_strategy_config(),
            backtest=_sfp_backtest(),
        )
    else:
        folds_df = walk_forward_folds(df)

    rows: list[dict] = []
    for _, r in folds_df.iterrows():
        pf = r["profit_factor"]
        rows.append(
            {
                "start": dual_date(r["oos_start"]),
                "end": dual_date(r["oos_end"]),
                "bars": int(r["bars"]),
                "trades": int(r["trades"]),
                "win_rate": float(r["win_rate"]),
                "pnl": float(r["total_pnl"]),
                "max_drawdown": float(r["max_drawdown"]),
                "profit_factor": None if pf == float("inf") else float(pf),
                "final_equity": float(r["final_equity"]),
            }
        )
    pos = sum(1 for r in rows if r["pnl"] > 0)
    return {
        "preset": preset,
        "fold_days": 90,
        "positive_folds": pos,
        "total_folds": len(rows),
        "folds": rows,
    }


def build() -> dict:
    assets_best = []
    assets_javid = []
    assets_sfp = []
    equity_curves: dict[str, dict] = {"best": {}, "javid": {}, "sfp": {}}

    for path in BACKTEST_CSVS:
        if not path.exists():
            continue
        best_row, best_res = _run(path, "best")
        javid_row, javid_res = _run(path, "javid")
        sfp_row, sfp_res = _run(path, "sfp")
        assets_best.append(best_row)
        assets_javid.append(javid_row)
        assets_sfp.append(sfp_row)
        name = best_row["name"]
        equity_curves["best"][name] = downsample_equity(best_res.equity_curve)
        equity_curves["javid"][name] = downsample_equity(javid_res.equity_curve)
        equity_curves["sfp"][name] = downsample_equity(sfp_res.equity_curve)

    btc = Path("data/btcusdt_4h.csv")
    wf_best = _wf_pack(btc, preset="best") if btc.exists() else {
        "preset": "best", "fold_days": 90, "positive_folds": 0, "total_folds": 0, "folds": []
    }
    wf_javid = _wf_pack(btc, preset="javid") if btc.exists() else {
        "preset": "javid", "fold_days": 90, "positive_folds": 0, "total_folds": 0, "folds": []
    }
    wf_sfp = _wf_pack(btc, preset="sfp") if btc.exists() else {
        "preset": "sfp", "fold_days": 90, "positive_folds": 0, "total_folds": 0, "folds": []
    }
    index_csvs = {
        "NAS100": Path("data/nas100_4h.csv"),
        "US500": Path("data/us500_4h.csv"),
        "US30": Path("data/us30_4h.csv"),
    }
    walk_forward = {"best": {"BTC": wf_best}, "javid": {"BTC": wf_javid}, "sfp": {"BTC": wf_sfp}}
    for name, path in index_csvs.items():
        if not path.exists():
            continue
        for preset in ("best", "javid", "sfp"):
            walk_forward[preset][name] = _wf_pack(path, preset=preset)

    if Path("data/paper_signals.csv").exists():
        paper = update_signal_outcomes(days=400)
    elif Path("data/paper_outcomes.json").exists():
        paper = json.loads(Path("data/paper_outcomes.json").read_text(encoding="utf-8"))
    else:
        paper = {
            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            "n_signals": 0,
            "n_closed": 0,
            "n_open": 0,
            "n_wins": 0,
            "win_rate": 0.0,
            "avg_pnl_r": 0.0,
        }

    journal_rows = paper_journal_rows(limit=80)
    journal = {
        "summary": paper_journal_summary(journal_rows),
        "rows": journal_rows,
        "calendar": jalali_month_calendar(journal_rows),
        "note_fa": "ژورنال Paper؛ آمار live و seed جداست. سفارش واقعی نیست.",
    }

    paper_core = summarize_core_paper_outcomes() if Path("data/paper_signals.csv").exists() else paper
    readiness = build_readiness(
        paper_outcomes=paper_core,
        markets_javid=assets_javid,
        wf_javid=wf_javid,
    )

    now = datetime.now(timezone.utc)
    javid_cfg = javid_strategy_config()
    return {
        "generated_at": dual_date(now, with_time=True),
        "generated_note_fa": "گزارش بک‌تست آفلاین با کارمزد/اسلیپیج/ریسک؛ سفارش واقعی نیست.",
        "phase1_status": "complete_read_only",
        "assumptions_fa": [
            "سرمایه شروع: ۱۰٬۰۰۰ USDT",
            "ریسک هر معامله: ۱٪",
            f"حداقل R:R قوانین کامل = {javid_cfg.risk_reward:g}",
            "تایم‌فریم: ۴ ساعته",
            "تمرکز پایش شاخص: NAS100 نزدک · US500 اس‌اند‌پی · US30 داوجونز",
            "گزارش SMT فقط پژوهشی است و فیلتر ورود Demo نیست",
            "ساعت پروژه: America/New_York",
            "سقف ۱ معامله/روز + کول‌داون ۲ بار بعد از ضرر (قوانین کامل)",
        ],
        "markets_best": assets_best,
        "markets_javid": assets_javid,
        "markets_sfp": assets_sfp,
        "equity_curves": equity_curves,
        "walk_forward_btc_best": wf_best,
        "walk_forward_btc_javid": wf_javid,
        "walk_forward_btc_sfp": wf_sfp,
        "walk_forward": walk_forward,
        "paper_outcomes": paper,
        "paper_journal": journal,
        "readiness": readiness,
        "rulebook_coverage": [
            {"id": "philosophy", "title_fa": "فلسفه قانون‌محور", "status": "done", "code": "philosophy.py"},
            {"id": "price_action", "title_fa": "Price Action (BOS/CHOCH)", "status": "done", "code": "price_action.py"},
            {"id": "ict", "title_fa": "ICT: FVG / OB / OTE / PD", "status": "done", "code": "ict.py"},
            {"id": "sweep_mss", "title_fa": "Liquidity Sweep + MSS", "status": "done", "code": "core_strategy.py"},
            {"id": "sfp", "title_fa": "SFP (Swing Failure Pattern)", "status": "done", "code": "sfp.py"},
            {"id": "crt", "title_fa": "CRT Range / Sweep / Reclaim", "status": "done", "code": "crt.py"},
            {"id": "divergence", "title_fa": "Divergence Regular + Hidden", "status": "done", "code": "divergence.py"},
            {"id": "scoring", "title_fa": "امتیاز ۲۴تایی ۱۲×۰–۲", "status": "done", "code": "scoring.py"},
            {"id": "golden", "title_fa": "قانون طلایی Sweep+MSS+R:R≥۲", "status": "done", "code": "scoring.passes_critical_gates"},
            {"id": "targets", "title_fa": "هدف نقدینگی / CRT / Fixed RR", "status": "done", "code": "targets.py"},
            {"id": "risk", "title_fa": "ریسک ۱٪ + ضرر روزانه + ضرر متوالی", "status": "done", "code": "risk.py"},
            {"id": "no_trade", "title_fa": "No-Trade Gate", "status": "done", "code": "no_trade.py"},
            {"id": "manage", "title_fa": "Trade Management", "status": "done", "code": "trade_management.py"},
            {"id": "backtest", "title_fa": "Backtest + Walk-Forward", "status": "done", "code": "backtester.py / validate.py"},
            {"id": "paper", "title_fa": "Paper فقط‌خواندنی (قوانین کامل)", "status": "done", "code": "paper_trader.py"},
            {"id": "journal", "title_fa": "ژورنال Paper + آمادگی فاز ۲", "status": "done", "code": "paper_journal.py"},
            {"id": "demo_virtual", "title_fa": "حساب Demo مجازی (بدون صرافی)", "status": "done", "code": "demo_trader.py"},
            {"id": "testnet", "title_fa": "Binance Futures Testnet", "status": "done", "code": "testnet_trader.py"},
            {"id": "report", "title_fa": "گزارش بازارها + شمسی در UI", "status": "done", "code": "performance.json"},
            {"id": "live_orders", "title_fa": "Mainnet / پول واقعی", "status": "phase2", "code": "عمداً خاموش"},
        ],
    }


def main() -> None:
    payload = build()
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    for folder in (Path("docs"), Path("share")):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "performance.json").write_text(text, encoding="utf-8")
    if READINESS_PATH.exists():
        readiness_text = READINESS_PATH.read_text(encoding="utf-8")
        for folder in (Path("docs"), Path("share")):
            (folder / "paper_readiness.json").write_text(readiness_text, encoding="utf-8")
    # Mirror journal for direct fetch if needed
    journal_text = json.dumps(payload["paper_journal"], ensure_ascii=False, indent=2)
    for folder in (Path("docs"), Path("share")):
        (folder / "paper_journal.json").write_text(journal_text, encoding="utf-8")
    print(
        f"performance.json written | best_markets={len(payload['markets_best'])} "
        f"| javid={len(payload['markets_javid'])} "
        f"| sfp={len(payload.get('markets_sfp') or [])} "
        f"| journal={payload['paper_journal']['summary']['n_rows']} "
        f"| phase2_ready={payload['readiness']['phase2_ready']} "
        f"| progress={payload['readiness'].get('progress_pct', 0)}%"
    )


if __name__ == "__main__":
    main()
