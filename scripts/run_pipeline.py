"""Rebuild the January 2025 analysis from any working directory.

Default: run Python, both notebooks, PostgreSQL and cross-tool verification.
Use --files-only to run without PostgreSQL. Source notebooks are never saved.
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOOKS = {
    "01_Flight_Profiling_EDA.ipynb": "STEPS 3-4 PASS",
    "02_Flight_Cleaning_Features.ipynb": "STEP 5 PASS",
}
SQL = "sql/01_flight_analysis.sql"


def notebook(name):
    """Execute the original cells in a fresh IPython process without a kernel server."""
    import nbformat
    from IPython.core.interactiveshell import InteractiveShell
    from IPython.utils.capture import capture_output
    from matplotlib_inline.backend_inline import configure_inline_support

    book = nbformat.read(ROOT / "notebooks" / name, as_version=4)
    nbformat.validate(book)
    shell = InteractiveShell.instance()
    configure_inline_support(shell, "module://matplotlib_inline.backend_inline")
    found = False
    for number, cell in enumerate(book.cells, 1):
        if cell.cell_type != "code":
            continue
        with capture_output() as output:
            result = shell.run_cell(cell.source, store_history=False)
        if output.stderr:
            print(output.stderr, file=sys.stderr)
        if not result.success:
            print(f"{name} failed in cell {number}", file=sys.stderr)
            result.raise_error()
        for line in output.stdout.splitlines():
            if line.startswith(BOOKS[name]):
                print(line)
                found = True
    if not found:
        raise RuntimeError(f"{name} never printed its completion marker")


def run(label, *args):
    print(f"\n[RUN] {label}", flush=True)
    start = time.monotonic()
    subprocess.run(args, cwd=ROOT, check=True)
    print(f"[OK]  {label} | {time.monotonic()-start:.1f}s", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files-only", action="store_true", help="Skip database load and checks")
    parser.add_argument("--notebook", choices=BOOKS, help=argparse.SUPPRESS)
    opts = parser.parse_args()
    if opts.notebook:
        notebook(opts.notebook)
        return

    start = time.monotonic()
    required = ["scripts/prepare_flights.py", "scripts/check_quality.py", "excel/Flight_Reliability.xlsx",
                "powerbi/FlightReliability.pbip", *("notebooks/" + name for name in BOOKS)]
    if not opts.files_only:
        required.append(SQL)
        if os.name == "nt" and not shutil.which("psql"):
            pg = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PostgreSQL/19/bin"
            os.environ["PATH"] = str(pg) + os.pathsep + os.environ.get("PATH", "")
        if not shutil.which("psql"):
            raise FileNotFoundError("Add psql to PATH or pass --files-only")
    for name in required:
        if not (ROOT / name).is_file():
            raise FileNotFoundError(f"Missing project file: {name}")

    # Child process output must also work on Windows consoles and redirected logs.
    os.environ.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
                      PGCONNECT_TIMEOUT="10", MPLBACKEND="module://matplotlib_inline.backend_inline")
    py = sys.executable
    run("BTS extract and carrier scorecard", py, "scripts/prepare_flights.py")
    for name in BOOKS:
        run(name, py, "scripts/run_pipeline.py", "--notebook", name)
    qa = [py, "scripts/check_quality.py"]
    if not opts.files_only:
        run("PostgreSQL load and Q01-Q12", "psql", "-X", "-h", "127.0.0.1", "-p", "5432",
            "-U", "flight_owner", "-d", "on_time_illusion", "-v", "ON_ERROR_STOP=1",
            "-P", "pager=off", "-f", SQL)
        qa.append("--postgres")
    run("Data quality and report reconciliation", *qa)
    scope = "files only, PostgreSQL skipped" if opts.files_only else "files + PostgreSQL + Q01-Q12"
    print(f"\nPIPELINE PASS | {scope} | {time.monotonic()-start:.1f}s")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        sys.exit(1)
