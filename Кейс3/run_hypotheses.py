"""Точка входа: считает гипотезы 1-5 и пишет results/h1..h5.json + summary.json.

Запуск из папки Кейс3:
    python run_hypotheses.py
"""

from __future__ import annotations

import time
from pathlib import Path

from analysis import h1_guests, h2_pricing, h3_platform, h4_retention, h5_orders
from analysis.dataset import Dataset, RESULTS_DIR
from analysis.stats import write_json

MODULES = [
    ("h1_guests", h1_guests),
    ("h2_pricing", h2_pricing),
    ("h3_platform", h3_platform),
    ("h4_retention", h4_retention),
    ("h5_orders", h5_orders),
]


def main() -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    ds = Dataset()
    print(f"данные подключены за {time.time() - t0:.1f} с")

    summary = {}
    for name, module in MODULES:
        started = time.time()
        payload = module.run(ds)
        write_json(RESULTS_DIR / f"{name}.json", payload)
        summary[name] = payload
        print(f"{name}: готово за {time.time() - started:.1f} с")

    write_json(RESULTS_DIR / "summary.json", summary)

    # Короткий вывод в консоль, чтобы видеть, что расчёт не пустой.
    h1 = summary["h1_guests"]
    print("\nГ1 гости:", h1["totals"]["guests"], "гостей,",
          h1["activity"]["connected_users"], "подключались,",
          round(100 * h1["funnel"]["conversion"]["share"], 2), "% стали клиентами")

    h2 = summary["h2_pricing"]
    s2 = h2["summary"]
    print("Г2 периоды: длинных заказов", s2["long_orders"], "(",
          round(100 * s2["long_share"]["share"], 1), "%), оплачено",
          round(100 * s2["long_paid_share"]["share"], 1), "%")

    h3 = summary["h3_platform"]
    for r in h3["by_os"]:
        print(f"Г3 ОС {r['grp']}: {r['users']} пользователей, платят {100 * r['paid_share']['share']:.2f} %")
    for r in h3["devices"]:
        print(f"Г3 устройств {r['grp']}: {r['users']} пользователей, платят {100 * r['paid_share']['share']:.2f} %")

    h4 = summary["h4_retention"]
    print("Г4 удержание Lite: 2-й месяц",
          round(100 * h4["lite"]["retention_matured"]["m2"]["share"], 1), "%")
    h5 = summary["h5_orders"]
    print("Г5 заказы без транзакции:", h5["totals"]["no_tx"], "из", h5["totals"]["orders"])

    print(f"\nвсего {time.time() - t0:.1f} с; результаты в {RESULTS_DIR}")


if __name__ == "__main__":
    main()
