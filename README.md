# The On-Time Illusion

**Which carriers change rank when cancellations and diversions count against the schedule?**

In January 2025, **424,139** flights arrived on time without a diversion. Those same arrivals represent **81.21%** of completed, non-diverted flights and **78.58%** of all scheduled flights in the extract. The difference comes from 16,312 cancellations and 1,166 diversions.

## Why the ranking changes

Reporting carrier **YX** ranks third among completed flights and fifth across the schedule. It recorded 22,409 on-time arrivals. Counting its 1,119 cancellations and 31 diversions in the denominator changes the rate from 83.98% to 80.51%.

| Reporting carrier | Among completed flights | Across the schedule | Rank change |
|---|---:|---:|---:|
| YX | 83.98% | 80.51% | 3 → 5 |
| DL | 80.68% | 78.27% | 9 → 7 |
| OH | 74.52% | 67.65% | 13 → 14 |

**Operational use.** Track schedule reliability alongside punctuality. Review cancellations and diversions separately before prioritizing a carrier or airport for investigation. DL moves up two places even though its rate falls, because other carriers lose more ground.

## Metric definitions

The [Bureau of Transportation Statistics](https://www.bts.gov/explore-topics-and-geography/topics/airline-time-performance-and-causes-flight-delays) measures arrival at the gate. A delay of exactly 15 minutes counts as late.

| Metric | Calculation |
|---|---|
| Completed-flight punctuality | On-time arrivals ÷ (on-time arrivals + late arrivals) |
| Schedule reliability | On-time arrivals ÷ all scheduled flights |
| Gap in percentage points | Completed-flight punctuality minus schedule reliability, multiplied by 100 |
| Places gained | Completed-flight rank minus schedule rank |

These are two analytical views of the same month. Both use the same numerator and count each reported flight once. A diverted flight stays in its own category even if it eventually reaches the intended airport. Ranks use unrounded rates across all 14 reporting carriers. Rates in the scorecard use a 0–100 scale. For an overall rate, divide the summed counts.

## Reproduce

Use Python 3.10 or later. The script uses only the standard library.

```powershell
python scripts/prepare_flights.py
```

The script reads the [BTS January 2025 reporting carrier archive](https://transtats.bts.gov/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2025_1.zip) from `data/raw/` or downloads it automatically. It verifies the 31 dates and 539,747 rows, checks status flags, and compares arrival delays with the BTS delay indicator.

| Local file | Use |
|---|---|
| `data/processed/flights_2025_01.csv` | Flight-level data for airport, route and time-of-day analysis |
| `outputs/carrier_scorecard.csv` | One row per carrier with outcome counts, rates and ranks |

Git excludes downloaded data and generated outputs. In Excel, import the flight CSV through Power Query and keep the scheduled departure field as text to preserve leading zeros.

## Scope

This is a one-month comparison of reported US domestic flights. Every flight has equal weight. Route mix, airport exposure, weather and passenger volume can differ by carrier. A useful next check is to compare carriers serving the same routes at similar departure times.
