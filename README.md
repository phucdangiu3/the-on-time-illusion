# The On-Time Illusion

[![Flight reliability checks](https://github.com/phucdangiu3/the-on-time-illusion/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/phucdangiu3/the-on-time-illusion/actions/workflows/quality.yml)

[Findings](docs/findings.md) · [SQL analysis](sql/01_flight_analysis.sql) · [Excel workbook](excel/Flight_Reliability.xlsx) · [Power BI project](powerbi/FlightReliability.pbip)

**Eight of 14 US reporting carriers changed rank when cancellations and diversions counted.** In January 2025, 424,139 flights arrived on time. That was **81.21%** of completed flights and **78.58%** of all scheduled flights. The 2.63 percentage point gap comes entirely from changing the denominator.

![Network overview showing the two on-time rates and daily counts of cancelled and diverted flights](docs/network-overview.webp)

## Which metric should an operations team use?

Use **schedule reliability** to track the chance that a scheduled flight arrives on time. Pair it with **completed-flight punctuality** to isolate delays among flights that reached their intended destination without a diversion.

| January 2025 | On-time arrivals | Flights counted | Rate |
|---|---:|---:|---:|
| Completed-flight punctuality | 424,139 | 522,269 | 81.21% |
| Schedule reliability | 424,139 | 539,747 | 78.58% |

The schedule includes 16,312 cancellations and 1,166 diversions. An arrival exactly 15 minutes late counts as late. Each flight carries equal weight.

## Decisions the dashboard supports

| Decision | Evidence | Next action |
|---|---|---|
| Review carrier rankings | YX fell from 3rd to 5th. DL rose from 9th to 7th even as its rate fell. | Show both ranks and the underlying counts in monthly reviews. |
| Allocate disruption support | DFW had 1,655 disruptions. SAV had the highest rate, 10.83%, among origins with at least 1,000 departures. | Use volume to plan workload and rate to prioritize investigation. |
| Investigate routes | BOS to PBI reached 57.56% schedule reliability. The return direction reached 79.58%. | Compare departure windows and disruption dates in each direction. |

<details>
<summary><strong>View carrier rankings</strong></summary>

![Carrier rankings and rate gaps for all 14 reporting carriers](docs/carrier-rankings.webp)

</details>

<details>
<summary><strong>View airport and route risk</strong></summary>

![Airport volume, disruption rates and directional route comparisons](docs/airport-route-risk.webp)

</details>

Open the [full analysis](docs/findings.md) for the morning versus evening comparison, delay severity and limitations. January alone cannot establish year-round performance or the cause of a disruption.

## Explore the work

| Artifact | What to inspect |
|---|---|
| [Profiling and EDA](notebooks/01_Flight_Profiling_EDA.ipynb) | Duplicate keys, missing arrival delays and matched carrier-route comparisons |
| [Cleaning and feature engineering](notebooks/02_Flight_Cleaning_Features.ipynb) | Mutually exclusive flight outcomes, departure windows and delay bands |
| [PostgreSQL](sql/01_flight_analysis.sql) | One flight table, six aggregation levels, ranking windows and 12 business queries |
| [Excel](excel/Flight_Reliability.xlsx) | Select a carrier in `Overview!C5`. The PivotTable and checks retain network scope. |
| [Power BI](powerbi/) | Download the whole project and open `FlightReliability.pbip` in Power BI Desktop. Select **Home → Refresh** to load the embedded counts. |
| [Automated checks](scripts/check_quality.py) | Reconcile the BTS source, CSV files, PostgreSQL rows and saved report data. |

## Data flow

![BTS to Python and two notebooks, followed by PostgreSQL, Excel, Power BI and automated checks](docs/architecture.svg)

The [US Bureau of Transportation Statistics](https://www.bts.gov/explore-topics-and-geography/topics/airline-time-performance-and-causes-flight-delays) publishes the [January 2025 reporting carrier archive](https://transtats.bts.gov/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2025_1.zip). This analysis covers 31 days, 329 origin airports and 5,649 directional routes. The source ZIP and generated CSVs stay outside Git.

## Reproduce the analysis

Use Python 3.12. From the repository root in Windows PowerShell, run the file-based pipeline first if you only need the notebooks and report checks.

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py scripts/run_pipeline.py --files-only
```

The [runner](scripts/run_pipeline.py) downloads the BTS archive on first use and reuses it from `data/raw/`. If BTS is temporarily unavailable, place the original ZIP there with its published filename. Each notebook runs in a fresh Python process. The checked-in notebooks and dashboard files stay unchanged.

### Include PostgreSQL

Use PostgreSQL 15 or later on `127.0.0.1:5432` with `psql` on PATH. If you installed PostgreSQL 19 in its default Windows directory, the following block sets PATH for this session. Run the setup command once as the local administrator and choose a separate password for `flight_owner`.

```powershell
$env:Path = "C:\Program Files\PostgreSQL\19\bin;$env:Path"
psql -X -h 127.0.0.1 -p 5432 -U postgres -d postgres -v ON_ERROR_STOP=1 -v setup=1 -f sql/01_flight_analysis.sql
```

Run the full pipeline with one command after setup.

```powershell
& .\.venv\Scripts\python.exe scripts/run_pipeline.py
```

The SQL step loads an empty table or verifies that the existing records match. It stops on data drift. The final check compares all 22 fields per flight, 14 carrier scores and six SQL rollups against the January baseline. A successful run ends with `PIPELINE PASS | files + PostgreSQL + Q01-Q12`.

The [GitHub Actions workflow](.github/workflows/quality.yml) runs the full pipeline on pushes to `main`, pull requests targeting `main` and manual runs. It uses a temporary database on the runner. The checks read stored Excel values and embedded Power BI data. They do not recalculate Excel formulas or execute DAX in Desktop.
