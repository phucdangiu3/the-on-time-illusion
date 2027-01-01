# What changes when every scheduled flight counts?

[Project overview](../README.md) · [Queries Q01–Q12](../sql/01_flight_analysis.sql) · [Carrier rankings](carrier-rankings.webp) · [Airport and route risk](airport-route-risk.webp)

The January 2025 extract covers 539,747 scheduled US domestic flights. For an operations review, put schedule reliability first and show completed-flight punctuality next to it. The difference tells the team how much the exclusion of disrupted flights affects the headline rate.

## 1. What the headline leaves out

**Q01, Q03 and Q10.** The four outcomes below partition the schedule. A diverted flight stays in the diverted group even if it later reaches the intended airport.

| Outcome | Flights | In completed denominator | In scheduled denominator |
|---|---:|:---:|:---:|
| Arrived less than 15 minutes late | 424,139 | Yes | Yes |
| Arrived at least 15 minutes late | 98,130 | Yes | Yes |
| Cancelled | 16,312 | No | Yes |
| Diverted | 1,166 | No | Yes |
| **Denominator totals** | **539,747** | **522,269** | **539,747** |

The same 424,139 on-time arrivals produce 81.21% on completed flights and 78.58% on the schedule. The 17,478 disruptions represent **3.24% of scheduled flights**. The difference between punctuality measures is **2.63 percentage points (pp)**. These numbers answer different questions.

The largest daily gap occurred on **January 10**. Of 17,873 flights, 2,856 were cancelled and 34 were diverted. The rates were 70.65% and 59.22%. The gap was 11.42 pp when calculated before rounding.

At IAH on January 21, all 272 scheduled departures were cancelled. Schedule reliability was 0%. Completed-flight punctuality was undefined because no flight completed. Leave the latter blank and retain the airport-day in disruption reporting.

## 2. Why eight carriers changed rank

**Q05–Q07.** Each ranking compares all 14 reporting carriers using unrounded rates. A positive change is the number of positions gained when the denominator expands to include every scheduled flight.

| Carrier | Scheduled | Cancelled | Diverted | Completed rate | Schedule rate | Rank change |
|---|---:|---:|---:|---:|---:|---|
| YX | 27,833 | 1,119 | 31 | 83.98% | 80.51% | 3 → 5 |
| DL | 76,306 | 2,137 | 144 | 80.68% | 78.27% | 9 → 7 |
| OH | 21,094 | 1,899 | 44 | 74.52% | 67.65% | 13 → 14 |
| F9 | 15,526 | 392 | 24 | 74.02% | 72.04% | 14 → 13 |

YX recorded 22,409 on-time arrivals. Adding 1,150 disruptions to its denominator put it behind AS and UA. DL gained two places as AA and MQ each experienced a larger rate drop. Five carrier pairs reversed order across the two rankings.

OH had the widest rate gap. Its 6.864 pp difference splits into 6.709 pp associated with cancellations and 0.155 pp with diversions. For each component, multiply completed-flight punctuality by that outcome's share of the schedule. This arithmetic explains the rate change. It does not identify what caused a flight to be cancelled.

**Decision.** Publish the counts alongside both ranks. When a carrier moves, compare the same routes and departure windows before drawing conclusions about operational performance.

## 3. Where to allocate support

**Q08–Q12.** Volume estimates workload. Rate measures how frequently a disruption occurred.

| Origin | Scheduled departures | Disrupted | Disruption rate |
|---|---:|---:|---:|
| DFW | 25,124 | 1,655 | 6.59% |
| DCA | 11,734 | 1,115 | 9.50% |
| MSY | 4,207 | 425 | 10.10% |
| SAV | 1,357 | 147 | 10.83% |

DFW accounted for 9.47% of network disruptions. Its January 9 departures alone included 755 cancellations and two diversions. Review staffing and rebooking capacity for peak days. SAV led the rate ranking among airports with at least 1,000 scheduled departures. Check how its disruptions cluster by day and route before changing resources permanently.

**Route screening.** At a minimum of 150 scheduled flights per direction, CHS to DCA and DCA to CHS both had 31 disruptions in 166 flights (18.67%). Their schedule reliability rates differed because of late arrivals.

For directional comparisons, both legs must meet the volume threshold. The query keeps the lower-rate direction once and excludes equal rates, leaving 550 pairs.

| Lower-rate direction | Flights | On schedule | Reverse flights | Reverse rate | Difference |
|---|---:|---:|---:|---:|---:|
| BOS to PBI | 238 | 57.56% | 240 | 79.58% | 22.02 pp |
| HSV to DFW | 176 | 50.57% | 176 | 70.45% | 19.89 pp |
| BOS to MCO | 423 | 66.90% | 422 | 86.02% | 19.12 pp |

Prioritize BOS to PBI for a review of departure timing and inbound aircraft delays. A combined round-trip average would hide which leg deserves attention.

## 4. How to interpret time of day and delay severity

**Q02 and Q04.** Arrivals at least 60 minutes late accounted for **33.88% of late flights** (33,245 of 98,130) and **71.38% of late minutes** (4,956,664 of 6,943,994). Late minutes include the entire arrival delay for flights at least 15 minutes late. Track minutes alongside incident counts so a small number of long delays remain visible.

The morning window covers 06:00–08:59 and the evening window 17:00–19:59, using scheduled local departure time. The unadjusted rates were 82.84% and 74.87% across 208,951 flights. To reduce differences in route mix, Q04 compares the same reporting carrier on the same directional route and weights both windows by the group's combined flight volume.

| Minimum flights per window | Groups | Flights | Coverage of the two windows | Morning | Evening | Gap |
|---:|---:|---:|---:|---:|---:|---:|
| 10 | 1,699 | 116,059 | 55.54% | 83.65% | 75.33% | 8.33 pp |
| 20 | 1,388 | 102,390 | 49.00% | 83.70% | 75.59% | 8.12 pp |
| 30 | 694 | 61,695 | 29.53% | 83.90% | 75.54% | 8.36 pp |

The gap stayed above eight points at all three thresholds, but the strictest comparison covered less than a third of flights in these windows. Test whether the pattern persists across seasons and comparable weather before changing schedules.

## Interpretation limits

These results describe one month of reporting-carrier operations. Each flight receives equal weight. Passenger counts, connection losses and financial impact cannot be inferred from these records. The volume thresholds reduce exposure to small samples but do not establish statistical significance. Differences use unrounded values and can vary by 0.01 pp from subtraction of displayed rates.

[Source archive](https://transtats.bts.gov/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2025_1.zip) · [EDA and sensitivity checks](../notebooks/01_Flight_Profiling_EDA.ipynb) · [Cleaning rules](../notebooks/02_Flight_Cleaning_Features.ipynb) · [Automated reconciliation](../scripts/check_quality.py)
