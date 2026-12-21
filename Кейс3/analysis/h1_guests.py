"""Г1. Гостевой режим: воронка и монетизация рекламой."""

from __future__ import annotations

from .stats import share, ztest_props


def run(ds) -> dict:
    total = ds.one("""
        SELECT
            count(*) FILTER (WHERE role = 'guest') AS guests,
            count(*) FILTER (WHERE role = 'client') AS clients,
            count(*) FILTER (WHERE role = 'client' AND is_was_guest) AS was_guest_clients,
            min(created_at) FILTER (WHERE role = 'guest') AS guest_first,
            max(created_at) FILTER (WHERE role = 'guest') AS guest_last
        FROM users
    """)

    guests_activity = ds.one("""
        SELECT
            count(DISTINCT c.user_id) AS connected_users,
            count(*) AS connections
        FROM connections c
        JOIN users u ON u.id = c.user_id
        WHERE u.role = 'guest'
    """)

    ads = ds.q("""
        SELECT u.role,
               count(*) AS views,
               count(DISTINCT a.user_id) AS users
        FROM adv_views a
        JOIN users u ON u.id = a.user_id
        GROUP BY 1
    """)
    ad_total = sum(r["views"] for r in ads)
    by_role = {r["role"]: r for r in ads}

    by_month = ds.q("""
        SELECT strftime(created_at, '%Y-%m') AS month,
               count(*) AS guests
        FROM users
        WHERE role = 'guest'
        GROUP BY 1 ORDER BY 1
    """)

    funnel = ds.one("""
        WITH s AS (SELECT DISTINCT user_id FROM subscribe),
             m AS (
                 SELECT DISTINCT user_id FROM subscribe
                 WHERE product_id = 5
                   AND datediff('day', created_at, expired_time::TIMESTAMP) BETWEEN 20 AND 40
             )
        SELECT
            count(*) AS users,
            count(*) FILTER (WHERE s.user_id IS NOT NULL) AS any_sub,
            count(*) FILTER (WHERE m.user_id IS NOT NULL) AS monthly_lite,
            count(*) FILTER (WHERE u.trial_used_at IS NOT NULL) AS trial
        FROM users u
        LEFT JOIN s ON s.user_id = u.id
        LEFT JOIN m ON m.user_id = u.id
        WHERE u.role = 'client' AND u.is_was_guest
    """)

    # Контроль: обычные новые клиенты за тот же период (с 01.06.2026).
    control = ds.one("""
        WITH s AS (SELECT DISTINCT user_id FROM subscribe),
             m AS (
                 SELECT DISTINCT user_id FROM subscribe
                 WHERE product_id = 5
                   AND datediff('day', created_at, expired_time::TIMESTAMP) BETWEEN 20 AND 40
             )
        SELECT
            count(*) AS users,
            count(*) FILTER (WHERE s.user_id IS NOT NULL) AS any_sub,
            count(*) FILTER (WHERE m.user_id IS NOT NULL) AS monthly_lite,
            count(*) FILTER (WHERE u.trial_used_at IS NOT NULL) AS trial
        FROM users u
        LEFT JOIN s ON s.user_id = u.id
        LEFT JOIN m ON m.user_id = u.id
        WHERE u.role = 'client' AND NOT u.is_was_guest
          AND u.created_at >= '2026-06-01'
    """)

    pool = int(total["guests"] + total["was_guest_clients"])
    converted = int(total["was_guest_clients"])

    result = {
        "totals": {
            "guests": int(total["guests"]),
            "clients": int(total["clients"]),
            "was_guest_clients": converted,
            "guest_pool": pool,
            "guest_first": total["guest_first"],
            "guest_last": total["guest_last"],
        },
        "activity": {
            "connected_users": int(guests_activity["connected_users"]),
            "connections": int(guests_activity["connections"]),
            "connected_share": share(int(guests_activity["connected_users"]), int(total["guests"])),
            "connections_per_connected": round(
                guests_activity["connections"] / guests_activity["connected_users"], 1
            ),
            "ad_views": int(by_role.get("guest", {}).get("views", 0)),
            "ad_users": int(by_role.get("guest", {}).get("users", 0)),
            "ad_views_per_viewer": round(
                by_role.get("guest", {}).get("views", 0) / by_role.get("guest", {}).get("users", 1), 1
            ),
            "ad_views_share": share(int(by_role.get("guest", {}).get("views", 0)), int(ad_total)),
            "ad_views_clients": int(by_role.get("client", {}).get("views", 0)),
        },
        "funnel": {
            "converted": converted,
            "conversion": share(converted, pool),
            "any_sub": share(int(funnel["any_sub"]), int(funnel["users"])),
            "monthly_lite": share(int(funnel["monthly_lite"]), int(funnel["users"])),
            "trial": share(int(funnel["trial"]), int(funnel["users"])),
        },
        "control": {
            "users": int(control["users"]),
            "any_sub": share(int(control["any_sub"]), int(control["users"])),
            "monthly_lite": share(int(control["monthly_lite"]), int(control["users"])),
            "trial": share(int(control["trial"]), int(control["users"])),
        },
        "by_month": by_month,
    }

    result["tests"] = {
        "monthly_lite_vs_control": ztest_props(
            int(funnel["monthly_lite"]), int(funnel["users"]),
            int(control["monthly_lite"]), int(control["users"]),
        ),
        "any_sub_vs_control": ztest_props(
            int(funnel["any_sub"]), int(funnel["users"]),
            int(control["any_sub"]), int(control["users"]),
        ),
        "trial_vs_control": ztest_props(
            int(funnel["trial"]), int(funnel["users"]),
            int(control["trial"]), int(control["users"]),
        ),
    }
    return result
