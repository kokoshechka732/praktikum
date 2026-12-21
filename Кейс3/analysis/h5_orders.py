"""Г5. Заказы без транзакции: платёж не создаётся."""

from __future__ import annotations

from .stats import share


def run(ds) -> dict:
    totals = ds.one("""
        WITH tx AS (SELECT DISTINCT order_id FROM transactions),
             o AS (
                 SELECT o.*, CASE WHEN tx.order_id IS NULL THEN 1 ELSE 0 END AS no_tx
                 FROM orders o LEFT JOIN tx ON tx.order_id = o.id
             )
        SELECT
            count(*) AS orders,
            sum(no_tx) AS no_tx,
            sum(no_tx) FILTER (WHERE status = 'pending') AS no_tx_pending,
            sum(no_tx) FILTER (WHERE status = 'paid') AS no_tx_paid,
            sum(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending,
            sum(CASE WHEN status = 'paid' THEN 1 ELSE 0 END) AS paid,
            round(sum(amount) FILTER (WHERE no_tx = 1 AND status = 'pending'), 1) AS no_tx_pending_amount,
            round(avg(amount) FILTER (WHERE no_tx = 1 AND status = 'pending'), 1) AS no_tx_pending_avg
        FROM o
    """)

    by_month = ds.q("""
        WITH tx AS (SELECT DISTINCT order_id FROM transactions),
             o AS (
                 SELECT o.*, CASE WHEN tx.order_id IS NULL THEN 1 ELSE 0 END AS no_tx
                 FROM orders o LEFT JOIN tx ON tx.order_id = o.id
             )
        SELECT strftime(created_at, '%Y-%m') AS month,
               count(*) AS orders,
               sum(no_tx) AS no_tx,
               sum(no_tx) FILTER (WHERE status = 'pending') AS no_tx_pending,
               sum(CASE WHEN status = 'paid' THEN 1 ELSE 0 END) AS paid,
               sum(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed,
               sum(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending
        FROM o
        GROUP BY 1 ORDER BY 1
    """)
    for r in by_month:
        r["no_tx_share"] = share(int(r["no_tx"]), int(r["orders"]))

    by_product = ds.q("""
        WITH tx AS (SELECT DISTINCT order_id FROM transactions)
        SELECT o.product_id,
               count(*) AS orders,
               count(*) FILTER (WHERE o.trial) AS trials,
               round(sum(o.amount), 1) AS amount
        FROM orders o
        LEFT JOIN tx ON tx.order_id = o.id
        WHERE tx.order_id IS NULL AND o.status = 'pending'
        GROUP BY 1 ORDER BY 2 DESC
    """)

    lifetime = ds.one("""
        WITH tx AS (SELECT DISTINCT order_id FROM transactions)
        SELECT count(*) AS n,
               round(avg(datediff('second', o.created_at, o.updated_at)), 1) AS avg_seconds,
               median(datediff('second', o.created_at, o.updated_at)) AS median_seconds,
               sum(CASE WHEN datediff('second', o.created_at, o.updated_at) <= 60 THEN 1 ELSE 0 END) AS within_minute
        FROM orders o
        LEFT JOIN tx ON tx.order_id = o.id
        WHERE tx.order_id IS NULL AND o.status = 'pending'
    """)

    pending_with_tx = ds.one("""
        SELECT count(*) AS n
        FROM orders o
        WHERE o.status = 'pending'
          AND EXISTS (SELECT 1 FROM transactions t WHERE t.order_id = o.id)
    """)

    prepay = ds.one("""
        WITH tx AS (SELECT DISTINCT order_id FROM transactions)
        SELECT
            count(*) FILTER (WHERE o.pre_payment) AS prepay,
            count(*) FILTER (WHERE NOT coalesce(o.pre_payment, false)) AS regular,
            count(*) FILTER (WHERE o.trial) AS trial
        FROM orders o
        LEFT JOIN tx ON tx.order_id = o.id
        WHERE o.status = 'pending' AND tx.order_id IS NULL
    """)

    orphan_users = ds.one("""
        WITH tx AS (SELECT DISTINCT order_id FROM transactions),
             orph AS (
                 SELECT o.user_id
                 FROM orders o LEFT JOIN tx ON tx.order_id = o.id
                 WHERE o.status = 'pending' AND tx.order_id IS NULL
             ),
             paid AS (SELECT DISTINCT user_id FROM orders WHERE status = 'paid')
        SELECT count(DISTINCT orph.user_id) AS users,
               count(DISTINCT paid.user_id) AS with_paid
        FROM orph LEFT JOIN paid ON paid.user_id = orph.user_id
    """)

    orphan_timing = ds.one("""
        WITH tx AS (SELECT DISTINCT order_id FROM transactions),
             orph AS (
                 SELECT o.user_id, o.created_at
                 FROM orders o LEFT JOIN tx ON tx.order_id = o.id
                 WHERE o.status = 'pending' AND tx.order_id IS NULL
             ),
             po AS (SELECT user_id, created_at FROM orders WHERE status = 'paid')
        SELECT count(DISTINCT orph.user_id) AS users,
               count(DISTINCT CASE WHEN po.created_at < orph.created_at THEN orph.user_id END) AS paid_before,
               count(DISTINCT CASE WHEN po.created_at > orph.created_at THEN orph.user_id END) AS paid_after
        FROM orph LEFT JOIN po ON po.user_id = orph.user_id
    """)

    paid_no_tx = ds.one("""
        WITH tx AS (SELECT DISTINCT order_id FROM transactions)
        SELECT count(*) AS n,
               count(*) FILTER (WHERE o.period_id IS NULL) AS no_period
        FROM orders o
        LEFT JOIN tx ON tx.order_id = o.id
        WHERE tx.order_id IS NULL AND o.status = 'paid'
    """)

    baseline = ds.one("""
        SELECT count(*) AS n,
               count(*) FILTER (WHERE status = 'paid') AS paid
        FROM orders
        WHERE period_id = 1
          AND NOT trial
          AND id IN (SELECT order_id FROM transactions)
    """)

    no_tx_pending = int(totals["no_tx_pending"])
    amount = float(totals["no_tx_pending_amount"] or 0)
    base_paid = int(baseline["paid"])
    base_n = int(baseline["n"])
    base_rate = base_paid / base_n if base_n else 0

    return {
        "totals": {
            "orders": int(totals["orders"]),
            "no_tx": int(totals["no_tx"]),
            "no_tx_share": share(int(totals["no_tx"]), int(totals["orders"])),
            "no_tx_pending": no_tx_pending,
            "no_tx_paid": int(totals["no_tx_paid"]),
            "pending": int(totals["pending"]),
            "pending_with_tx": int(pending_with_tx["n"]),
            "paid": int(totals["paid"]),
            "no_tx_pending_amount": amount,
            "no_tx_pending_avg": float(totals["no_tx_pending_avg"] or 0),
        },
        "by_month": by_month,
        "by_product": by_product,
        "lifetime": {
            "n": int(lifetime["n"]),
            "avg_seconds": float(lifetime["avg_seconds"] or 0),
            "median_seconds": float(lifetime["median_seconds"] or 0),
            "within_minute": share(int(lifetime["within_minute"]), int(lifetime["n"])),
        },
        "paid_no_tx": {
            "n": int(paid_no_tx["n"]),
            "no_period": int(paid_no_tx["no_period"]),
        },
        "pre_payment": {
            "true": int(prepay["prepay"]),
            "false": int(prepay["regular"]),
            "true_share": share(int(prepay["prepay"]), int(prepay["prepay"]) + int(prepay["regular"])),
            "trial": int(prepay["trial"]),
        },
        "users": {
            "with_orphans": int(orphan_users["users"]),
            "with_paid": int(orphan_users["with_paid"]),
            "with_paid_share": share(int(orphan_users["with_paid"]), int(orphan_users["users"])),
            "paid_before": int(orphan_timing["paid_before"]),
            "paid_after": int(orphan_timing["paid_after"]),
        },
        "baseline_monthly": {
            "n": base_n, "paid": base_paid, "paid_share": share(base_paid, base_n),
        },
        "potential": {
            "if_monthly_conversion": round(amount * base_rate, 0),
            "conversion_used": base_rate,
            "amount_at_risk": amount,
        },
    }
