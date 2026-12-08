"""Seed ~200 fake bookings with a fixed seed so every run gives the same data.

Run from api/:  python scripts/seed_bookings.py  [--count 200] [--dry-run]

All names come from Faker and are invented. Booking ids look like B100..B299 so
golden cases can reference them (e.g. B102).
"""

import argparse
import random
import sys
from datetime import date, timedelta
from pathlib import Path

from faker import Faker

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # so `app` imports from api/
from app.db import close_pool, connection  # noqa: E402

SEED = 42
STATUSES = ["confirmed"] * 8 + ["used", "cancelled", "refunded"]
TICKET_PRICES = [8900, 10900, 12900, 15900, 21900]  # cents


def generate(count: int = 200) -> list[dict]:
    rng = random.Random(SEED)
    fake = Faker()
    Faker.seed(SEED)
    start = date(2026, 6, 1)
    rows = []
    for i in range(count):
        party = rng.randint(1, 5)
        rows.append(
            {
                "id": f"B{100 + i}",
                "guest_name": fake.name(),
                "visit_date": start + timedelta(days=rng.randint(0, 200)),
                "amount_cents": party * rng.choice(TICKET_PRICES),
                "status": rng.choice(STATUSES),
            }
        )
    return rows


def insert(rows: list[dict]) -> int:
    """Insert rows; existing ids are skipped, so running twice changes nothing.
    Returns the number of new rows."""
    sql = """
        INSERT INTO bookings (id, guest_name, visit_date, amount_cents, status)
        VALUES (%(id)s, %(guest_name)s, %(visit_date)s, %(amount_cents)s, %(status)s)
        ON CONFLICT (id) DO NOTHING
    """
    with connection() as conn:
        with conn.cursor() as cur:
            before = cur.execute("SELECT count(*) AS n FROM bookings").fetchone()["n"]
            cur.executemany(sql, rows)
            after = cur.execute("SELECT count(*) AS n FROM bookings").fetchone()["n"]
    return after - before


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=200)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    data = generate(a.count)
    if a.dry_run:
        for r in data:
            print(r)
    else:
        print(f"inserted {insert(data)} new bookings ({len(data)} generated)")
    close_pool()
