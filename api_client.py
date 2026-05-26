"""DeepSeek API client — balance + usage endpoints."""

import requests
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

API_BASE = "https://api.deepseek.com"


@dataclass
class BalanceInfo:
    is_available: bool
    currency: str
    total_balance: float
    granted_balance: float
    topped_up_balance: float


@dataclass
class UsagePoint:
    timestamp: str   # "2026-05-26" or "2026-05-26T14:00"
    tokens: int
    cost: float


@dataclass
class UsageInfo:
    tokens_today: int = 0
    tokens_this_week: int = 0
    tokens_this_month: int = 0
    cost_today: float = 0.0
    cost_this_week: float = 0.0
    cost_this_month: float = 0.0
    hourly: list[UsagePoint] = field(default_factory=list)
    daily: list[UsagePoint] = field(default_factory=list)
    source: str = ""


class DeepSeekClient:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        })

    # ── balance ────────────────────────────────────────────────────

    def get_balance(self) -> BalanceInfo:
        resp = self.session.get(f"{API_BASE}/user/balance", timeout=15)
        resp.raise_for_status()
        data = resp.json()
        info = data["balance_infos"][0]
        return BalanceInfo(
            is_available=data["is_available"],
            currency=info["currency"],
            total_balance=float(info["total_balance"]),
            granted_balance=float(info["granted_balance"]),
            topped_up_balance=float(info["topped_up_balance"]),
        )

    # ── usage (try undocumented /v1/usage endpoint) ─────────────────

    def get_usage(self, start_date: str, end_date: str) -> Optional[UsageInfo]:
        """Try /v1/usage with date-range params. Returns None if not available."""
        candidates = [
            f"{API_BASE}/v1/usage?start_date={start_date}&end_date={end_date}",
            f"{API_BASE}/usage?start_date={start_date}&end_date={end_date}",
            f"{API_BASE}/billing/usage?start={start_date}&end={end_date}",
        ]
        for url in candidates:
            try:
                resp = self.session.get(url, timeout=15)
                if resp.status_code == 200:
                    info = self._parse_usage(resp.json())
                    if info:
                        info.source = url
                        return info
            except Exception:
                continue
        return None

    def fetch_all_usage(self) -> Optional[UsageInfo]:
        """Fetch month-to-date usage (includes daily breakdown if API provides it)."""
        now = datetime.now()
        start = now.strftime("%Y-%m-01")
        end = now.strftime("%Y-%m-%d")
        return self.get_usage(start, end)

    def _parse_usage(self, data) -> Optional[UsageInfo]:
        info = UsageInfo()

        if not isinstance(data, dict):
            return None

        rows = data.get("data") or data.get("usage") or data.get("items") or data.get("records") or []

        today_str = datetime.now().strftime("%Y-%m-%d")
        week_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")

        if isinstance(rows, list) and rows:
            for row in rows:
                ts = str(row.get("date") or row.get("time") or row.get("timestamp") or "")
                tokens = _dig_int(row, "tokens", "total_tokens", "billed_tokens")
                cost = _dig_float(row, "cost", "cost_in_cents")
                if tokens is None:
                    tokens = _dig_int(row, "usage", "count") or 0
                if cost is None:
                    cost = _dig_float(row, "amount", "charge") or 0.0

                pt = UsagePoint(timestamp=ts, tokens=tokens, cost=cost)

                # Daily vs hourly by timestamp length
                if len(ts) > 10:
                    info.hourly.append(pt)
                else:
                    info.daily.append(pt)

                if ts.startswith(today_str):
                    info.tokens_today += tokens
                    info.cost_today += cost
                if ts >= week_ago:
                    info.tokens_this_week += tokens
                    info.cost_this_week += cost
                info.tokens_this_month += tokens
                info.cost_this_month += cost

        else:
            # Flat response: top-level aggregate fields
            info.tokens_today = _dig_int(data, "today_tokens", "daily_tokens", "tokens_today") or 0
            info.tokens_this_month = _dig_int(data, "monthly_tokens", "month_tokens", "tokens_month", "total_tokens") or 0
            info.cost_today = _dig_float(data, "today_cost", "daily_cost", "cost_today") or 0.0
            info.cost_this_month = _dig_float(data, "monthly_cost", "month_cost", "cost_month", "total_cost") or 0.0

        if any([info.tokens_today, info.tokens_this_week, info.tokens_this_month]):
            return info
        return None


# ── helpers ────────────────────────────────────────────────────────

def tokens_to_cost(tokens: int, blended_rate_per_m: float = 4.0) -> float:
    """Estimate cost from token count using a blended ¥/M rate.
    DeepSeek V3: ¥2/M input, ¥8/M output. Blended ~¥4/M."""
    return tokens / 1_000_000 * blended_rate_per_m


def cost_to_tokens(cost: float, blended_rate_per_m: float = 4.0) -> int:
    """Estimate tokens from cost."""
    if cost <= 0:
        return 0
    return int(cost / blended_rate_per_m * 1_000_000)


def _dig_int(data: dict, *keys: str) -> int | None:
    for k in keys:
        v = data.get(k)
        if v is not None:
            try:
                return int(v)
            except (TypeError, ValueError):
                pass
    return None


def _dig_float(data: dict, *keys: str) -> float | None:
    for k in keys:
        v = data.get(k)
        if v is not None:
            try:
                return float(v)
            except (TypeError, ValueError):
                pass
    return None
