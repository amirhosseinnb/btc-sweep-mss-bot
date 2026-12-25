"""
SMT divergence report across NAS100 / US500 / US30.

Research only. Does not change Demo entries, scores, or order flags.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from jalali import dual_date
from market_symbols import INDEX_SYMBOLS
from run import load_ohlcv

PAIRS = (
    ("NAS100", "US500"),
    ("NAS100", "US30"),
    ("US500", "US30"),
)
HORIZONS = (6, 12)  # 4h bars: 1 day and 2 days
SWING = 2


def _load_index(symbol: str) -> pd.DataFrame:
    path = Path("data") / f"{symbol.lower()}_4h.csv"
    if not path.exists():
        raise FileNotFoundError(f"missing {path}")
    df = load_ohlcv(path)
    return df[["open", "high", "low", "close"]].copy()


def _swing_highs(high: pd.Series) -> list[int]:
    vals = high.to_numpy()
    out: list[int] = []
    for i in range(SWING, len(vals) - SWING):
        window = vals[i - SWING : i + SWING + 1]
        if vals[i] >= window.max() and (window == vals[i]).sum() == 1:
            out.append(i)
    return out


def _swing_lows(low: pd.Series) -> list[int]:
    vals = low.to_numpy()
    out: list[int] = []
    for i in range(SWING, len(vals) - SWING):
        window = vals[i - SWING : i + SWING + 1]
        if vals[i] <= window.min() and (window == vals[i]).sum() == 1:
            out.append(i)
    return out


def _pair_events(left: pd.DataFrame, right: pd.DataFrame, left_name: str, right_name: str) -> list[dict]:
    joined = left.join(right, lsuffix="_l", rsuffix="_r", how="inner")
    if joined.empty:
        return []
    events: list[dict] = []
    for side, finder, col_l, col_r in (
        ("bearish", _swing_highs, "high_l", "high_r"),
        ("bullish", _swing_lows, "low_l", "low_r"),
    ):
        swings_l = finder(joined[col_l])
        swings_r = finder(joined[col_r])
        events.extend(
            _match_smt(
                joined,
                swings_l,
                swings_r,
                col_l,
                col_r,
                left_name,
                right_name,
                side,
            )
        )
    events.sort(key=lambda row: row["time"])
    return events


def _match_smt(
    joined: pd.DataFrame,
    swings_l: list[int],
    swings_r: list[int],
    col_l: str,
    col_r: str,
    left_name: str,
    right_name: str,
    side: str,
) -> list[dict]:
    out: list[dict] = []
    if len(swings_l) < 2 or len(swings_r) < 2:
        return out
    # Confirm on the later of the two swing confirmations.
    for i in range(1, len(swings_l)):
        a_prev, a_now = swings_l[i - 1], swings_l[i]
        partner = _nearest_swing(swings_r, a_now, max_dist=3)
        if partner is None or partner == 0:
            continue
        b_now = swings_r[partner]
        b_prev = swings_r[partner - 1]
        a_ext = float(joined[col_l].iloc[a_now])
        a_prev_ext = float(joined[col_l].iloc[a_prev])
        b_ext = float(joined[col_r].iloc[b_now])
        b_prev_ext = float(joined[col_r].iloc[b_prev])
        left_broke = a_ext > a_prev_ext if side == "bearish" else a_ext < a_prev_ext
        right_broke = b_ext > b_prev_ext if side == "bearish" else b_ext < b_prev_ext
        if left_broke == right_broke:
            continue
        confirm_i = max(a_now, b_now) + SWING
        if confirm_i >= len(joined) - 1:
            continue
        leader = left_name if left_broke else right_name
        laggard = right_name if left_broke else left_name
        ts = joined.index[confirm_i]
        row = {
            "time": ts.isoformat(),
            "pair": f"{left_name}/{right_name}",
            "side": side,
            "leader": leader,
            "laggard": laggard,
            "confirm_index": int(confirm_i),
        }
        close = joined["close_l"] if leader == left_name else joined["close_r"]
        px = float(close.iloc[confirm_i])
        for horizon in HORIZONS:
            fut_i = confirm_i + horizon
            if fut_i >= len(joined):
                row[f"ret_{horizon}"] = None
                row[f"hit_{horizon}"] = None
                continue
            fut = float(close.iloc[fut_i])
            ret = (fut - px) / px if px else 0.0
            # Bearish SMT expects the leader's later close to be lower.
            hit = ret < 0 if side == "bearish" else ret > 0
            row[f"ret_{horizon}"] = round(ret, 6)
            row[f"hit_{horizon}"] = bool(hit)
        out.append(row)
    return out


def _nearest_swing(swings: list[int], target: int, max_dist: int) -> int | None:
    best = None
    best_dist = max_dist + 1
    for idx, pos in enumerate(swings):
        dist = abs(pos - target)
        if dist < best_dist:
            best = idx
            best_dist = dist
    if best is None or best_dist > max_dist:
        return None
    return best


def _summarize(events: list[dict], baseline: dict) -> dict:
    summary = {"n": len(events)}
    for horizon in HORIZONS:
        hits = [e[f"hit_{horizon}"] for e in events if e.get(f"hit_{horizon}") is not None]
        rets = [e[f"ret_{horizon}"] for e in events if e.get(f"ret_{horizon}") is not None]
        summary[f"n_{horizon}"] = len(hits)
        summary[f"hit_rate_{horizon}"] = round(sum(1 for h in hits if h) / len(hits), 4) if hits else None
        summary[f"avg_ret_{horizon}"] = round(sum(rets) / len(rets), 6) if rets else None
        summary[f"baseline_hit_{horizon}"] = baseline.get(f"hit_{horizon}")
    return summary


def _baseline(series: pd.Series) -> dict:
    out = {}
    for horizon in HORIZONS:
        ups = 0
        downs = 0
        for i in range(0, len(series) - horizon):
            ret = float(series.iloc[i + horizon] - series.iloc[i])
            if ret > 0:
                ups += 1
            elif ret < 0:
                downs += 1
        total = ups + downs
        # Neutral baseline: share of bars that later moved in either direction is not directional skill.
        out[f"up_rate_{horizon}"] = round(ups / total, 4) if total else None
        out[f"hit_{horizon}"] = round(max(ups, downs) / total, 4) if total else None
        out[f"n_{horizon}"] = total
    return out


def build_smt_report() -> dict:
    frames = {symbol: _load_index(symbol) for symbol in INDEX_SYMBOLS}
    pair_reports = []
    all_events: list[dict] = []
    for left_name, right_name in PAIRS:
        events = _pair_events(frames[left_name], frames[right_name], left_name, right_name)
        base = _baseline(frames[left_name]["close"])
        pair_reports.append(
            {
                "pair": f"{left_name}/{right_name}",
                "summary": _summarize(events, base),
                "recent": [
                    {
                        **{k: v for k, v in ev.items() if k != "confirm_index"},
                        "time_label": dual_date(ev["time"], with_time=True)["label"],
                    }
                    for ev in events[-8:]
                ],
            }
        )
        all_events.extend(events)

    overall = _summarize(all_events, _baseline(frames["NAS100"]["close"]))
    hit6 = overall.get("hit_rate_6")
    verdict = "نمونه برای فیلتر ورود کافی نیست"
    if overall["n"] >= 40 and hit6 is not None and hit6 >= 0.55:
        verdict = "نتیجه اولیه قابل پیگیری است؛ هنوز وارد Demo یا قوانین ورود نشده"
    elif overall["n"] >= 40 and hit6 is not None and hit6 < 0.52:
        verdict = "فعلاً برتری پایداری نسبت به جهت تصادفی دیده نشد؛ فیلتر ورود نمی‌شود"

    now = datetime.now(timezone.utc)
    return {
        "generated_at": dual_date(now, with_time=True),
        "timeframe": "4h",
        "symbols": list(INDEX_SYMBOLS),
        "definition_fa": (
            "SMT وقتی است که یکی از دو شاخص سقف یا کف سوئینگ جدید می‌سازد و دیگری همان شکست را تأیید نمی‌کند. "
            "سقف جدیدِ یک‌طرفه به‌عنوان SMT نزولی و کف جدیدِ یک‌طرفه به‌عنوان SMT صعودی ثبت می‌شود."
        ),
        "note_fa": "این گزارش فقط پژوهشی است و ورود Demo یا امتیاز سیگنال را تغییر نمی‌دهد.",
        "orders_enabled": False,
        "horizons_bars": list(HORIZONS),
        "overall": overall,
        "pairs": pair_reports,
        "verdict_fa": verdict,
        "sample_start": dual_date(frames["NAS100"].index.min(), with_time=True),
        "sample_end": dual_date(frames["NAS100"].index.max(), with_time=True),
    }


def write_smt_report(report: dict | None = None) -> dict:
    payload = report or build_smt_report()
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    for folder in (Path("docs"), Path("share")):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "smt_report.json").write_text(text, encoding="utf-8")
    return payload


def main() -> None:
    report = write_smt_report()
    overall = report["overall"]
    print(
        f"SMT report | events={overall['n']} "
        f"hit6={overall.get('hit_rate_6')} hit12={overall.get('hit_rate_12')} "
        f"| {report['verdict_fa']}"
    )


if __name__ == "__main__":
    main()
