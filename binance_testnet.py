"""
Binance USD-M Futures *Testnet* client — hard-locked to testnet hosts.

Never points at mainnet. Requires API key/secret from the Futures Testnet site:
https://testnet.binancefuture.com/
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlencode

import requests

# Hard lock — do not make this configurable to mainnet.
TESTNET_REST = "https://testnet.binancefuture.com"
FORBIDDEN_HOST_FRAGMENTS = (
    "fapi.binance.com",
    "api.binance.com",
    "binance.com/fapi",
)


@dataclass(frozen=True)
class TestnetCredentials:
    api_key: str
    api_secret: str

    @staticmethod
    def from_env() -> Optional["TestnetCredentials"]:
        key = (os.getenv("BINANCE_TESTNET_API_KEY") or "").strip()
        secret = (os.getenv("BINANCE_TESTNET_API_SECRET") or "").strip()
        if not key or not secret:
            return None
        return TestnetCredentials(api_key=key, api_secret=secret)


def testnet_orders_enabled() -> bool:
    """Explicit opt-in; keys alone are not enough."""
    flag = (os.getenv("ENABLE_TESTNET_ORDERS") or "").strip().lower()
    return flag in {"1", "true", "yes", "on"}


def _assert_testnet_url(url: str) -> None:
    low = url.lower()
    if TESTNET_REST not in low:
        raise RuntimeError(f"Refusing non-testnet URL: {url}")
    for frag in FORBIDDEN_HOST_FRAGMENTS:
        if frag in low and "testnet" not in low:
            raise RuntimeError(f"Refusing mainnet host fragment: {frag}")


class BinanceFuturesTestnet:
    def __init__(self, creds: TestnetCredentials, *, base_url: str = TESTNET_REST):
        _assert_testnet_url(base_url)
        self.base_url = base_url.rstrip("/")
        self.creds = creds
        self.session = requests.Session()
        self.session.headers.update({"X-MBX-APIKEY": creds.api_key})

    def _sign(self, params: dict[str, Any]) -> dict[str, Any]:
        payload = dict(params)
        payload["timestamp"] = int(time.time() * 1000)
        query = urlencode(payload, doseq=True)
        sig = hmac.new(
            self.creds.api_secret.encode("utf-8"),
            query.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        payload["signature"] = sig
        return payload

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        signed: bool = False,
    ) -> Any:
        url = f"{self.base_url}{path}"
        _assert_testnet_url(url)
        params = dict(params or {})
        if signed:
            params = self._sign(params)
        resp = self.session.request(method.upper(), url, params=params, timeout=30)
        if resp.status_code >= 400:
            raise RuntimeError(
                f"Testnet API {method} {path} -> {resp.status_code}: {resp.text[:500]}"
            )
        if not resp.text:
            return {}
        return resp.json()

    def ping(self) -> bool:
        self._request("GET", "/fapi/v1/ping")
        return True

    def exchange_info(self, symbol: str | None = None) -> dict:
        params = {"symbol": symbol.upper()} if symbol else {}
        data = self._request("GET", "/fapi/v1/exchangeInfo", params=params)
        return data if isinstance(data, dict) else {}

    def account(self) -> dict:
        data = self._request("GET", "/fapi/v2/account", signed=True)
        return data if isinstance(data, dict) else {}

    def balance_usdt(self) -> float:
        acct = self.account()
        for asset in acct.get("assets") or []:
            if str(asset.get("asset", "")).upper() == "USDT":
                # prefer availableBalance, fallback walletBalance
                for key in ("availableBalance", "walletBalance", "marginBalance"):
                    if asset.get(key) is not None:
                        return float(asset[key])
        return 0.0

    def position_risk(self, symbol: str) -> dict:
        rows = self._request(
            "GET",
            "/fapi/v2/positionRisk",
            params={"symbol": symbol.upper()},
            signed=True,
        )
        if isinstance(rows, list) and rows:
            return rows[0]
        return {}

    def symbol_filters(self, symbol: str) -> dict[str, Any]:
        info = self.exchange_info(symbol)
        symbols = info.get("symbols") or []
        if not symbols:
            raise RuntimeError(f"No exchangeInfo for {symbol}")
        sym = symbols[0]
        out: dict[str, Any] = {"quantityPrecision": sym.get("quantityPrecision", 3)}
        for f in sym.get("filters") or []:
            out[f.get("filterType")] = f
        return out

    @staticmethod
    def round_step(value: float, step: float) -> float:
        if step <= 0:
            return value
        precision = max(0, len(str(step).rstrip("0").split(".")[-1]) if "." in str(step) else 0)
        floored = (int(value / step)) * step
        return float(f"{floored:.{precision}f}")

    def qty_for_risk(
        self,
        *,
        symbol: str,
        entry: float,
        stop: float,
        equity: float,
        risk_pct: float = 0.01,
    ) -> float:
        filters = self.symbol_filters(symbol)
        lot = filters.get("LOT_SIZE") or filters.get("MARKET_LOT_SIZE") or {}
        step = float(lot.get("stepSize") or 0.001)
        min_qty = float(lot.get("minQty") or step)
        risk_amount = equity * risk_pct
        dist = abs(entry - stop)
        if dist <= 0 or equity <= 0:
            return 0.0
        raw = risk_amount / dist
        qty = self.round_step(raw, step)
        if qty < min_qty:
            return 0.0
        return qty

    def set_leverage(self, symbol: str, leverage: int = 1) -> dict:
        return self._request(
            "POST",
            "/fapi/v1/leverage",
            params={"symbol": symbol.upper(), "leverage": int(leverage)},
            signed=True,
        )

    def place_market(
        self,
        *,
        symbol: str,
        side: str,
        quantity: float,
        reduce_only: bool = False,
        client_order_id: str | None = None,
    ) -> dict:
        params: dict[str, Any] = {
            "symbol": symbol.upper(),
            "side": side.upper(),  # BUY / SELL
            "type": "MARKET",
            "quantity": quantity,
        }
        if reduce_only:
            params["reduceOnly"] = "true"
        if client_order_id:
            params["newClientOrderId"] = client_order_id[:36]
        data = self._request("POST", "/fapi/v1/order", params=params, signed=True)
        return data if isinstance(data, dict) else {"raw": data}

    def place_stop_market(
        self,
        *,
        symbol: str,
        side: str,
        stop_price: float,
        quantity: float,
        reduce_only: bool = True,
        client_order_id: str | None = None,
    ) -> dict:
        params: dict[str, Any] = {
            "symbol": symbol.upper(),
            "side": side.upper(),
            "type": "STOP_MARKET",
            "stopPrice": stop_price,
            "quantity": quantity,
            "reduceOnly": "true" if reduce_only else "false",
            "workingType": "MARK_PRICE",
        }
        if client_order_id:
            params["newClientOrderId"] = client_order_id[:36]
        data = self._request("POST", "/fapi/v1/order", params=params, signed=True)
        return data if isinstance(data, dict) else {"raw": data}

    def place_take_profit_market(
        self,
        *,
        symbol: str,
        side: str,
        stop_price: float,
        quantity: float,
        reduce_only: bool = True,
        client_order_id: str | None = None,
    ) -> dict:
        params: dict[str, Any] = {
            "symbol": symbol.upper(),
            "side": side.upper(),
            "type": "TAKE_PROFIT_MARKET",
            "stopPrice": stop_price,
            "quantity": quantity,
            "reduceOnly": "true" if reduce_only else "false",
            "workingType": "MARK_PRICE",
        }
        if client_order_id:
            params["newClientOrderId"] = client_order_id[:36]
        data = self._request("POST", "/fapi/v1/order", params=params, signed=True)
        return data if isinstance(data, dict) else {"raw": data}


def public_status() -> dict:
    """Safe status blob for UI — never includes secrets."""
    creds = TestnetCredentials.from_env()
    enabled = testnet_orders_enabled()
    out = {
        "network": "binance_futures_testnet",
        "base_url": TESTNET_REST,
        "credentials_present": bool(creds),
        "orders_enabled": bool(creds) and enabled,
        "note_fa": (
            "سفارش فقط روی Futures Testnet و با ENABLE_TESTNET_ORDERS=1"
            if enabled
            else "کلید Testnet یا فلگ ENABLE_TESTNET_ORDERS هنوز فعال نیست"
        ),
    }
    if not creds:
        return out
    try:
        client = BinanceFuturesTestnet(creds)
        client.ping()
        bal = client.balance_usdt()
        out["reachable"] = True
        out["usdt_balance"] = round(bal, 2)
    except Exception as exc:  # noqa: BLE001
        out["reachable"] = False
        out["error"] = str(exc)[:200]
    return out
