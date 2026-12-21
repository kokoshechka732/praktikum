"""Г2. Длинные периоды и скидки: почему их почти не покупают."""

from __future__ import annotations

from .stats import share, ztest_props


def run(ds) -> dict:
    products = ds.q("""
        SELECT p.id, p.name, p.amount,
               count(d.id) AS discount_rows,
               string_agg(per.name || ' -' || d.discount_percent || '%', ', ' ORDER BY per.months) AS discounts
        FROM products p
        LEFT JOIN discounts d ON d.product_id = p.id
        LEFT JOIN periods per ON per.id = d.period_id
        GROUP BY 1, 2, 3
        ORDER BY p.id
    """)

    discounts = ds.q("""
        SELECT p.name AS product, per.name AS period, per.months, d.discount_percent
        FROM discounts d
        JOIN products p ON p.id = d.product_id
        JOIN periods per ON per.id = d.period_id
        ORDER BY p.id, per.months
    """)

    by_period = ds.q("""
        SELECT period_id,
               count(*) AS orders,
               count(*) FILTER (WHERE status = 'paid') AS paid,
               count(*) FILTER (WHERE status = 'failed') AS failed,
               count(*) FILTER (WHERE status = 'pending') AS pending,
               round(avg(amount), 1) AS avg_amount,
               round(sum(amount), 1) AS sum_amount,
               round(sum(amount) FILTER (WHERE status = 'paid'), 1) AS paid_amount
        FROM orders
        GROUP BY 1 ORDER BY 1
    """)

    by_product_period = ds.q("""
        SELECT product_id, period_id,
               count(*) AS orders,
               count(*) FILTER (WHERE status = 'paid') AS paid,
               round(avg(amount), 1) AS avg_amount
        FROM orders
        WHERE period_id IS NOT NULL
        GROUP BY 1, 2 ORDER BY 1, 2
    """)

    totals = ds.one("""
        SELECT count(*) AS orders,
               count(*) FILTER (WHERE period_id IS NULL) AS no_period,
               count(*) FILTER (WHERE period_id >= 2) AS long_orders,
               count(*) FILTER (WHERE period_id >= 2 AND status = 'paid') AS long_paid,
               count(*) FILTER (WHERE product_id = 5) AS lite_orders,
               count(*) FILTER (WHERE product_id = 5 AND period_id >= 2) AS lite_long,
               round(sum(amount) FILTER (WHERE status = 'paid'), 1) AS paid_amount,
               round(sum(amount) FILTER (WHERE status = 'paid' AND period_id >= 2), 1) AS long_paid_amount
        FROM orders
    """)

    sub_periods = ds.q("""
        SELECT product_id,
               CASE
                   WHEN d <= 10 THEN 'trial'
                   WHEN d BETWEEN 20 AND 40 THEN '1m'
                   WHEN d BETWEEN 150 AND 235 THEN '6m'
                   WHEN d BETWEEN 330 AND 400 THEN '12m'
                   WHEN d >= 600 THEN '24m'
                   ELSE 'other'
               END AS bucket,
               count(*) AS rows,
               count(DISTINCT user_id) AS users
        FROM (SELECT *, datediff('day', created_at, expired_time::TIMESTAMP) AS d FROM subscribe)
        GROUP BY 1, 2
        ORDER BY 1, 3 DESC
    """)

    sub_by_product = ds.q("""
        SELECT product_id,
               count(*) FILTER (WHERE d BETWEEN 20 AND 40) AS m1,
               count(*) FILTER (WHERE d BETWEEN 150 AND 235) AS m6,
               count(*) FILTER (WHERE d BETWEEN 330 AND 400) AS m12,
               count(*) FILTER (WHERE d >= 600) AS m24
        FROM (SELECT *, datediff('day', created_at, expired_time::TIMESTAMP) AS d FROM subscribe)
        GROUP BY 1 ORDER BY 1
    """)
    for r in sub_by_product:
        long_n = int(r["m6"] + r["m12"] + r["m24"])
        paid_n = int(r["m1"]) + long_n
        r["long_paid_periods"] = long_n
        r["paid_periods"] = paid_n
        r["long_share"] = share(long_n, paid_n)

    orders_p4 = ds.one("SELECT count(*) AS n FROM orders WHERE period_id = 4")
    subs_24_missing = ds.one("""
        SELECT count(*) AS n,
               count(*) FILTER (WHERE o.id IS NOT NULL) AS found_in_orders
        FROM (SELECT * FROM subscribe
              WHERE datediff('day', created_at, expired_time::TIMESTAMP) >= 600) s
        LEFT JOIN orders o ON o.id = s.order_id
    """)

    with_tx = ds.q("""
        WITH tx AS (SELECT DISTINCT order_id FROM transactions)
        SELECT o.period_id,
               count(*) AS orders,
               count(*) FILTER (WHERE o.status = 'paid') AS paid
        FROM orders o
        JOIN tx ON tx.order_id = o.id
        WHERE o.period_id IS NOT NULL
        GROUP BY 1 ORDER BY 1
    """)
    for r in with_tx:
        r["orders"] = int(r["orders"])
        r["paid"] = int(r["paid"])
        r["paid_share"] = share(r["paid"], r["orders"])
    with_tx_map = {int(r["period_id"]): r for r in with_tx}

    sub_monthly = sum(int(r["m1"]) for r in sub_by_product)
    sub_long = sum(int(r["m6"] + r["m12"] + r["m24"]) for r in sub_by_product)

    period_map = {int(r["period_id"]): r for r in by_period if r["period_id"] is not None}
    p1 = period_map.get(1, {})
    p2 = period_map.get(2, {})
    p3 = period_map.get(3, {})
    p4 = period_map.get(4, {"orders": 0, "paid": 0})

    result = {
        "products": products,
        "discounts": discounts,
        "orders_by_period": by_period,
        "orders_by_product_period": by_product_period,
        "subscribe_periods": sub_periods,
        "subscribe_by_product": sub_by_product,
        "with_tx": with_tx,
        "summary": {
            "orders_total": int(totals["orders"]),
            "orders_no_period": int(totals["no_period"]),
            "lite_orders_share": share(int(totals["lite_orders"]), int(totals["orders"])),
            "long_orders": int(totals["long_orders"]),
            "long_share": share(int(totals["long_orders"]), int(totals["orders"])),
            "long_paid": int(totals["long_paid"]),
            "long_paid_share": share(int(totals["long_paid"]), int(totals["long_orders"])),
            "lite_long_orders": int(totals["lite_long"]),
            "paid_amount": float(totals["paid_amount"] or 0),
            "long_paid_amount": float(totals["long_paid_amount"] or 0),
            "paid_amount_long_share": (
                float(totals["long_paid_amount"] or 0) / float(totals["paid_amount"])
                if totals["paid_amount"] else None
            ),
            "paid_1m": share(int(p1.get("paid", 0)), int(p1.get("orders", 0))),
            "paid_6m": share(int(p2.get("paid", 0)), int(p2.get("orders", 0))),
            "paid_12m": share(int(p3.get("paid", 0)), int(p3.get("orders", 0))),
            "paid_24m": share(int(p4.get("paid", 0)), int(p4.get("orders", 0))),
            "paid_1m_with_tx": with_tx_map.get(1, {}).get("paid_share"),
            "paid_6m_with_tx": with_tx_map.get(2, {}).get("paid_share"),
            "paid_12m_with_tx": with_tx_map.get(3, {}).get("paid_share"),
            "orders_6m": int(p2.get("orders", 0)),
            "orders_12m": int(p3.get("orders", 0)),
            "orders_24m": int(p4.get("orders", 0)),
            "sub_monthly": sub_monthly,
            "sub_long": sub_long,
            "sub_long_share": share(sub_long, sub_monthly + sub_long),
            "subs_24m": int(subs_24_missing["n"]),
            "subs_24m_found_in_orders": int(subs_24_missing["found_in_orders"]),
        },
        "tests": {
            "6m_vs_1m": ztest_props(int(p2.get("paid", 0)), int(p2.get("orders", 0)),
                                    int(p1.get("paid", 0)), int(p1.get("orders", 0))),
            "12m_vs_1m": ztest_props(int(p3.get("paid", 0)), int(p3.get("orders", 0)),
                                     int(p1.get("paid", 0)), int(p1.get("orders", 0))),
        },
    }
    return result
