"""Local usage tracking via SQLite — balance history + stats."""

import sqlite3
import os
from datetime import datetime, date, timedelta
from dataclasses import dataclass

DATA_DIR = os.path.join(os.path.expanduser("~"), ".deepseek-widget")


@dataclass
class BalanceSnapshot:
    label: str
    hours_ago: int
    balance: float | None
    currency: str
    change: float | None = None  # delta from now


@dataclass
class HistoryStats:
    snapshots: list[BalanceSnapshot]
    current_balance: float | None
    currency: str
    high_balance: float | None
    low_balance: float | None
    total_records: int
    timespan_hours: float | None
    hourly_burn: float
    daily_burn: float
    earliest_ts: str | None


@dataclass
class DaySummary:
    date: str       # "2026-05-26"
    label: str      # "Today", "Yesterday", "Mon 5/26"
    start_balance: float | None
    end_balance: float | None
    spend: float    # total downward movement that day


class UsageTracker:
    def __init__(self, db_path: str | None = None):
        if db_path is None:
            os.makedirs(DATA_DIR, exist_ok=True)
            db_path = os.path.join(DATA_DIR, "usage.db")
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS balance_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    balance REAL NOT NULL,
                    currency TEXT NOT NULL DEFAULT 'CNY'
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_bal_ts ON balance_log(timestamp)
            """)
            conn.commit()

    def record_balance(self, balance: float, currency: str = "CNY"):
        now = datetime.now().isoformat()
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO balance_log (timestamp, balance, currency) VALUES (?, ?, ?)",
                (now, balance, currency),
            )
            conn.commit()

    def get_daily_breakdown(self, days: int = 14) -> list[DaySummary]:
        """Per-day balance and spend for the last N days."""
        today = date.today()
        result = []

        with sqlite3.connect(self.db_path) as conn:
            for i in range(days):
                d = today - timedelta(days=i)
                day_str = d.isoformat()
                next_str = (d + timedelta(days=1)).isoformat()

                # First and last balance of the day
                first = conn.execute(
                    "SELECT balance FROM balance_log WHERE timestamp >= ? AND timestamp < ? ORDER BY timestamp ASC LIMIT 1",
                    (day_str, next_str),
                ).fetchone()

                last = conn.execute(
                    "SELECT balance FROM balance_log WHERE timestamp >= ? AND timestamp < ? ORDER BY timestamp DESC LIMIT 1",
                    (day_str, next_str),
                ).fetchone()

                if not first and not last:
                    continue  # no data for this day

                # Compute spend for the day
                rows = conn.execute(
                    "SELECT balance FROM balance_log WHERE timestamp >= ? AND timestamp < ? ORDER BY timestamp ASC",
                    (day_str, next_str),
                ).fetchall()

                spend = 0.0
                if len(rows) >= 2:
                    prev = rows[0][0]
                    for (bal,) in rows[1:]:
                        if bal < prev:
                            spend += prev - bal
                        prev = bal

                # Label
                if i == 0:
                    label = "Today"
                elif i == 1:
                    label = "Yesterday"
                else:
                    label = d.strftime("%a %m/%d")

                result.append(DaySummary(
                    date=day_str,
                    label=label,
                    start_balance=round(first[0], 4) if first else None,
                    end_balance=round(last[0], 4) if last else None,
                    spend=round(spend, 4),
                ))

        return result

    def get_stats(self) -> HistoryStats:
        now = datetime.now()

        with sqlite3.connect(self.db_path) as conn:
            # All data
            rows = conn.execute(
                "SELECT balance, currency, timestamp FROM balance_log ORDER BY timestamp ASC"
            ).fetchall()

            if not rows:
                return HistoryStats(
                    snapshots=[], current_balance=None, currency="USD",
                    high_balance=None, low_balance=None, total_records=0,
                    timespan_hours=None, hourly_burn=0.0, daily_burn=0.0,
                    earliest_ts=None,
                )

            currency = rows[-1][1]
            current = rows[-1][0]
            high = max(r[0] for r in rows)
            low = min(r[0] for r in rows)
            first_ts = datetime.fromisoformat(rows[0][2])
            last_ts = datetime.fromisoformat(rows[-1][2])
            span_hours = max(0.01, (last_ts - first_ts).total_seconds() / 3600)

            # Cumulative spend (sum of negative deltas)
            total_spend = 0.0
            prev = rows[0][0]
            for bal, _, _ in rows[1:]:
                if bal < prev:
                    total_spend += prev - bal
                prev = bal
            hourly_burn = round(total_spend / span_hours, 6)
            daily_burn = round(hourly_burn * 24, 4)

            # Snapshots at key timepoints — find closest record to each target
            checkpoints = [
                ("Now", 0),
                ("30m ago", 0.5),
                ("1h ago", 1),
                ("2h ago", 2),
                ("4h ago", 4),
                ("8h ago", 8),
                ("24h ago", 24),
                ("3d ago", 72),
                ("7d ago", 168),
            ]

            snapshots = []
            for label, hours in checkpoints:
                target = now - timedelta(hours=hours)
                # Find record closest to target time (at or before target)
                row = conn.execute(
                    """SELECT balance FROM balance_log
                       WHERE timestamp <= ?
                       ORDER BY timestamp DESC LIMIT 1""",
                    (target.isoformat(),),
                ).fetchone()
                bal = round(row[0], 4) if row else None
                chg = round(current - bal, 4) if (bal is not None and hours > 0) else None
                snapshots.append(BalanceSnapshot(
                    label=label, hours_ago=hours,
                    balance=bal, currency=currency, change=chg,
                ))

        return HistoryStats(
            snapshots=snapshots,
            current_balance=round(current, 4),
            currency=currency,
            high_balance=round(high, 4),
            low_balance=round(low, 4),
            total_records=len(rows),
            timespan_hours=round(span_hours, 1),
            hourly_burn=hourly_burn,
            daily_burn=daily_burn,
            earliest_ts=rows[0][2],
        )
