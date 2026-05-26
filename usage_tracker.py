"""Local usage tracking via SQLite — balance history + token estimates."""

import sqlite3
import os
from datetime import datetime, date, timedelta
from dataclasses import dataclass

DATA_DIR = os.path.join(os.path.expanduser("~"), ".deepseek-widget")

# Blended rate for estimating tokens from cost.
# DeepSeek V3: ¥2/M input, ¥8/M output → blended ~¥4/M.
# For USD accounts: $0.27/M input, $1.10/M output → blended ~$0.55/M.
BLENDED_RATES = {"CNY": 4.0, "USD": 0.55}  # per million tokens


@dataclass
class SpendSummary:
    balance: float
    currency: str
    spend_today: float
    spend_week: float
    spend_month: float
    tokens_today: int
    tokens_week: int
    tokens_month: int
    last_updated: str | None = None


@dataclass
class HourlyPoint:
    hour: int  # 0-23
    tokens: int
    cost: float


class UsageTracker:
    def __init__(self, db_path: str | None = None):
        if db_path is None:
            os.makedirs(DATA_DIR, exist_ok=True)
            db_path = os.path.join(DATA_DIR, "usage.db")
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS balance_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    balance REAL NOT NULL,
                    currency TEXT NOT NULL DEFAULT 'CNY'
                );
                CREATE INDEX IF NOT EXISTS idx_bal_ts ON balance_log(timestamp);

                CREATE TABLE IF NOT EXISTS token_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    tokens INTEGER NOT NULL,
                    cost REAL NOT NULL DEFAULT 0.0,
                    source TEXT NOT NULL DEFAULT 'tracker'
                );
                CREATE INDEX IF NOT EXISTS idx_tok_ts ON token_log(timestamp);
            """)
            conn.commit()

    # ── balance tracking ───────────────────────────────────────────

    def record_balance(self, balance: float, currency: str = "CNY"):
        """Record a balance snapshot and, if balance dropped, record estimated tokens."""
        now = datetime.now().isoformat()

        with sqlite3.connect(self.db_path) as conn:
            # Get previous balance to compute delta
            prev = conn.execute(
                "SELECT balance FROM balance_log ORDER BY timestamp DESC LIMIT 1"
            ).fetchone()
            prev_balance = prev[0] if prev else balance

            conn.execute(
                "INSERT INTO balance_log (timestamp, balance, currency) VALUES (?, ?, ?)",
                (now, balance, currency),
            )

            # If balance dropped, estimate tokens spent since last record
            delta = round(prev_balance - balance, 8)
            if delta > 0:
                rate = BLENDED_RATES.get(currency, 4.0)
                est_tokens = int(delta / rate * 1_000_000)
                conn.execute(
                    "INSERT INTO token_log (timestamp, tokens, cost, source) VALUES (?, ?, ?, ?)",
                    (now, est_tokens, delta, "tracker"),
                )

            conn.commit()

    # ── queries ────────────────────────────────────────────────────

    def get_hourly_tokens(self) -> list[HourlyPoint]:
        """Last 24 hours of estimated token usage, bucketed by hour."""
        now = datetime.now()
        since = (now - timedelta(hours=24)).isoformat()

        buckets: dict[int, list[int, float]] = {}
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT timestamp, tokens, cost FROM token_log WHERE timestamp >= ? ORDER BY timestamp",
                (since,),
            ).fetchall()

        for ts, tokens, cost in rows:
            try:
                dt = datetime.fromisoformat(ts)
            except ValueError:
                continue
            h = dt.hour
            if h not in buckets:
                buckets[h] = [0, 0.0]
            buckets[h][0] += tokens
            buckets[h][1] += cost

        return [
            HourlyPoint(hour=h,
                        tokens=buckets[h][0] if h in buckets else 0,
                        cost=buckets[h][1] if h in buckets else 0.0)
            for h in range(24)
        ]

    def get_summary(self, current_balance: float, currency: str = "CNY") -> SpendSummary:
        today_str = date.today().isoformat()
        week_ago = (date.today() - timedelta(days=7)).isoformat()
        month_start = f"{date.today().strftime('%Y-%m')}-01"

        with sqlite3.connect(self.db_path) as conn:
            spend_today = self._cumulative_spend(conn, today_str, current_balance)
            spend_week = self._cumulative_spend(conn, week_ago, current_balance)
            spend_month = self._cumulative_spend(conn, month_start, current_balance)

            tok_today = self._sum_tokens_since(conn, today_str)
            tok_week = self._sum_tokens_since(conn, week_ago)
            tok_month = self._sum_tokens_since(conn, month_start)

            last = conn.execute(
                "SELECT timestamp FROM balance_log ORDER BY timestamp DESC LIMIT 1"
            ).fetchone()

        rate = BLENDED_RATES.get(currency, 4.0)
        if tok_today == 0 and spend_today > 0:
            tok_today = int(spend_today / rate * 1_000_000)
        if tok_week == 0 and spend_week > 0:
            tok_week = int(spend_week / rate * 1_000_000)
        if tok_month == 0 and spend_month > 0:
            tok_month = int(spend_month / rate * 1_000_000)

        return SpendSummary(
            balance=current_balance,
            currency=currency,
            spend_today=round(spend_today, 4),
            spend_week=round(spend_week, 4),
            spend_month=round(spend_month, 4),
            tokens_today=tok_today,
            tokens_week=tok_week,
            tokens_month=tok_month,
            last_updated=last[0] if last else None,
        )

    def _cumulative_spend(self, conn, since: str, current_balance: float) -> float:
        """Sum all balance drops in the period. Handles top-ups correctly by
        tracking consecutive balance decreases — a balance increase is a top-up
        and does NOT subtract from prior spend."""
        rows = conn.execute(
            "SELECT balance FROM balance_log WHERE timestamp >= ? ORDER BY timestamp ASC",
            (since,),
        ).fetchall()

        if not rows:
            # No records in period — check if there's a record just before
            prev = conn.execute(
                "SELECT balance FROM balance_log WHERE timestamp < ? ORDER BY timestamp DESC LIMIT 1",
                (since,),
            ).fetchone()
            if prev:
                return max(0, round(prev[0] - current_balance, 4))
            return 0.0

        spend = 0.0
        prev = rows[0][0]
        for (bal,) in rows[1:]:
            if bal < prev:
                spend += prev - bal
            prev = bal  # if bal > prev, user topped up — reset baseline

        # Include delta from last record to current balance
        if current_balance < prev:
            spend += prev - current_balance

        return round(spend, 4)

    def _sum_tokens_since(self, conn, since: str) -> int:
        row = conn.execute(
            "SELECT COALESCE(SUM(tokens), 0) FROM token_log WHERE timestamp >= ?",
            (since,),
        ).fetchone()
        return row[0] if row else 0
