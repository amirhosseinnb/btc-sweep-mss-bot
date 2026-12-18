"""
Swing Failure Pattern (SFP) — AJV Phase-1 research preset.

Definition (default Rulebook draft):
  Bullish SFP: wick breaks below a confirmed swing low, close back above it.
  Bearish SFP: wick breaks above a confirmed swing high, close back below it.

This is the classic "failed swing break / liquidity grab + reclaim close".
It is closely related to Liquidity Sweep, but SFP is named and traded as a
standalone pattern (entry can be on the SFP candle itself).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from core_strategy import (
    Side,
    SweepEvent,
    SwingPoint,
    _require_ohlcv,
    detect_liquidity_sweeps,
    detect_swing_points,
)


@dataclass(frozen=True)
class SFPEvent:
    """A completed Swing Failure Pattern on one closed candle."""

    index: int
    side: Side  # LONG = bullish SFP, SHORT = bearish SFP
    swing_level: float
    extreme: float
    reference_swing_index: int
    opposite_swing_price: float
    penetration: float

    def as_sweep(self) -> SweepEvent:
        """Reuse existing signal/scoring pipeline that expects SweepEvent."""
        return SweepEvent(
            index=self.index,
            side=self.side,
            swept_level=self.swing_level,
            sweep_extreme=self.extreme,
            reference_swing_index=self.reference_swing_index,
            opposite_swing_price=self.opposite_swing_price,
        )


def detect_sfp(
    df: pd.DataFrame,
    *,
    swing_n: int = 3,
    swings: list[SwingPoint] | None = None,
) -> list[SFPEvent]:
    """
    Detect SFPs from OHLCV.

    Under the AJV default definition, SFP coincides with the existing
    liquidity-sweep rule (pierce + close back through the swing).
    """
    data = _require_ohlcv(df)
    swing_list = swings if swings is not None else detect_swing_points(data, n=swing_n)
    sweeps = detect_liquidity_sweeps(data, swing_list)
    highs = data["high"].to_numpy(dtype=float)
    lows = data["low"].to_numpy(dtype=float)

    out: list[SFPEvent] = []
    for sw in sweeps:
        if sw.side is Side.LONG:
            penetration = float(sw.swept_level - lows[sw.index])
        else:
            penetration = float(highs[sw.index] - sw.swept_level)
        out.append(
            SFPEvent(
                index=sw.index,
                side=sw.side,
                swing_level=sw.swept_level,
                extreme=sw.sweep_extreme,
                reference_swing_index=sw.reference_swing_index,
                opposite_swing_price=sw.opposite_swing_price,
                penetration=max(0.0, penetration),
            )
        )
    return out


def sfp_flags(n_bars: int, events: list[SFPEvent]) -> tuple[np.ndarray, np.ndarray]:
    bull = np.zeros(n_bars, dtype=bool)
    bear = np.zeros(n_bars, dtype=bool)
    for ev in events:
        if ev.side is Side.LONG:
            bull[ev.index] = True
        else:
            bear[ev.index] = True
    return bull, bear


def sfp_strategy_config():
    """Canonical standalone SFP preset (research / compare)."""
    from core_strategy import StrategyConfig

    return StrategyConfig(
        require_htf_bias=True,
        require_session=True,
        session_mode="london_ny",
        entry_mode="sfp_close",
        min_sweep_atr_mult=0.15,
        # Evidence: RR 2.5 + score≥16 + CRT reclaim + divergence
        # cut drawdown vs pattern-pure; displacement/CRT-sweep overfit to ~0 trades.
        risk_reward=2.5,
        tp_mode="liquidity",
        enable_scoring=True,
        reject_weak_scores=True,
        min_score=16,
        require_crt_reclaim=True,
        require_divergence=True,
        accept_hidden_divergence=True,
        require_crt_sweep=False,
        require_displacement=False,
    )
