"""January 2025 BTS regression checks. Standard library, Python 3.10+.

Run python scripts/check_quality.py for file checks. Add --postgres to compare
the same snapshot with the local read-only PostgreSQL transaction. No writes
to the project. Exit 0 means all requested checks passed.
"""
import argparse
import base64
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import Counter, defaultdict
from datetime import date, timedelta
from fractions import Fraction
from operator import itemgetter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data/processed"
ARCHIVE = ROOT / "data/raw/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2025_1.zip"
BASE = "flight_date carrier flight_no origin destination scheduled_departure status arrival_delay_min".split()
CLEAN = ["flight_key", *BASE, *(
    "route weekday_iso is_weekend departure_hour departure_window is_completed "
    "is_on_time is_late is_cancelled is_diverted delay_band is_60plus late_minutes"
).split()]
SCORE = ("carrier scheduled on_time late cancelled diverted completed_otp_pct "
         "scheduled_otp_pct gap_pp completed_rank scheduled_rank places_gained").split()
DAYS = {date(2025, 1, n).isoformat(): date(2025, 1, n).isoweekday() for n in range(1, 32)}
N = 539_747
STATUSES = ("on_time", "late", "cancelled", "diverted")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def equal(actual, expected, label):
    if actual != expected:
        raise ValueError(f"{label} | expected {expected!r}, got {actual!r}")


def passed(label):
    print(f"[OK] {label}", flush=True)


def rows(path, header):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        equal(next(reader, None), header, path.name + " header")
        for line, row in enumerate(reader, 2):
            if len(row) != len(header):
                raise ValueError(f"{path.name} line {line}: wrong field count")
            yield line, row


def flight_key(r):
    return "|".join([r[0].replace("-", ""), *r[1:6]])


def read_source():
    fields = ("FlightDate Reporting_Airline Flight_Number_Reporting_Airline Origin Dest "
              "CRSDepTime Cancelled Diverted ArrDelay ArrDel15").split()
    records = {}
    with zipfile.ZipFile(ARCHIVE) as z:
        members = [s for s in z.namelist() if s.lower().endswith(".csv")]
        equal(len(members), 1, "BTS CSV count")
        with io.TextIOWrapper(z.open(members[0]), encoding="utf-8-sig", newline="") as src:
            reader = csv.reader(src, strict=True)
            header = next(reader)
            get = itemgetter(*(header.index(k) for k in fields))
            for line, row in enumerate(reader, 2):
                day, car, num, org, dst, dep, cancel, divert, delay, flag = get(row)
                check(day in DAYS and re.fullmatch(r"[A-Z0-9]{2}", car)
                      and re.fullmatch(r"\d{1,4}", num) and org != dst
                      and re.fullmatch(r"[A-Z]{6}", org + dst) and len(org) == 3
                      and re.fullmatch(r"(?:[01]\d|2[0-3])[0-5]\d", dep), f"BTS identifiers at {line}")
                pair = float(cancel), float(divert)
                if pair == (0, 0):
                    mins = float(delay)
                    check(mins.is_integer() and float(flag) == int(mins >= 15), f"BTS delay at {line}")
                    status = "late" if mins >= 15 else "on_time"
                    value = str(int(mins))
                else:
                    check(pair in ((1, 0), (0, 1)), f"BTS status at {line}")
                    status, value = ("cancelled" if pair[0] else "diverted"), ""
                key = flight_key([day, car, num, org, dst, dep])
                check(key not in records, f"Duplicate BTS key {key}")
                records[key] = (status, value)
    equal(len(records), N, "BTS keys")
    seen = set()
    for line, r in rows(PROCESSED / "flights_2025_01.csv", BASE):
        k = flight_key(r)
        check(k not in seen and r[0] in DAYS and records.get(k) == tuple(r[6:]),
              f"Extract line {line} differs from BTS or repeats {k}")
        seen.add(k)
    equal(len(seen), N, "Extract count")
    passed("BTS and extract | 539,747 unique scheduled flights")
    return records


def features(r):
    day, _, _, org, dst, dep, status, delay = r
    dow, h = DAYS[day], int(dep[:2])
    window = "morning" if 6 <= h <= 8 else "evening" if 17 <= h <= 19 else "other"
    complete = status in ("late", "on_time")
    band, severe, minutes = status, "", ""
    if complete:
        n = int(delay)
        band = ("early", "0-14", "15-29", "30-59", "60-119", "120+")[sum(
            n >= edge for edge in (0, 15, 30, 60, 120))]
        severe, minutes = int(n >= 60), n if n >= 15 else 0
    return list(map(str, [org + "-" + dst, dow, int(dow >= 6), h, window, int(complete),
                          *(int(status == s) for s in STATUSES), band, severe, minutes]))


def clean(source, with_db):
    # Count order: scheduled, on time, late, cancelled, diverted, 60+ min, late minutes.
    daily, routes = defaultdict(Counter), defaultdict(Counter)
    airport_day, network, pg_rows = Counter(), Counter(), set()
    for line, r in rows(PROCESSED / "flights_clean.csv", CLEAN):
        k, day, car, _, org, dst, _, status, delay = r[:9]
        if day not in DAYS or k != flight_key(r[1:9]) or source.pop(k, None) != (status, delay):
            raise ValueError(f"Clean line {line}: changed, unknown or repeated key {k}")
        want = features(r[1:9])
        if r[9:] != want:
            ix = next(i for i, v in enumerate(want) if r[9+i] != v)
            equal(r[9+ix], want[ix], f"Clean line {line} {CLEAN[9+ix]} ({k})")
        for bucket in (daily[day, car], routes[org, dst], network):
            bucket[status] += 1
            bucket["total"] += 1
        for bucket in (daily[day, car], network):
            bucket["severe"] += int(r[-2] or 0)
            bucket["minutes"] += int(r[-1] or 0)
        if org == "IAH" and day == "2025-01-21":
            airport_day[status] += 1
        if with_db:
            pg_rows.add(",".join(r))
    equal(len(source), 0, "BTS keys missing from clean data")
    equal(vector(network, True), [N, 424139, 98130, 16312, 1166, 33245, 6943994], "Outcomes")
    equal((len(daily), len(routes), len({o for o, _ in routes})), (434, 5649, 329), "Coverage")
    equal(airport_day, Counter(cancelled=272), "IAH Jan 21 zero completions")
    passed("Clean CSV | 22 columns | keys, outcomes, delay bands, time windows and null rules")
    return daily, routes, pg_rows


def vector(c, extra=False):
    counts = [c["total"], *(c[k] for k in STATUSES)]
    return counts + [c["severe"], c["minutes"]] if extra else counts


def rates(c):
    a = Fraction(c["on_time"], c["on_time"] + c["late"])
    b = Fraction(c["on_time"], c["total"])
    return a, b, a-b


def read_score(reader, expected, name):
    pending = dict(expected)
    for row in reader:
        equal(len(row), len(SCORE), name + " columns")
        car = row[0]
        check(car in pending, f"{name} duplicate or unknown carrier {car}")
        values = [float(x) if 6 <= i <= 8 else int(x) for i, x in enumerate(row[1:], 1)]
        equal(values, pending.pop(car), name + " " + car)
    check(not pending, f"{name} missing {sorted(pending)}")


def business(daily, routes):
    carriers, days, airports = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    for (day, car), c in daily.items():
        carriers[car].update(c)
        days[day].update(c)
    equal(set(days), set(DAYS), "January calendar")
    equal(len(carriers), 14, "Carrier count")
    net = sum(carriers.values(), Counter())
    equal([round(v*100, 2) for v in map(float, rates(net))], [81.21, 78.58, 2.63], "Network rates")
    equal(max(days, key=lambda d: rates(days[d])[2]), "2025-01-10", "Widest gap")
    equal(vector(days["2025-01-10"])[3:], [2856, 34], "January 10 disruptions")
    metrics = {car: rates(c) for car, c in carriers.items()}
    scores = {}
    for car, v in metrics.items():
        a, b = (1 + sum(w[i] > v[i] for w in metrics.values()) for i in (0, 1))
        scores[car] = vector(carriers[car]) + [round(float(x*100), 4) for x in v] + [a, b, a-b]
    read_score((r for _, r in rows(ROOT / "outputs/carrier_scorecard.csv", SCORE)), scores, "Scorecard")
    equal(sum(v[-1] != 0 for v in scores.values()), 8, "Rank changes")
    equal((scores["YX"][-3:], scores["DL"][-3:]), ([3, 5, -2], [9, 7, 2]), "Rank shifts")
    passed("Network | 81.21% vs 78.58% | 2.63 pp | 14/14 scorecards | 8 rank changes")

    pairs = {}
    for (o, d), c in routes.items():
        airports[o].update(c)
        rev = routes.get((d, o))
        if rev and min(c["total"], rev["total"]) >= 150:
            gap = Fraction(rev["on_time"], rev["total"]) - Fraction(c["on_time"], c["total"])
            if gap > 0:
                pairs[o, d] = gap
    volume = {o: c["cancelled"]+c["diverted"] for o, c in airports.items()}
    risk = {o: Fraction(volume[o], c["total"]) for o, c in airports.items() if c["total"] >= 1000}
    equal(max(volume.items(), key=itemgetter(1)), ("DFW", 1655), "Most disruptions")
    equal((max(risk, key=risk.get), round(float(risk["SAV"]*100), 2)), ("SAV", 10.83), "Highest risk")
    equal((len(pairs), max(pairs, key=pairs.get)), (550, ("BOS", "PBI")), "Route pairs")
    equal(round(float(max(pairs.values())*100), 2), 22.02, "BOS-PBI gap")
    passed("329 origins | 5,649 directional routes | 550 eligible unequal pairs | BOS-PBI 22.02 pp")
    return scores


def excel(daily):
    # Compare saved worksheet values. No Excel installation or automation required.
    with zipfile.ZipFile(ROOT / "excel/Flight_Reliability.xlsx") as z:
        def xml(path):
            return ET.fromstring(z.read(path))

        wb = xml("xl/workbook.xml")
        rels = {e.get("Id"): e.get("Target") for e in xml("xl/_rels/workbook.xml.rels")}
        paths = {}
        for sheet in wb.findall(".//{*}sheet"):
            rid = next(v for k, v in sheet.items() if k.endswith("}id"))
            path = rels[rid]
            paths[sheet.get("name")] = path.lstrip("/") if path.startswith("/") else "xl/" + path
        strings = []
        if "xl/sharedStrings.xml" in z.namelist():
            strings = ["".join(x.itertext()) for x in xml("xl/sharedStrings.xml").findall("{*}si")]

        def cells(sheet):
            result = {}
            for cell in xml(paths[sheet]).findall(".//{*}c"):
                v = cell.findtext("{*}v")
                if cell.get("t") == "s":
                    v = strings[int(v)]
                elif cell.get("t") == "inlineStr":
                    v = "".join(cell.itertext())
                if v is not None:
                    result[cell.get("r")] = v
            return result

        source = cells("Source")
        pending = dict(daily)
        for i in range(8, 442):
            day = date(1899, 12, 30) + timedelta(days=int(source[f"B{i}"]))
            key = day.isoformat(), source[f"C{i}"]
            check(key in pending, f"Excel Source row {i}: duplicate or unknown {key}")
            counts = [int(source[f"{letter}{i}"]) for letter in "DEFGHIJ"]
            equal(counts, vector(pending.pop(key), True), f"Excel Source row {i}")
            equal(source[f"K{i}"], "Weekend" if day.weekday() >= 5 else "Weekday", f"Day type {i}")
        checks = cells("Checks")
        for i in range(8, 22):
            equal(checks.get(f"F{i}"), "OK", f"Excel Checks F{i}")
        pivot = cells("Pivot")
        equal([int(pivot[c + "24"]) for c in "CDE"], [13001, 3311, 16312], "Excel pivot totals")
    passed("Excel | 434 carrier-days | 14 saved checks | cancellation pivot")


def powerbi(daily, routes):
    # PBIP models can be saved as model.bim or as TMDL after editing in Desktop.
    def read(path):
        return json.loads(path.read_text(encoding="utf-8-sig"))

    folder = ROOT / "powerbi"
    entry = read(folder / "FlightReliability.pbip")
    report = folder / entry["artifacts"][0]["report"]["path"]
    model = report / read(report / "definition.pbir")["datasetReference"]["byPath"]["path"]
    pages = report / "definition/pages"
    ids = read(pages / "pages.json")["pageOrder"]
    names = [read(pages / pid / "page.json")["displayName"] for pid in ids]
    equal(names, ["Network Overview", "Carrier Rankings", "Airport & Route Risk"], "Report pages")
    for pid in ids:
        visuals = [read(p) for p in (pages / pid / "visuals").glob("*/visual.json")]
        check(any("query" in v.get("visual", {}) for v in visuals), f"Empty report page {pid}")

    if (model / "model.bim").is_file():
        m = read(model / "model.bim")["model"]
        queries = [x["expression"] for x in m["expressions"]]
        queries += [p["source"]["expression"] for t in m["tables"] for p in t["partitions"]]
        text = "\n".join(q if isinstance(q, str) else "\n".join(q) for q in queries)
    else:
        text = "\n".join(p.read_text(encoding="utf-8-sig") for p in (model / "definition").rglob("*.tmdl"))
    snapshots = re.findall(r"Snapshot\s*=\s*Text\.Combine\(\s*\{(.*?)\}\s*\)", text, re.S)
    equal(len(snapshots), 2, "Power BI embedded snapshots")
    decoded = []
    for snapshot in snapshots:
        payload = "".join(re.findall(r'"([A-Za-z0-9+/=]+)"', snapshot))
        decoded.append(json.loads(zlib.decompress(base64.b64decode(payload, validate=True), -15)))
    for records, target in zip(sorted(decoded, key=len), (daily, routes)):
        pending = dict(target)
        equal(len(records), len(target), "Power BI snapshot size")
        for a, b, *counts in records:
            check((a, b) in pending, f"Power BI unknown or repeated key {a}, {b}")
            equal(counts, vector(pending.pop((a, b))), f"Power BI {a}, {b}")
    passed("Power BI | 3 pages | embedded counts for 434 carrier-days and 5,649 routes")


# CSV exports share one repeatable-read snapshot. No DDL, inserts or password storage.
PG_QUERIES = [
    "SELECT " + ",".join(CLEAN) + " FROM ops.flights",
    """SELECT carrier,scheduled,on_time,late,cancelled,diverted,round(completed_otp_pct,4),
       round(scheduled_otp_pct,4),round(gap_pp,4),completed_rank,scheduled_rank,places_gained
       FROM ops.v_carrier_ranking""",
    """SELECT level_name, sum(scheduled), sum(on_time), sum(late), sum(cancelled), sum(diverted),
       sum(severe), sum(late_minutes) FROM ops.v_performance GROUP BY level_name""",
    """SELECT scheduled, completed, completed_otp_pct IS NULL, scheduled_otp_pct=0
       FROM ops.v_performance WHERE level_name='airport_day' AND origin='IAH'
       AND flight_date=DATE '2025-01-21'""",
]


def check_export(reader, pg_rows, scores):
    for i in range(N):
        row = next(reader, [])
        line = ",".join(row)
        if len(row) != len(CLEAN) or line not in pg_rows:
            raise ValueError(f"PostgreSQL row {i+1} differs or repeats: {row[:1]}")
        pg_rows.remove(line)
    equal(len(pg_rows), 0, "Unmatched PostgreSQL rows")
    read_score((next(reader, []) for _ in range(14)), scores, "PostgreSQL ranks")
    levels = {"network", "day", "carrier", "airport", "airport_day", "route"}
    for _ in range(6):
        level, *counts = next(reader, [])
        check(level in levels, f"Unexpected rollup {level}")
        levels.remove(level)
        equal(list(map(int, counts)), [N, 424139, 98130, 16312, 1166, 33245, 6943994], level)
    equal(next(reader, []), ["272", "0", "t", "t"], "IAH zero-completion rates")
    equal(next(reader, None), None, "Unexpected extra PostgreSQL data")
    passed("PostgreSQL | 539,747 rows x 22 fields | 14 carriers | 6 rollups | zero completions")


def postgres(pg_rows, scores):
    exe = shutil.which("psql")
    if not exe and os.name == "nt":
        exe = Path(os.getenv("ProgramFiles", r"C:\Program Files")) / "PostgreSQL/19/bin/psql.exe"
    check(exe and Path(exe).is_file(), "Cannot find psql. Add PostgreSQL bin to PATH.")
    args = [str(exe), "-X", "-q", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-p", "5432",
            "-U", "flight_owner", "-d", "on_time_illusion",
            "-c", "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY",
            "-c", "SET LOCAL datestyle = 'ISO, YMD'", "-c", "SET LOCAL statement_timeout = '3min'"]
    for query in PG_QUERIES:
        args.extend(["-c", f"COPY ({query}) TO STDOUT WITH (FORMAT CSV, ENCODING 'UTF8')"])
    args.extend(["-c", "COMMIT"])
    print("[RUN] PostgreSQL read-only | enter flight_owner password if prompted", flush=True)
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", newline="") as out:
        subprocess.run(args, stdout=out, check=True, env={**os.environ, "PGCONNECT_TIMEOUT": "10"})
        out.seek(0)
        check_export(csv.reader(out, strict=True), pg_rows, scores)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres", action="store_true", help="Also validate the local database with psql")
    args = parser.parse_args()
    start = time.monotonic()
    print("[RUN] January 2025 | checking BTS records and local files", flush=True)
    daily, routes, pg_rows = clean(read_source(), args.postgres)
    scores = business(daily, routes)
    excel(daily)
    powerbi(daily, routes)
    if args.postgres:
        postgres(pg_rows, scores)
    scope = "files + PostgreSQL" if args.postgres else "files only (PostgreSQL skipped)"
    print(f"STEP 11 PASS | {scope} | {time.monotonic()-start:.1f}s")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, IndexError, StopIteration, zipfile.BadZipFile,
            csv.Error, ET.ParseError, zlib.error, subprocess.CalledProcessError) as exc:
        print(f"[FAIL] {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
