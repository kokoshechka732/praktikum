"""Г3. Мультиустройство и платформы: где на самом деле концентрируются платящие.

В первой версии гипотезы iOS сравнивался с Android без учёта пользователей,
у которых есть и iOS-, и Android-устройство. Здесь группы разведены:
ios_only, android_only, ios+android, other, unknown.
"""

from __future__ import annotations

from .stats import share, ztest_props

BASE_CTE = """
WITH dev AS (
    SELECT user_id,
           count(DISTINCT device_identifier) AS devices
    FROM devices
    GROUP BY 1
),
osg AS (
    SELECT user_id,
           bool_or(lower(os) = 'ios') AS has_ios,
           bool_or(lower(os) = 'android') AS has_android
    FROM devices
    WHERE os IS NOT NULL
    GROUP BY 1
),
ord AS (
    SELECT user_id,
           max(CASE WHEN status = 'paid' THEN 1 ELSE 0 END) AS paid,
           count(*) FILTER (WHERE status = 'paid') AS paid_orders,
           sum(CASE WHEN status = 'paid' THEN amount ELSE 0 END) AS revenue
    FROM orders
    GROUP BY 1
),
base AS (
    SELECT u.id, u.created_at, u.trial_used_at, u.is_was_guest,
           coalesce(dev.devices, 0) AS devices,
           CASE
               WHEN osg.user_id IS NULL THEN 'unknown'
               WHEN osg.has_ios AND osg.has_android THEN 'ios+android'
               WHEN osg.has_ios THEN 'ios_only'
               WHEN osg.has_android THEN 'android_only'
               ELSE 'other_only'
           END AS os_group,
           coalesce(ord.paid, 0) AS paid,
           coalesce(ord.paid_orders, 0) AS paid_orders,
           coalesce(ord.revenue, 0) AS revenue
    FROM users u
    LEFT JOIN dev ON dev.user_id = u.id
    LEFT JOIN osg ON osg.user_id = u.id
    LEFT JOIN ord ON ord.user_id = u.id
    WHERE u.role = 'client'
)
"""


def _rows(ds, select: str, where: str = "", group: str = "grp", order: str = "users DESC") -> list[dict]:
    rows = ds.q(BASE_CTE + f"""
        SELECT {select} AS grp,
               count(*) AS users,
               count(*) FILTER (WHERE trial_used_at IS NOT NULL) AS trial_users,
               sum(paid) AS paid_users,
               sum(paid_orders) AS paid_orders,
               round(sum(revenue), 1) AS revenue
        FROM base
        {where}
        GROUP BY 1
        ORDER BY {order}
    """)
    return rows


def _decorate(rows: list[dict]) -> list[dict]:
    total_users = sum(int(r["users"]) for r in rows)
    total_rev = sum(float(r["revenue"]) for r in rows)
    for r in rows:
        users = int(r["users"])
        paid = int(r["paid_users"])
        r["users"] = users
        r["paid_users"] = paid
        r["paid_share"] = share(paid, users)
        r["trial_share"] = share(int(r["trial_users"]), users)
        r["revenue"] = float(r["revenue"])
        r["revenue_per_user"] = round(r["revenue"] / users, 2) if users else None
        r["aov"] = round(r["revenue"] / r["paid_orders"], 1) if r["paid_orders"] else None
        r["user_share"] = share(users, total_users)
        r["revenue_share"] = share(int(round(r["revenue"])), int(round(total_rev))) if total_rev else None
    return rows


def run(ds) -> dict:
    total = ds.one(BASE_CTE + "SELECT count(*) AS clients, round(sum(revenue), 1) AS revenue FROM base")

    devices = _decorate(_rows(ds, """
        CASE WHEN devices = 0 THEN 'none'
             WHEN devices = 1 THEN '1'
             WHEN devices = 2 THEN '2'
             ELSE '3+'
        END
    """, order="grp"))
    by_os = _decorate(_rows(ds, "os_group"))
    cohort = _decorate(_rows(ds, "os_group", "WHERE created_at >= '2026-03-01'"))

    # Наивный разрез «iOS против Android»: все, у кого есть iOS, попадали в iOS.
    naive = ds.q(BASE_CTE + """
        SELECT CASE WHEN os_group IN ('ios_only', 'ios+android') THEN 'ios_any'
                    WHEN os_group = 'android_only' THEN 'android_only'
                    ELSE 'other' END AS grp,
               count(*) AS users,
               sum(paid) AS paid_users,
               round(sum(revenue), 1) AS revenue
        FROM base
        GROUP BY 1
    """)
    for r in naive:
        r["users"] = int(r["users"])
        r["paid_users"] = int(r["paid_users"])
        r["paid_share"] = share(r["paid_users"], r["users"])

    g = {r["grp"]: r for r in by_os}
    c = {r["grp"]: r for r in cohort}
    dmap = {r["grp"]: r for r in devices}

    # Сколько платящих iOS-группы на самом деле сидит в ios+android.
    ios_any_paid = (g.get("ios_only", {}).get("paid_users", 0)
                    + g.get("ios+android", {}).get("paid_users", 0))
    ios_any_rev = (g.get("ios_only", {}).get("revenue", 0)
                   + g.get("ios+android", {}).get("revenue", 0))
    mixed = g.get("ios+android", {})

    result = {
        "totals": {
            "clients": int(total["clients"]),
            "revenue": float(total["revenue"]),
        },
        "devices": devices,
        "by_os": by_os,
        "cohort_since_2026_03": cohort,
        "naive_ios_vs_android": naive,
        "tests": {
            "ios_only_vs_android_only": ztest_props(
                g["ios_only"]["paid_users"], g["ios_only"]["users"],
                g["android_only"]["paid_users"], g["android_only"]["users"],
            ),
            "cohort_ios_only_vs_android_only": ztest_props(
                c["ios_only"]["paid_users"], c["ios_only"]["users"],
                c["android_only"]["paid_users"], c["android_only"]["users"],
            ),
            "ios_android_vs_ios_only": ztest_props(
                mixed["paid_users"], mixed["users"],
                g["ios_only"]["paid_users"], g["ios_only"]["users"],
            ),
            "3plus_vs_1_device": ztest_props(
                dmap["3+"]["paid_users"], dmap["3+"]["users"],
                dmap["1"]["paid_users"], dmap["1"]["users"],
            ),
        },
        "mixed_inside_ios": {
            "ios_any_users": int(g["ios_only"]["users"] + mixed["users"]),
            "ios_any_paid": int(ios_any_paid),
            "ios_any_revenue": round(float(ios_any_rev), 1),
            "mixed_share_of_ios_users": mixed["users"] / (g["ios_only"]["users"] + mixed["users"]),
            "mixed_share_of_ios_paid": mixed["paid_users"] / ios_any_paid if ios_any_paid else None,
            "mixed_share_of_ios_revenue": mixed["revenue"] / ios_any_rev if ios_any_rev else None,
        },
    }
    return result
