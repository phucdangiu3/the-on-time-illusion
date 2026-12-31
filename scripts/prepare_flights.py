"""Rebuild the January 2025 flight extract and reporting-carrier scorecard."""
import csv
import io
import shutil
import urllib.request
import zipfile
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from operator import itemgetter
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_COUNT = 539_747
SOURCE = "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2025_1.zip"
ARCHIVE = ROOT / "data" / "raw" / SOURCE
DETAIL = ROOT / "data" / "processed" / "flights_2025_01.csv"
SCORE = ROOT / "outputs" / "carrier_scorecard.csv"
FIELDS = ("FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline",
          "Origin", "Dest", "CRSDepTime", "Cancelled", "Diverted", "ArrDelay", "ArrDel15")
STATUSES = ("on_time", "late", "cancelled", "diverted")


def fetch():
    if ARCHIVE.is_file():
        print("Using cached", ARCHIVE.name)
        return
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=ARCHIVE.parent) as folder:
        tmp = Path(folder) / SOURCE
        for host in ("transtats.bts.gov", "www.transtats.bts.gov"):
            url = f"https://{host}/PREZIP/{SOURCE}"
            try:
                print("Downloading", url, flush=True)
                with urllib.request.urlopen(url, timeout=120) as response, tmp.open("wb") as out:
                    shutil.copyfileobj(response, out)
                if not zipfile.is_zipfile(tmp):
                    raise ValueError("Incomplete download or unexpected format")
                tmp.replace(ARCHIVE)
                return
            except (OSError, ValueError) as error:
                print(host, error)
    raise SystemExit(f"Download the BTS ZIP manually to {ARCHIVE} and rerun.")


def classify(cancelled, diverted, delay, flag):
    pair = (float(cancelled), float(diverted))
    if pair == (1, 0):
        return "cancelled"
    if pair == (0, 1):
        return "diverted"
    if pair != (0, 0) or not delay or not flag:
        raise ValueError("Inconsistent status or missing arrival outcome")
    minutes = float(delay)
    if not minutes.is_integer() or float(flag) != int(minutes >= 15):
        raise ValueError("Invalid delay or ArrDel15 mismatch")
    return "late" if minutes >= 15 else "on_time"


def extract(target):
    counts = defaultdict(Counter)
    days = set()
    with zipfile.ZipFile(ARCHIVE) as archive, target.open("w", newline="", encoding="utf-8") as out:
        [member] = [s for s in archive.namelist() if s.lower().endswith(".csv")]
        writer = csv.writer(out)
        writer.writerow(["flight_date", "carrier", "flight_no", "origin", "destination",
                         "scheduled_departure", "status", "arrival_delay_min"])
        with io.TextIOWrapper(archive.open(member), encoding="utf-8-sig", newline="") as src:
            reader = csv.reader(src)
            header = next(reader)
            select = itemgetter(*(header.index(key) for key in FIELDS))
            for line, row in enumerate(reader, 2):
                day, carrier, number, origin, dest, dep, cancel, divert, delay, flag = select(row)
                if not all((carrier, number, origin, dest, dep)):
                    raise ValueError(f"Missing flight attributes at row {line}")
                try:
                    status = classify(cancel, divert, delay, flag)
                except ValueError as exc:
                    raise ValueError(f"Row {line}: {exc}") from exc
                days.add(day)
                counts[carrier][status] += 1
                writer.writerow([day, carrier, number, origin, dest, dep, status,
                                 int(float(delay)) if status in ("on_time", "late") else ""])
    if days != {date(2025, 1, i).isoformat() for i in range(1, 32)}:
        raise ValueError("Expected all 31 dates in January 2025")
    return counts


def scorecard(counts, target):
    # Use unrounded fractions so display rounding cannot change ranks.
    completed = {k: Fraction(c["on_time"], c["on_time"] + c["late"]) for k, c in counts.items()}
    scheduled = {k: Fraction(c["on_time"], c.total()) for k, c in counts.items()}

    def rank(rates, k):
        return 1 + sum(rate > rates[k] for rate in rates.values())

    with target.open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.writer(out)
        writer.writerow(["carrier", "scheduled", *STATUSES, "completed_otp_pct",
                         "scheduled_otp_pct", "gap_pp", "completed_rank", "scheduled_rank",
                         "places_gained"])
        for k in sorted(counts, key=lambda key: (-scheduled[key], key)):
            c = counts[k]
            a, b = completed[k], scheduled[k]
            r1, r2 = rank(completed, k), rank(scheduled, k)
            writer.writerow([k, c.total(), *(c[s] for s in STATUSES),
                             *(round(float(x * 100), 4) for x in (a, b, a-b)), r1, r2, r1-r2])


def main():
    fetch()
    DETAIL.parent.mkdir(parents=True, exist_ok=True)
    SCORE.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=ROOT) as folder:
        detail, scores = Path(folder) / DETAIL.name, Path(folder) / SCORE.name
        counts = extract(detail)
        total = sum(counts.values(), Counter())
        if total.total() != EXPECTED_COUNT:
            raise ValueError(f"BTS snapshot changed. Review the new row count: {total.total():,}")
        scorecard(counts, scores)
        detail.replace(DETAIL)
        scores.replace(SCORE)
    print(" | ".join(f"{name}={total[name]:,}" for name in STATUSES))
    print(f"On time among completed flights: {total['on_time']/(total['on_time']+total['late']):.2%}")
    print(f"On time among scheduled flights: {total['on_time']/total.total():.2%}")
    print(f"PASS | {total.total():,} flights | {len(counts)} carriers | 31 days")
    print(SCORE.relative_to(ROOT))


if __name__ == "__main__":
    main()
