"""
Download historical OHLCV for AJV markets.

Crypto: Binance public API (no API key).
US indices (NAS100 / US500 / US30): Yahoo Finance public chart API.

Example:
    python download_data.py
    python download_data.py --symbol BTCUSDT --timeframe 1h --days 365
    python download_data.py --symbol NAS100 --timeframe 4h --days 730
"""

from __future__ import annotations

import argparse
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import requests

from market_symbols import canonical_symbol, is_index_symbol, yahoo_ticker

# Prefer the public market-data host first (works better from CI/cloud).
API_BASES = (
    "https://data-api.binance.vision",
    "https://api.binance.com",
    "https://api1.binance.com",
)

YAHOO_HOSTS = (
    "https://query1.finance.yahoo.com",
    "https://query2.finance.yahoo.com",
)
YAHOO_HEADERS = {"User-Agent": "Mozilla/5.0 AJV-research/1.0"}
# Yahoo 60m history is typically capped around 730 days.
YAHOO_MAX_DAYS = 730

TIMEFRAME_MS = {
    "1m": 60_000,
    "3m": 180_000,
    "5m": 300_000,
    "15m": 900_000,
    "30m": 1_800_000,
    "1h": 3_600_000,
    "2h": 7_200_000,
    "4h": 14_400_000,
    "1d": 86_400_000,
}


def _get_json(path: str, params: dict) -> object:
    """GET JSON from the first reachable Binance-compatible host."""
    last_error: Exception | None = None
    for base in API_BASES:
        url = f"{base}{path}"
        try:
            resp = requests.get(url, params=params, timeout=30)
            # 451 = geo-blocked on some hosts/regions.
            if resp.status_code == 451:
                last_error = requests.HTTPError(f"451 from {base}", response=resp)
                continue
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            continue
    raise RuntimeError(f"All Binance API hosts failed for {path}: {last_error}")


def fetch_ticker_price(symbol: str) -> float:
    if is_index_symbol(symbol):
        return fetch_yahoo_price(symbol)
    data = _get_json("/api/v3/ticker/price", {"symbol": symbol.upper()})
    if not isinstance(data, dict) or "price" not in data:
        raise RuntimeError(f"Unexpected ticker payload: {data}")
    return float(data["price"])


def _yahoo_chart(ticker: str, *, interval: str, start_s: int, end_s: int) -> dict:
    params = {
        "interval": interval,
        "period1": str(int(start_s)),
        "period2": str(int(end_s)),
        "includePrePost": "false",
        "events": "div,splits",
    }
    last_error: Exception | None = None
    path = f"/v8/finance/chart/{quote(ticker, safe='')}"
    for host in YAHOO_HOSTS:
        try:
            resp = requests.get(
                f"{host}{path}",
                params=params,
                headers=YAHOO_HEADERS,
                timeout=30,
            )
            # Some Yahoo futures reject older 60m windows with 422; caller may shrink.
            if resp.status_code == 422:
                last_error = requests.HTTPError(
                    f"422 from {host} for {ticker} {interval}",
                    response=resp,
                )
                continue
            resp.raise_for_status()
            payload = resp.json()
            err = (payload.get("chart") or {}).get("error")
            if err:
                raise RuntimeError(f"Yahoo chart error for {ticker}: {err}")
            result = ((payload.get("chart") or {}).get("result") or [None])[0]
            if not result:
                raise RuntimeError(f"Empty Yahoo chart for {ticker}")
            return result
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            continue
    raise RuntimeError(f"Yahoo chart failed for {ticker}: {last_error}")


def fetch_yahoo_price(symbol: str) -> float:
    ticker = yahoo_ticker(symbol)
    if not ticker:
        raise ValueError(f"No Yahoo ticker for {symbol}")
    end = int(time.time())
    start = end - 5 * 86400
    result = _yahoo_chart(ticker, interval="60m", start_s=start, end_s=end)
    meta = result.get("meta") or {}
    price = meta.get("regularMarketPrice")
    if price is None:
        raise RuntimeError(f"No Yahoo mark price for {ticker}")
    return float(price)


def fetch_yahoo_ohlcv(
    symbol: str,
    timeframe: str,
    start_ms: int,
    end_ms: int,
) -> pd.DataFrame:
    ticker = yahoo_ticker(symbol)
    if not ticker:
        raise ValueError(f"No Yahoo ticker for {symbol}")
    if timeframe not in TIMEFRAME_MS:
        raise ValueError(f"Unsupported timeframe: {timeframe}")

    # Pull 60m in chunks — Yahoo rejects some futures if the 60m window is too wide.
    start_s = int(start_ms // 1000)
    end_s = int(end_ms // 1000)
    chunk_s = 30 * 86400
    frames: list[pd.DataFrame] = []
    cursor = start_s
    while cursor < end_s:
        chunk_end = min(end_s, cursor + chunk_s)
        result = None
        try:
            result = _yahoo_chart(
                ticker,
                interval="60m",
                start_s=cursor,
                end_s=chunk_end,
            )
        except Exception:
            # Oldest 60m windows can 422 on some futures; skip and keep newer bars.
            result = None
        if result:
            stamps = result.get("timestamp") or []
            quote_rows = ((result.get("indicators") or {}).get("quote") or [{}])[0]
            if stamps:
                frames.append(
                    pd.DataFrame(
                        {
                            "timestamp": pd.to_datetime(stamps, unit="s", utc=True),
                            "open": pd.to_numeric(quote_rows.get("open"), errors="coerce"),
                            "high": pd.to_numeric(quote_rows.get("high"), errors="coerce"),
                            "low": pd.to_numeric(quote_rows.get("low"), errors="coerce"),
                            "close": pd.to_numeric(quote_rows.get("close"), errors="coerce"),
                            "volume": pd.to_numeric(quote_rows.get("volume"), errors="coerce"),
                        }
                    )
                )
        if chunk_end <= cursor:
            break
        cursor = chunk_end
        time.sleep(0.2)

    if not frames:
        raise RuntimeError(f"No Yahoo bars for {ticker}")
    raw = pd.concat(frames, ignore_index=True)
    raw = (
        raw.dropna(subset=["open", "high", "low", "close"])
        .drop_duplicates(subset=["timestamp"])
        .sort_values("timestamp")
        .reset_index(drop=True)
    )
    if raw.empty:
        raise RuntimeError(f"Yahoo returned empty OHLCV for {ticker}")

    if timeframe == "1h":
        return raw

    rule = {
        "4h": "4h",
        "1d": "1D",
        "2h": "2h",
        "30m": "30min",
        "15m": "15min",
    }.get(timeframe)
    if rule is None:
        raise ValueError(f"Index download does not support timeframe {timeframe}")

    indexed = raw.set_index("timestamp")
    resampled = indexed.resample(rule, label="left", closed="left").agg(
        {
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum",
        }
    )
    out = (
        resampled.dropna(subset=["open", "high", "low", "close"])
        .reset_index()
        .sort_values("timestamp")
        .reset_index(drop=True)
    )
    return out


def ohlcv_to_klines(df: pd.DataFrame, timeframe: str) -> list[list]:
    step = TIMEFRAME_MS[timeframe]
    rows: list[list] = []
    for rec in df.itertuples(index=False):
        open_ms = int(pd.Timestamp(rec.timestamp).timestamp() * 1000)
        vol = float(rec.volume) if pd.notna(rec.volume) else 0.0
        rows.append(
            [
                open_ms,
                float(rec.open),
                float(rec.high),
                float(rec.low),
                float(rec.close),
                vol,
                open_ms + step - 1,
                0.0,
                0,
                0.0,
                0.0,
                0,
            ]
        )
    return rows


def fetch_klines(
    symbol: str,
    timeframe: str,
    start_ms: int,
    end_ms: int,
    *,
    limit: int = 1000,
    pause_s: float = 0.15,
) -> list[list]:
    if timeframe not in TIMEFRAME_MS:
        raise ValueError(f"Unsupported timeframe: {timeframe}. Choose from {sorted(TIMEFRAME_MS)}")
    if is_index_symbol(symbol):
        df = fetch_yahoo_ohlcv(symbol, timeframe, start_ms, end_ms)
        return ohlcv_to_klines(df, timeframe)

    rows: list[list] = []
    cursor = start_ms
    step = TIMEFRAME_MS[timeframe]

    while cursor < end_ms:
        params = {
            "symbol": symbol.upper(),
            "interval": timeframe,
            "startTime": cursor,
            "endTime": end_ms,
            "limit": limit,
        }
        batch = _get_json("/api/v3/klines", params)
        if not isinstance(batch, list) or not batch:
            break

        rows.extend(batch)
        last_open = int(batch[-1][0])
        next_cursor = last_open + step
        if next_cursor <= cursor:
            break
        cursor = next_cursor
        time.sleep(pause_s)

    return rows


def klines_to_df(rows: list[list]) -> pd.DataFrame:
    if not rows:
        raise ValueError("No klines returned from Binance")

    df = pd.DataFrame(
        rows,
        columns=[
            "open_time",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "close_time",
            "quote_volume",
            "trades",
            "taker_buy_base",
            "taker_buy_quote",
            "ignore",
        ],
    )
    out = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(df["open_time"], unit="ms", utc=True),
            "open": pd.to_numeric(df["open"], errors="coerce"),
            "high": pd.to_numeric(df["high"], errors="coerce"),
            "low": pd.to_numeric(df["low"], errors="coerce"),
            "close": pd.to_numeric(df["close"], errors="coerce"),
            "volume": pd.to_numeric(df["volume"], errors="coerce"),
        }
    )
    out = (
        out.dropna(subset=["open", "high", "low", "close"])
        .drop_duplicates(subset=["timestamp"])
        .sort_values("timestamp")
        .reset_index(drop=True)
    )
    return out


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Download market OHLCV to CSV for Phase-1 backtest")
    p.add_argument(
        "--symbol",
        default="BTCUSDT",
        help="Crypto (BTCUSDT) or index (NAS100 / US500 / US30)",
    )
    p.add_argument("--timeframe", default="1h", choices=sorted(TIMEFRAME_MS), help="Candle interval")
    p.add_argument("--days", type=int, default=365, help="Lookback window in days")
    p.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output CSV path (default: data/{symbol}_{timeframe}.csv)",
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()
    symbol = canonical_symbol(args.symbol)
    days = int(args.days)
    if is_index_symbol(symbol):
        days = min(days, YAHOO_MAX_DAYS)
    out = args.out or Path("data") / f"{symbol.lower()}_{args.timeframe}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    print(
        f"Downloading {symbol} {args.timeframe} "
        f"from {start.date()} to {end.date()} ..."
    )

    rows = fetch_klines(
        symbol,
        args.timeframe,
        int(start.timestamp() * 1000),
        int(end.timestamp() * 1000),
    )
    df = klines_to_df(rows)
    df.to_csv(out, index=False)

    print(f"Saved {len(df)} bars -> {out.resolve()}")
    print(f"Range: {df['timestamp'].iloc[0]} -> {df['timestamp'].iloc[-1]}")
    print(f"Last close: {df['close'].iloc[-1]:.2f}")


if __name__ == "__main__":
    main()
