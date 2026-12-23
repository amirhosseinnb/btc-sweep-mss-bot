"""
AJV market universe: crypto paper symbols + US index CFDs.

Canonical index tickers follow Pepperstone (the team's watchlist broker):
  NAS100 = US 100 Cash CFD   (Nasdaq-100)
  US500  = US 500 Index      (S&P 500)
  US30   = Dow Jones Industrial Average
"""

from __future__ import annotations

from pathlib import Path

CRYPTO_SYMBOLS: tuple[str, ...] = (
    "BTCUSDT",
    "ETHUSDT",
    "SOLUSDT",
    "BNBUSDT",
    "LINKUSDT",
)

INDEX_SYMBOLS: tuple[str, ...] = ("NAS100", "US500", "US30")

PAPER_SYMBOLS: tuple[str, ...] = CRYPTO_SYMBOLS + INDEX_SYMBOLS

# Public Yahoo Finance proxies (no broker API). Futures track the same
# cash indices Pepperstone lists as NAS100 / US500 / US30.
YAHOO_TICKERS: dict[str, str] = {
    "NAS100": "NQ=F",
    "US100": "NQ=F",
    "US500": "ES=F",
    "SPX500": "ES=F",
    "US30": "YM=F",
    "DJ30": "YM=F",
}

INDEX_ALIASES: dict[str, str] = {
    "NAS100": "NAS100",
    "US100": "NAS100",
    "NASDAQ": "NAS100",
    "NDX": "NAS100",
    "USTEC": "NAS100",
    "US500": "US500",
    "SPX500": "US500",
    "SPX": "US500",
    "SP500": "US500",
    "US30": "US30",
    "DJ30": "US30",
    "DJI": "US30",
    "DOW": "US30",
}

NAME_FA: dict[str, str] = {
    "BTC": "بیت‌کوین",
    "ETH": "اتریوم",
    "SOL": "سولانا",
    "BNB": "بایننس‌کوین",
    "LINK": "چین‌لینک",
    "NAS100": "نزدک ۱۰۰",
    "US100": "نزدک ۱۰۰",
    "US500": "اس‌اند‌پی ۵۰۰",
    "US30": "داوجونز",
}

BACKTEST_CSVS: tuple[Path, ...] = (
    Path("data/btcusdt_4h.csv"),
    Path("data/ethusdt_4h.csv"),
    Path("data/solusdt_4h.csv"),
    Path("data/nas100_4h.csv"),
    Path("data/us500_4h.csv"),
    Path("data/us30_4h.csv"),
)


def canonical_symbol(symbol: str) -> str:
    raw = (symbol or "").strip().upper().replace("/", "").replace("-", "")
    if raw in INDEX_ALIASES:
        return INDEX_ALIASES[raw]
    return raw


def is_index_symbol(symbol: str) -> bool:
    return canonical_symbol(symbol) in INDEX_SYMBOLS


def is_crypto_symbol(symbol: str) -> bool:
    s = canonical_symbol(symbol)
    return s in CRYPTO_SYMBOLS or s.endswith("USDT")


def yahoo_ticker(symbol: str) -> str | None:
    key = canonical_symbol(symbol)
    return YAHOO_TICKERS.get(key) or YAHOO_TICKERS.get((symbol or "").strip().upper())


def csv_stem(symbol: str, timeframe: str = "4h") -> str:
    return f"{canonical_symbol(symbol).lower()}_{timeframe}"


def csv_path(symbol: str, timeframe: str = "4h") -> Path:
    return Path("data") / f"{csv_stem(symbol, timeframe)}.csv"


def market_meta_from_csv(path: Path) -> dict[str, str]:
    stem = path.stem.lower()
    tf_suffix = ""
    for tf in ("_4h", "_1h", "_1d"):
        if stem.endswith(tf):
            stem = stem[: -len(tf)]
            tf_suffix = tf
            break
    if stem.endswith("usdt"):
        name = stem[: -len("usdt")].upper()
        symbol = name + "USDT"
    else:
        name = canonical_symbol(stem)
        symbol = name
    return {
        "symbol": symbol,
        "name": name,
        "name_fa": NAME_FA.get(name, name),
        "timeframe": tf_suffix.lstrip("_") or "4h",
    }
