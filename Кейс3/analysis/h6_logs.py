"""Г6. Логи клиентов: где, когда и у кого возникают типовые ошибки.

Скрипт читает logs.zip, разбирает vpn_error_log.txt по всем архивам и
дополнительно смотрит каждый 10-й vpn_access_log.txt (маршрутизация трафика).
"""

from __future__ import annotations

import bisect
import datetime as dt
import io
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from .stats import share, write_csv, write_json

LINE = re.compile(r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})\.(\d+) \[(\w+)\] ([^:]+): (.*)$")
HEAD = re.compile(r"Running on Os\.([^;]+); OS version ([^;]+); App version (\S+)")
HOST = re.compile(r"for ([A-Za-z0-9_.-]+)\.")
POST = re.compile(r'Post "https://([^/"]+)')
ROUTE = re.compile(r"\[([^\]\s][^\]]*?)\s*->\s*([^\]]+)\]")
MINUTE = re.compile(r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2})")
BURST_MIN = 100
AFTER_REFUSED_SEC = 300


def classify(scope: str, msg: str) -> str:
    low = msg.lower()
    if "failed to retrieve response" in low:
        return "doh"
    if "cannot find the pending request" in low:
        return "dns_pending"
    if "connection was refused" in low:
        return "proxy_refused"
    if "connection reset by peer" in low:
        return "proxy_reset"
    if "reality: received real certificate" in low or "x509" in low or "tls:" in low or "handshake" in low:
        return "tls"
    if "timeout" in low or "deadline exceeded" in low:
        return "timeout"
    return "other"


def doh_kind(msg: str) -> str:
    low = msg.lower()
    for needle, label in (
        ("read/write on closed pipe", "closed_pipe"),
        ("context deadline exceeded", "deadline_exceeded"),
        ("unexpected eof", "unexpected_eof"),
        ("eof", "eof"),
        ("context canceled", "canceled"),
        ("client connection lost", "conn_lost"),
    ):
        if needle in low:
            return label
    return "other"


def normalize(msg: str) -> str:
    msg = HOST.sub("for <host>.", msg)
    msg = re.sub(r"https?://\S+", "<url>", msg)
    msg = re.sub(r"\b\d{1,3}(?:[.:]\d{1,3}){1,3}(?::\d+)?\b", "<ip>", msg)
    msg = re.sub(r"\s+", " ", msg).strip()
    return msg[:110]


def parse_logs(data_dir: Path, results_dir: Path, access_every: int = 10) -> dict:
    zip_path = Path(data_dir) / "logs.zip"
    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)

    z = zipfile.ZipFile(zip_path)
    infos = [i for i in z.infolist() if i.filename.lower().endswith(".zip")]

    levels = Counter()
    classes = Counter()
    class_users = defaultdict(set)
    class_templates = defaultdict(Counter)
    hosts = Counter()
    providers = Counter()
    doh_kinds = Counter()
    scopes = Counter()
    templates = Counter()
    by_day = Counter()
    by_version = defaultdict(lambda: {"users": set(), "errors": 0, "lines": 0})
    users: dict[str, dict] = {}

    doh_after_refused = 0
    doh_total = 0
    heavy_events = 0
    heavy_minutes = 0
    user_max_per_min = []
    first_ts = ""
    last_ts = ""
    access_total_lines = 0
    access_routes = Counter()
    access_archives = 0

    for idx, info in enumerate(infos):
        parts = info.filename.split("/")
        uid = parts[1] if len(parts) > 2 else "?"
        try:
            inner = zipfile.ZipFile(io.BytesIO(z.read(info)))
        except Exception:
            continue

        names = inner.namelist()
        logs = sorted(n for n in names if n.endswith(".log") and not n.startswith("vpn_"))
        os_name = os_ver = app_ver = ""
        if logs:
            try:
                with inner.open(logs[0]) as fh:
                    m = HEAD.search(fh.read(400).decode("utf-8", "replace"))
                if m:
                    os_name, os_ver, app_ver = m.groups()
            except Exception:
                pass

        u = users.setdefault(uid, {
            "user_id": uid, "os": os_name or "", "os_version": os_ver or "",
            "app_version": app_ver or "", "archives": 0, "sessions": 0,
            "errors": 0, "warnings": 0, "lines": 0, "access_bytes": 0,
            "doh": 0, "max_per_min": 0,
        })
        u["archives"] += 1
        u["sessions"] += len(logs)
        if os_name and not u["os"]:
            u["os"] = os_name
            u["os_version"] = os_ver
            u["app_version"] = app_ver
        if "vpn_access_log.txt" in names:
            u["access_bytes"] += inner.getinfo("vpn_access_log.txt").file_size

        n_err = n_warn = n_lines = n_doh = 0
        minutes = Counter()
        refused_times: list[dt.datetime] = []
        doh_times: list[dt.datetime] = []
        user_templates = None

        if "vpn_error_log.txt" in names:
            try:
                with inner.open("vpn_error_log.txt") as fh:
                    for raw in io.TextIOWrapper(fh, encoding="utf-8", errors="replace"):
                        m = LINE.match(raw.rstrip("\r\n"))
                        if not m:
                            continue
                        ts, _frac, level, scope, msg = m.groups()
                        levels[level] += 1
                        n_lines += 1
                        scopes[scope] += 1
                        if level == "Error":
                            n_err += 1
                            day = ts[:10].replace("/", "-")
                            by_day[day] += 1
                            if not first_ts or ts < first_ts:
                                first_ts = ts
                            if ts > last_ts:
                                last_ts = ts
                            cls = classify(scope, msg)
                            classes[cls] += 1
                            class_users[cls].add(uid)
                            class_templates[cls][scope + ": " + normalize(msg)] += 1
                            mkey = ts[:16]
                            minutes[mkey] += 1
                            if cls == "doh":
                                n_doh += 1
                                hm = HOST.search(msg)
                                if hm:
                                    hosts[hm.group(1)] += 1
                                pm = POST.search(msg)
                                if pm:
                                    providers[pm.group(1)] += 1
                                doh_kinds[doh_kind(msg)] += 1
                                doh_times.append(dt.datetime.strptime(ts, "%Y/%m/%d %H:%M:%S"))
                            elif cls == "proxy_refused":
                                refused_times.append(dt.datetime.strptime(ts, "%Y/%m/%d %H:%M:%S"))
                            templates[scope + ": " + normalize(msg)] += 1
                        elif level == "Warning":
                            n_warn += 1
            except Exception:
                pass

        u["lines"] += n_lines
        u["errors"] += n_err
        u["warnings"] += n_warn
        u["doh"] += n_doh
        v = by_version[(os_name or "", app_ver or "")]
        v["users"].add(uid)
        v["errors"] += n_err
        v["lines"] += n_lines

        if minutes:
            mx = max(minutes.values())
            u["max_per_min"] = max(u["max_per_min"], mx)
            user_max_per_min.append(mx)
            for c in minutes.values():
                if c >= BURST_MIN:
                    heavy_events += c
                    heavy_minutes += 1

        if doh_times and refused_times:
            refused_times.sort()
            doh_total += len(doh_times)
            for ts in doh_times:
                pos = bisect.bisect_right(refused_times, ts) - 1
                if pos >= 0 and (ts - refused_times[pos]).total_seconds() <= AFTER_REFUSED_SEC:
                    doh_after_refused += 1
        elif doh_times:
            doh_total += len(doh_times)

        # Каждый N-й архив — дополнительно смотрим access-лог (маршруты трафика).
        if idx % access_every == 0 and "vpn_access_log.txt" in names:
            access_archives += 1
            try:
                with inner.open("vpn_access_log.txt") as fh:
                    for raw in io.TextIOWrapper(fh, encoding="utf-8", errors="replace"):
                        access_total_lines += 1
                        rm = ROUTE.search(raw)
                        if rm:
                            access_routes[f"{rm.group(1)} -> {rm.group(2)}"] += 1
            except Exception:
                pass

        if (idx + 1) % 100 == 0:
            print(f"  обработано архивов {idx + 1}/{len(infos)}, строк {sum(levels.values())}", flush=True)

    total_lines = sum(levels.values())
    total_errors = levels.get("Error", 0)

    # Пользовательские CSV и производные метрики.
    user_rows = sorted(users.values(), key=lambda r: -r["errors"])
    write_csv(results_dir / "log_users.csv", user_rows)

    day_rows = [{"date": d, "errors": by_day[d]} for d in sorted(by_day)]
    write_csv(results_dir / "log_by_day.csv", day_rows)

    version_rows = []
    for (os_name, app), v in by_version.items():
        version_rows.append({
            "os": os_name, "app_version": app, "users": len(v["users"]),
            "errors": v["errors"], "lines": v["lines"],
            "errors_per_user": round(v["errors"] / len(v["users"]), 1) if v["users"] else None,
        })
    version_rows.sort(key=lambda r: -r["errors"])
    write_csv(results_dir / "log_by_version.csv", version_rows)

    class_rows = [{
        "class": c, "events": n, "share": n / total_errors if total_errors else None,
        "users": len(class_users[c]),
    } for c, n in classes.most_common()]
    write_csv(results_dir / "log_classes.csv", class_rows)

    write_csv(results_dir / "log_hosts.csv",
              [{"host": h, "events": n} for h, n in hosts.most_common()])
    write_csv(results_dir / "log_providers.csv",
              [{"provider": p, "events": n} for p, n in providers.most_common()])
    write_csv(results_dir / "log_templates.csv",
              [{"template": t, "events": n} for t, n in templates.most_common(200)])

    # Концентрация ошибок по пользователям.
    errs = sorted((u["errors"] for u in users.values()), reverse=True)
    pos = [e for e in errs if e > 0]
    top1 = max(1, round(len(errs) * 0.01))
    concentration = {
        "users": len(errs),
        "zero_users": sum(1 for e in errs if e == 0),
        "median_pos": pos[len(pos) // 2] if pos else 0,
        "p90_pos": pos[int(len(pos) * 0.1)] if pos else 0,
        "max": errs[0] if errs else 0,
        "top1pct_share": sum(errs[:top1]) / total_errors if total_errors else None,
    }

    # Волна сентября: доля ошибок за 05-27.09.2026 и топ-дни.
    wave_lo, wave_hi = "2026-09-05", "2026-09-27"
    wave_errors = sum(n for d, n in by_day.items() if wave_lo <= d <= wave_hi)
    top_days = [{"date": d, "errors": n} for d, n in by_day.most_common(10)]
    days_sorted = sorted(by_day.items())
    days_above_10k = sum(1 for _, n in days_sorted if n >= 10000)

    os_rows = []
    by_os = defaultdict(lambda: {"users": 0, "errors": 0, "with_errors": 0})
    for u in users.values():
        g = by_os[u["os"] or "unknown"]
        g["users"] += 1
        g["errors"] += u["errors"]
        g["with_errors"] += 1 if u["errors"] else 0
    for os_name, g in sorted(by_os.items(), key=lambda kv: -kv[1]["errors"]):
        os_rows.append({
            "os": os_name, "users": g["users"], "errors": g["errors"],
            "with_errors": g["with_errors"],
            "errors_per_user": round(g["errors"] / g["users"], 1) if g["users"] else None,
        })
    write_csv(results_dir / "log_by_os.csv", os_rows)

    access_total = sum(access_routes.values())
    access_summary = {
        "archives": access_archives,
        "archives_total": len(infos),
        "lines": access_total_lines,
        "routes": [{"route": r, "events": n, "share": n / access_total if access_total else None}
                   for r, n in access_routes.most_common(10)],
    }

    summary = {
        "archives": len(infos),
        "users": len(users),
        "sessions": sum(u["sessions"] for u in users.values()),
        "lines_total": total_lines,
        "by_level": dict(levels.most_common()),
        "error_events": total_errors,
        "warning_events": levels.get("Warning", 0),
        "users_with_errors": sum(1 for u in users.values() if u["errors"]),
        "first_ts": first_ts,
        "last_ts": last_ts,
        "access_log_bytes": sum(u["access_bytes"] for u in users.values()),
        "classes": class_rows,
        "doh_hosts": [{"host": h, "events": n} for h, n in hosts.most_common(10)],
        "doh_providers": [{"provider": p, "events": n} for p, n in providers.most_common()],
        "doh_kinds": [{"kind": k, "events": n} for k, n in doh_kinds.most_common()],
        "top_templates": [{"template": t, "events": n} for t, n in templates.most_common(10)],
        "class_templates": {
            cls: [{"template": t, "events": n} for t, n in cnt.most_common(5)]
            for cls, cnt in class_templates.items()
        },
        "by_day": {
            "days": len(by_day),
            "top": top_days,
            "wave": {"from": wave_lo, "to": wave_hi, "errors": wave_errors,
                     "share": wave_errors / total_errors if total_errors else None},
            "days_above_10k": days_above_10k,
        },
        "by_os": os_rows,
        "by_version": [r for r in version_rows if r["users"] >= 10][:15],
        "concentration": concentration,
        "bursts": {
            "threshold_errors_per_minute": BURST_MIN,
            "heavy_events": heavy_events,
            "share": heavy_events / total_errors if total_errors else None,
            "heavy_minutes": heavy_minutes,
            "median_user_max_per_min": sorted(user_max_per_min)[len(user_max_per_min) // 2] if user_max_per_min else 0,
        },
        "sequence": {
            "window_seconds": AFTER_REFUSED_SEC,
            "doh_events": doh_total,
            "after_refused": doh_after_refused,
            "share": doh_after_refused / doh_total if doh_total else None,
        },
        "access_sample": access_summary,
    }
    write_json(results_dir / "log_summary.json", summary)
    return summary
