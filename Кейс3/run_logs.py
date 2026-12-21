"""Точка входа: разбор logs.zip и расчёт метрик гипотезы 6.

Запуск из папки Кейс3:
    python run_logs.py
    python run_logs.py --data path/to/data --every 10
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from analysis.dataset import DATA_DIR, RESULTS_DIR
from analysis.h6_logs import parse_logs


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default=str(DATA_DIR))
    parser.add_argument("--results", default=str(RESULTS_DIR))
    parser.add_argument("--every", type=int, default=10,
                        help="каждый N-й архив дополнительно разбирать по access-логу")
    args = parser.parse_args()

    t0 = time.time()
    summary = parse_logs(Path(args.data), Path(args.results), access_every=args.every)

    print(f"\nготово за {time.time() - t0:.1f} с")
    print("архивов:", summary["archives"], "пользователей:", summary["users"],
          "сессий:", summary["sessions"], "строк:", summary["lines_total"])
    print("ошибок:", summary["error_events"],
          "пользователей с ошибками:", summary["users_with_errors"])
    print("классы:")
    for row in summary["classes"]:
        print(f"  {row['class']:14s} {row['events']:>9}  {100 * row['share']:5.1f}%  users={row['users']}")
    print("сентябрьская волна:", summary["by_day"]["wave"])
    print("лавины:", summary["bursts"])
    print("последовательность:", summary["sequence"])
    print("access sample:", summary["access_sample"]["routes"][:5])


if __name__ == "__main__":
    main()
