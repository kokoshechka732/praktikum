"""Г4. Удержание помесячной подписки Lite.

Чтобы не занижать удержание из-за свежих пользователей, у которых ещё не было
времени продлиться, для каждого горизонта берутся только те, кто начал
подписку достаточно давно (не позже, чем за (k-1) месяц до выгрузки).
"""

from __future__ import annotations

import datetime as dt

from .stats import share

MONTHLY = "datediff('day', created_at, expired_time::TIMESTAMP) BETWEEN 20 AND 40"
CUTOFF = dt.date(2026, 9, 29)


def _users(ds, product: int) -> list[dict]:
    return ds.q(f"""
        SELECT user_id, count(*) AS months, min(created_at) AS first_start
        FROM subscribe
        WHERE product_id = {product} AND {MONTHLY}
        GROUP BY 1
    """)


def _as_date(value) -> dt.date:
    return value.date() if hasattr(value, "date") else value


def _matured(users: list[dict], k: int) -> dict:
    """Доля дошедших до k-го оплаченного месяца среди тех, у кого было время."""
    limit = CUTOFF - dt.timedelta(days=30 * (k - 1) + 5)
    eligible = [u for u in users if _as_date(u["first_start"]) <= limit]
    reached = sum(1 for u in eligible if int(u["months"]) >= k)
    return share(reached, len(eligible))


def _distribution(users: list[dict]) -> list[dict]:
    counts: dict[int, int] = {}
    for u in users:
        counts[int(u["months"])] = counts.get(int(u["months"]), 0) + 1
    return [{"months": m, "users": counts[m]} for m in sorted(counts)]


def run(ds) -> dict:
    users = _users(ds, 5)
    dist = _distribution(users)
    total = len(users)

    retention = {f"m{k}": _matured(users, k) for k in (2, 3, 4, 5, 6, 12)}

    renewals = []
    for k in (1, 2, 3, 4, 5):
        limit = CUTOFF - dt.timedelta(days=30 * k + 5)
        base = [u for u in users
                if _as_date(u["first_start"]) <= limit and int(u["months"]) >= k]
        nxt = sum(1 for u in base if int(u["months"]) >= k + 1)
        renewals.append({
            "from_month": k, "to_month": k + 1,
            "base": len(base), "renewed": nxt,
            "rate": share(nxt, len(base)),
        })

    # Для 2-го месяца сравниваем тарифы на одной и той же зрелой когорте.
    plans = []
    for pid, name in ((2, "Silver"), (3, "Gold"), (5, "Lite")):
        u = users if pid == 5 else _users(ds, pid)
        plans.append({
            "product_id": pid, "name": name, "users": len(u),
            "retention_m2": _matured(u, 2),
        })

    # Медиана числа оплаченных месяцев по распределению.
    target = total / 2
    acc = 0
    median = 1
    for r in dist:
        acc += r["users"]
        if acc >= target:
            median = r["months"]
            break

    return {
        "lite": {
            "users": total,
            "median_months": median,
            "distribution": dist,
            "retention_matured": retention,
            "renewal_by_month": renewals,
        },
        "plans": plans,
        "rule": "для горизонта k берутся пользователи с первым платежом не позже "
                f"{CUTOFF.isoformat()} минус (k-1) месяц",
    }
