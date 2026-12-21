"""Загрузка выгрузки VPN-сервиса в DuckDB.

Один CSV = одна таблица, разделитель «;», заголовков нет.
Типы колонок задаются явно: в дампе есть UUID-идентификаторы,
из-за которых автоопределение типов ломается.
"""

from __future__ import annotations

import os
from pathlib import Path

import duckdb

CASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("CASE3_DATA", CASE_DIR / "data"))
RESULTS_DIR = CASE_DIR / "results"

USERS = [
    "id", "name", "email", "password", "is_verified", "created_at", "updated_at",
    "deleted_at", "logout_at", "trial_used_at", "remna_id", "remna_short_id",
    "referrer_user_id", "referal_balance", "role", "referral_config_id",
    "dashamail_id", "segment_id", "ga4_client_id", "is_was_guest", "beta_tester",
    "appmetrica_device_id", "appmetrica_profile_id",
]
ORDERS = [
    "id", "user_id", "product_id", "amount", "status", "created_at", "updated_at",
    "pre_payment", "trial", "period_id", "provider_id",
]
TRANSACTIONS = [
    "id", "order_id", "amount", "payment_link", "status", "raw_response_payment",
    "created_at", "updated_at",
]
SUBSCRIBE = [
    "id", "user_id", "product_id", "expired_time", "created_at", "order_id",
    "disabled_at", "next_product_id", "pre_payment", "pre_payment_notification",
    "next_period_id",
]
DEVICES = [
    "id", "user_id", "device_identifier", "device_name", "client_type", "os",
    "last_seen", "in_sub", "brand", "fcm_push_token", "hms_push_token",
    "push_tokens_updated_at",
]
ADV_VIEWS = ["id", "user_id", "created_at"]
PAYMENT_METHODS = [
    "id", "user_id", "payment_method_id", "disabled_at", "created_at", "updated_at",
    "card_info", "provider_id",
]
REFERRALS = [
    "id", "referrer_id", "referal_id", "transaction_id", "accrual", "percentage",
    "created_at",
]
CONNECTIONS = ["id", "user_id", "node_id", "subscribe_id", "created_at"]
PRODUCT = [
    "id", "name", "gradient_color", "limit_id", "image_url", "tap_url", "created_at",
    "amount", "currency",
]
PERIODS = ["id", "name", "months"]
DISCOUNTS = ["id", "product_id", "period_id", "discount_percent"]
TRIAL = ["id", "product_id", "amount", "currency", "duration", "enabled", "duration_days"]

SPEC = {
    "users": ("users.csv", USERS, {
        "id": "BIGINT", "referrer_user_id": "BIGINT",
        "created_at": "TIMESTAMP", "updated_at": "TIMESTAMP",
        "deleted_at": "TIMESTAMP", "logout_at": "TIMESTAMP",
        "trial_used_at": "TIMESTAMP",
    }),
    "orders": ("orders.csv", ORDERS, {
        "id": "VARCHAR", "user_id": "BIGINT", "product_id": "BIGINT",
        "period_id": "BIGINT", "provider_id": "BIGINT", "amount": "DOUBLE",
        "created_at": "TIMESTAMP", "updated_at": "TIMESTAMP",
    }),
    "transactions": ("transactions.csv", TRANSACTIONS, {
        "id": "VARCHAR", "order_id": "VARCHAR", "amount": "DOUBLE",
        "created_at": "TIMESTAMP", "updated_at": "TIMESTAMP",
    }),
    "subscribe": ("subscribe.csv", SUBSCRIBE, {
        "id": "BIGINT", "user_id": "BIGINT", "product_id": "BIGINT",
        "order_id": "VARCHAR", "next_product_id": "BIGINT", "next_period_id": "BIGINT",
        "expired_time": "TIMESTAMPTZ", "created_at": "TIMESTAMP", "disabled_at": "TIMESTAMP",
    }),
    "devices": ("devices.csv", DEVICES, {
        "id": "BIGINT", "user_id": "BIGINT", "last_seen": "VARCHAR",
        "push_tokens_updated_at": "VARCHAR",
    }),
    "adv_views": ("adv_view_history.csv", ADV_VIEWS, {
        "id": "BIGINT", "user_id": "BIGINT", "created_at": "TIMESTAMP",
    }),
    "payment_methods": ("saved_payment_methods.csv", PAYMENT_METHODS, {
        "id": "BIGINT", "user_id": "BIGINT", "payment_method_id": "VARCHAR",
        "provider_id": "BIGINT", "disabled_at": "TIMESTAMP",
        "created_at": "TIMESTAMP", "updated_at": "TIMESTAMP",
    }),
    "referrals": ("referral_history.csv", REFERRALS, {
        "id": "BIGINT", "referrer_id": "BIGINT", "referal_id": "BIGINT",
        "transaction_id": "VARCHAR", "accrual": "DOUBLE", "percentage": "DOUBLE",
        "created_at": "TIMESTAMP",
    }),
    "connections": ("user_connection_logs_*.csv", CONNECTIONS, {
        "id": "BIGINT", "user_id": "BIGINT", "node_id": "VARCHAR",
        "subscribe_id": "BIGINT", "created_at": "TIMESTAMP",
    }),
    "products": ("product.csv", PRODUCT, {
        "id": "BIGINT", "limit_id": "BIGINT", "amount": "DOUBLE",
        "created_at": "TIMESTAMP",
    }),
    "periods": ("product_periods.csv", PERIODS, {"id": "BIGINT", "months": "BIGINT"}),
    "discounts": ("product_period_discounts.csv", DISCOUNTS, {
        "id": "BIGINT", "product_id": "BIGINT", "period_id": "BIGINT",
        "discount_percent": "DOUBLE",
    }),
    "trials": ("product_trial.csv", TRIAL, {
        "id": "BIGINT", "product_id": "BIGINT", "amount": "DOUBLE",
        "duration": "BIGINT", "duration_days": "BIGINT",
    }),
}


class Dataset:
    """DuckDB-соединение с представлениями над CSV."""

    def __init__(self, data_dir: Path | str = DATA_DIR):
        self.data_dir = Path(data_dir)
        self.con = duckdb.connect()
        self.con.execute("PRAGMA threads=4")
        for name, (filename, columns, types) in SPEC.items():
            path = self.data_dir / filename
            exists = any(self.data_dir.glob(filename)) if "*" in filename else path.exists()
            if not exists:
                raise FileNotFoundError(path)
            self._view(name, str(path), columns, types)

    def _view(self, name, path, columns, types):
        cols_sql = "[" + ", ".join(f"'{c}'" for c in columns) + "]"
        types_sql = "{" + ", ".join(f"'{k}': '{v}'" for k, v in types.items()) + "}"
        self.con.execute(f"""
            CREATE OR REPLACE VIEW {name} AS
            SELECT * FROM read_csv(
                '{path}',
                delim=';',
                header=false,
                quote='"',
                escape='"',
                null_padding=true,
                ignore_errors=true,
                names={cols_sql},
                types={types_sql}
            )
        """)

    def q(self, sql: str) -> list[dict]:
        """Результат запроса как список словарей."""
        return self.con.sql(sql).df().to_dict("records")

    def one(self, sql: str) -> dict:
        rows = self.q(sql)
        return rows[0] if rows else {}
