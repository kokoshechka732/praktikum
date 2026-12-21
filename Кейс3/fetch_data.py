"""Загрузка данных Кейса 3 с публичной ссылки Яндекс.Диска.

Скрипт сам получает список файлов в папке, качает недостающие таблицы
(включая db_structure/) и logs.zip, умеет продолжать недокачанный файл.

    python fetch_data.py                # всё: схема, таблицы, логи
    python fetch_data.py --no-logs      # только таблицы и схема
    python fetch_data.py --only schema  # только db_structure
"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

PUBLIC_URL = "https://disk.yandex.ru/d/UYuFNCrHvWR3DQ"
API = "https://cloud-api.yandex.net/v1/disk/public/resources"
CHUNK = 1 << 20
UA = {"User-Agent": "Mozilla/5.0"}


def _get_json(url: str, timeout: int = 60) -> dict:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


class Share:
    def __init__(self, public_url: str = PUBLIC_URL):
        self.key = urllib.parse.quote(public_url, safe="")
        self._href_cache: dict[str, str] = {}

    def items(self, path: str = "/") -> list[dict]:
        query = urllib.parse.urlencode({"public_key": self.key, "limit": 500, "path": path})
        data = _get_json(f"{API}?{query}")
        return data["_embedded"]["items"]

    def href(self, path: str) -> str:
        if path not in self._href_cache:
            query = urllib.parse.urlencode({"public_key": self.key, "path": path})
            self._href_cache[path] = _get_json(f"{API}/download?{query}")["href"]
        return self._href_cache[path]

    def download(self, remote_path: str, size: int, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target.stat().st_size == size:
            print(f"  уже есть: {target.name}", flush=True)
            return
        part = target.with_suffix(target.suffix + ".part")
        have = part.stat().st_size if part.exists() else 0
        if have > size:
            part.unlink()
            have = 0
        req = urllib.request.Request(self.href(remote_path), headers=UA)
        if have:
            req.add_header("Range", f"bytes={have}-")
        started = time.time()
        with urllib.request.urlopen(req, timeout=180) as resp, open(part, "ab" if have else "wb") as out:
            while True:
                block = resp.read(CHUNK)
                if not block:
                    break
                out.write(block)
                have += len(block)
        part.replace(target)
        seconds = max(time.time() - started, 0.001)
        print(f"  скачано: {target.name} ({size / 1e6:.0f} МБ, {size / 1e6 / seconds:.1f} МБ/с)", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dest", default=str(Path(__file__).resolve().parent / "data"))
    parser.add_argument("--no-logs", action="store_true")
    parser.add_argument("--only", choices=["tables", "schema", "logs"], default=None)
    args = parser.parse_args()

    dest = Path(args.dest)
    share = Share()
    top = share.items("/")
    print(f"в папке {len(top)} объектов", flush=True)

    if args.only in (None, "schema", "tables"):
        schema_dir = dest / "db_structure"
        schema_items = share.items("/db_structure")
        print(f"схема: {len(schema_items)} файлов")
        for item in schema_items:
            share.download("/db_structure/" + item["name"], item.get("size", 0),
                           schema_dir / item["name"])

    if args.only in (None, "tables"):
        tables = [i for i in top if i["name"].endswith(".csv")]
        print(f"таблицы: {len(tables)} файлов")
        for item in tables:
            share.download("/" + item["name"], item.get("size", 0), dest / item["name"])

    if args.only in (None, "logs") and not args.no_logs:
        logs = [i for i in top if i["name"] == "logs.zip"]
        if logs:
            print("логи: logs.zip")
            share.download("/logs.zip", logs[0].get("size", 0), dest / "logs.zip")

    print("готово")


if __name__ == "__main__":
    main()
