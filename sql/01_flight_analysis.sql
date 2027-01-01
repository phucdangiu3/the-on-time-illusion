-- THE ON-TIME ILLUSION  |  US domestic operations, January 2025
-- Steps 6-8. Run with psql 15+ from the repository root (client-side CSV import).
-- First use: psql -X -U postgres -d postgres -v setup=1 -f sql/01_flight_analysis.sql
-- Analysis:  psql -X -U flight_owner -d on_time_illusion -f sql/01_flight_analysis.sql
-- Requires data/processed/flights_clean.csv and outputs/carrier_scorecard.csv.
-- The preparation script and notebook 02 generate these files locally.
\set ON_ERROR_STOP on
\pset pager off
\pset null 'N/A'

\if :{?setup}
-- Create only missing project objects. Leave existing roles and passwords untouched.
DO $setup$
BEGIN
  IF current_database() <> 'postgres' OR current_user <> 'postgres' THEN
    RAISE EXCEPTION 'Setup requires postgres on the postgres maintenance database';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'flight_owner'
             AND (NOT rolcanlogin OR rolsuper OR rolcreatedb OR rolcreaterole
                  OR rolreplication OR rolbypassrls)) THEN
    RAISE EXCEPTION 'Existing flight_owner role has unexpected attributes';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_database WHERE datname = 'on_time_illusion'
             AND pg_get_userbyid(datdba) <> 'flight_owner') THEN
    RAISE EXCEPTION 'Existing database has a different owner';
  END IF;
END
$setup$;
SELECT NOT EXISTS (SELECT FROM pg_roles WHERE rolname='flight_owner') AS create_login
\gset
\if :create_login
BEGIN;
CREATE ROLE flight_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
\password flight_owner
COMMIT;
\endif
SELECT 'CREATE DATABASE on_time_illusion OWNER flight_owner'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname='on_time_illusion')
\gexec
\echo SETUP OK | on_time_illusion | flight_owner
\else

BEGIN;
SET LOCAL search_path = pg_catalog, pg_temp;
SET LOCAL lock_timeout = '10s';
SET LOCAL statement_timeout = '5min';
SET LOCAL datestyle = 'ISO, YMD';
SET LOCAL client_min_messages = warning;

DO $identity$
BEGIN
  IF current_database() <> 'on_time_illusion' OR current_user <> 'flight_owner'
     OR NOT EXISTS (SELECT FROM pg_database WHERE datname=current_database()
                    AND pg_get_userbyid(datdba)=current_user) THEN
    RAISE EXCEPTION 'Use flight_owner on on_time_illusion';
  END IF;
  IF EXISTS (SELECT FROM pg_namespace WHERE nspname='ops'
             AND pg_get_userbyid(nspowner) <> current_user) THEN
    RAISE EXCEPTION 'Unexpected ops schema owner';
  END IF;
END
$identity$;

\echo [6] Validate the flight extract and the Python scorecard
CREATE SCHEMA IF NOT EXISTS ops AUTHORIZATION flight_owner;

-- The grain is one scheduled departure. Times and flight numbers retain leading zeros.
CREATE TABLE IF NOT EXISTS ops.flights (
  flight_key text PRIMARY KEY,
  flight_date date NOT NULL CHECK (flight_date BETWEEN DATE '2025-01-01' AND DATE '2025-01-31'),
  carrier text NOT NULL CHECK (carrier ~ '^[A-Z0-9]{2}$'),
  flight_no text NOT NULL CHECK (flight_no ~ '^[0-9]{1,4}$'),
  origin text NOT NULL CHECK (origin ~ '^[A-Z]{3}$'),
  destination text NOT NULL CHECK (destination ~ '^[A-Z]{3}$' AND origin <> destination),
  scheduled_departure text NOT NULL CHECK (scheduled_departure ~ '^([01][0-9]|2[0-3])[0-5][0-9]$'),
  status text NOT NULL CHECK (status IN ('on_time','late','cancelled','diverted')),
  arrival_delay_min integer,
  route text NOT NULL CHECK (route = origin || '-' || destination),
  weekday_iso smallint NOT NULL CHECK (weekday_iso = extract(isodow FROM flight_date)),
  is_weekend smallint NOT NULL CHECK (is_weekend = (weekday_iso >= 6)::int),
  departure_hour smallint NOT NULL CHECK (departure_hour = left(scheduled_departure,2)::int),
  departure_window text NOT NULL CHECK (departure_window =
    CASE WHEN departure_hour BETWEEN 6 AND 8 THEN 'morning'
         WHEN departure_hour BETWEEN 17 AND 19 THEN 'evening' ELSE 'other' END),
  is_completed smallint NOT NULL CHECK (is_completed = (status IN ('on_time','late'))::int),
  is_on_time smallint NOT NULL CHECK (is_on_time = (status='on_time')::int),
  is_late smallint NOT NULL CHECK (is_late = (status='late')::int),
  is_cancelled smallint NOT NULL CHECK (is_cancelled = (status='cancelled')::int),
  is_diverted smallint NOT NULL CHECK (is_diverted = (status='diverted')::int),
  delay_band text NOT NULL,
  is_60plus smallint,
  late_minutes integer,
  CHECK (flight_key = to_char(flight_date,'YYYYMMDD') || '|' || carrier || '|' ||
         flight_no || '|' || origin || '|' || destination || '|' || scheduled_departure),
  CHECK ((arrival_delay_min IS NOT NULL) = (is_completed=1)),
  CHECK (is_completed=0 OR is_late=(arrival_delay_min>=15)::int),
  CHECK (is_60plus IS NOT DISTINCT FROM (arrival_delay_min>=60)::int),
  CHECK (late_minutes IS NOT DISTINCT FROM
         CASE WHEN is_completed=0 THEN NULL WHEN is_late=1 THEN arrival_delay_min ELSE 0 END),
  CHECK (delay_band = CASE WHEN is_completed=0 THEN status
         WHEN arrival_delay_min<0 THEN 'early' WHEN arrival_delay_min<15 THEN '0-14'
         WHEN arrival_delay_min<30 THEN '15-29' WHEN arrival_delay_min<60 THEN '30-59'
         WHEN arrival_delay_min<120 THEN '60-119' ELSE '120+' END)
);

CREATE TEMP TABLE batch (LIKE ops.flights INCLUDING CONSTRAINTS) ON COMMIT DROP;
\copy batch FROM 'data/processed/flights_clean.csv' WITH (FORMAT csv, HEADER MATCH, ENCODING 'UTF8')
ALTER TABLE batch ADD PRIMARY KEY (flight_key);
ANALYZE batch;

CREATE TEMP TABLE reference (
  carrier text PRIMARY KEY, scheduled bigint, on_time bigint, late bigint,
  cancelled bigint, diverted bigint, completed_otp_pct numeric, scheduled_otp_pct numeric,
  gap_pp numeric, completed_rank bigint, scheduled_rank bigint, places_gained bigint
) ON COMMIT DROP;
-- This CSV has a UTF-8 BOM on the header line. Check its field values below.
\copy reference FROM 'outputs/carrier_scorecard.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')

LOCK TABLE ops.flights IN SHARE ROW EXCLUSIVE MODE;
DO $load$
BEGIN
  IF NOT (SELECT count(*)=539747 AND count(DISTINCT carrier)=14
          AND count(DISTINCT flight_date)=31 AND count(DISTINCT origin)=329
          AND count(DISTINCT route)=5649 AND sum(is_on_time)=424139 AND sum(is_late)=98130
          AND sum(is_cancelled)=16312 AND sum(is_diverted)=1166 AND sum(is_60plus)=33245
          AND sum(late_minutes)=6943994 AND sum(late_minutes) FILTER (WHERE is_60plus=1)=4956664
          FROM batch) THEN
    RAISE EXCEPTION 'Snapshot does not match notebooks 01 and 02';
  END IF;

  IF NOT EXISTS (SELECT FROM ops.flights) THEN
    INSERT INTO ops.flights SELECT * FROM batch;
    RAISE INFO 'LOADED | 539,747 flights';
  ELSIF EXISTS (
    SELECT FROM batch b FULL JOIN ops.flights f USING (flight_key)
    WHERE b.flight_key IS NULL OR f.flight_key IS NULL OR b.* IS DISTINCT FROM f.*
  ) THEN
    RAISE EXCEPTION 'Stored rows differ from this extract. No existing data was replaced.';
  ELSE
    RAISE INFO 'UNCHANGED | 539,747 flights';
  END IF;
END
$load$;
ANALYZE ops.flights;

-- Each rollup level partitions the same flights. Select exactly one level before summing.
CREATE OR REPLACE VIEW ops.v_performance AS
WITH grouped AS (
  SELECT CASE WHEN carrier IS NOT NULL THEN 'carrier'
              WHEN destination IS NOT NULL THEN 'route'
              WHEN origin IS NOT NULL AND flight_date IS NOT NULL THEN 'airport_day'
              WHEN origin IS NOT NULL THEN 'airport'
              WHEN flight_date IS NOT NULL THEN 'day' ELSE 'network' END AS level_name,
         carrier, origin, destination, flight_date,
         count(*) AS scheduled, sum(is_completed) AS completed,
         sum(is_on_time) AS on_time, sum(is_late) AS late,
         sum(is_cancelled) AS cancelled, sum(is_diverted) AS diverted,
         sum(is_60plus) AS severe, sum(late_minutes) AS late_minutes
  FROM ops.flights
  GROUP BY GROUPING SETS ((),(carrier),(flight_date),(origin),(origin,destination),(origin,flight_date))
), rates AS (
  SELECT *, cancelled+diverted AS disrupted,
         100.0*on_time/nullif(completed,0) AS completed_otp_pct,
         100.0*on_time/scheduled AS scheduled_otp_pct,
         100.0*(cancelled+diverted)/scheduled AS disruption_pct
  FROM grouped
)
SELECT *, completed_otp_pct-scheduled_otp_pct AS gap_pp FROM rates;

-- Rank first, round only for presentation. A positive move means a better schedule rank.
CREATE OR REPLACE VIEW ops.v_carrier_ranking AS
WITH ranked AS (
  SELECT carrier, scheduled, on_time, late, cancelled, diverted,
         completed_otp_pct, scheduled_otp_pct, gap_pp,
         rank() OVER (ORDER BY completed_otp_pct DESC NULLS LAST) AS completed_rank,
         rank() OVER (ORDER BY scheduled_otp_pct DESC NULLS LAST) AS scheduled_rank
  FROM ops.v_performance WHERE level_name='carrier'
)
SELECT *, completed_rank-scheduled_rank AS places_gained FROM ranked;

-- Reuse one set of aggregates during the analytical run.
CREATE TEMP TABLE perf ON COMMIT DROP AS SELECT * FROM ops.v_performance;
CREATE TEMP TABLE ranks ON COMMIT DROP AS SELECT * FROM ops.v_carrier_ranking;

DO $reconcile$
BEGIN
  IF (SELECT count(*) FROM reference)<>14 OR (SELECT count(*) FROM ranks)<>14 OR EXISTS (
    SELECT FROM ranks a FULL JOIN reference b USING(carrier)
    WHERE (a.carrier,a.scheduled,a.on_time,a.late,a.cancelled,a.diverted,
           round(a.completed_otp_pct,4),round(a.scheduled_otp_pct,4),round(a.gap_pp,4),
           a.completed_rank,a.scheduled_rank,a.places_gained)
          IS DISTINCT FROM
          (b.carrier,b.scheduled,b.on_time,b.late,b.cancelled,b.diverted,
           b.completed_otp_pct,b.scheduled_otp_pct,b.gap_pp,
           b.completed_rank,b.scheduled_rank,b.places_gained)
  ) THEN RAISE EXCEPTION 'Carrier scorecard mismatch'; END IF;
  IF (SELECT count(DISTINCT level_name) FROM perf)<>6 OR EXISTS (
    SELECT FROM perf GROUP BY level_name
    HAVING sum(scheduled)<>539747 OR sum(on_time)<>424139 OR sum(disrupted)<>17478
  ) THEN RAISE EXCEPTION 'Rollup reconciliation failed'; END IF;
  IF NOT EXISTS (SELECT FROM perf WHERE level_name='airport_day'
    AND origin='IAH' AND flight_date=DATE '2025-01-21' AND scheduled=272
    AND cancelled=272 AND completed_otp_pct IS NULL AND scheduled_otp_pct=0)
    THEN RAISE EXCEPTION 'Zero-completion check failed'; END IF;
END
$reconcile$;

\echo Q01 | How much does excluding cancelled and diverted flights change punctuality?
SELECT scheduled, completed, on_time, late, cancelled, diverted,
       round(completed_otp_pct,2) AS completed_pct, round(scheduled_otp_pct,2) AS scheduled_pct,
       round(gap_pp,2) AS gap_pp
FROM perf WHERE level_name='network';

\echo Q02 | Which late arrivals account for the most delay minutes?
WITH bands AS (
  SELECT delay_band, count(*) AS flights, sum(late_minutes) AS minutes, min(late_minutes) AS start_min
  FROM ops.flights WHERE is_late=1 GROUP BY delay_band
)
SELECT delay_band, flights, round(100.0*flights/sum(flights) OVER (),2) AS late_flights_pct,
       minutes, round(100.0*minutes/sum(minutes) OVER (),2) AS late_minutes_pct
FROM bands ORDER BY start_min;

\echo Q03 | Which five dates had the widest gap between the two rates?
SELECT flight_date, scheduled, cancelled, diverted, round(completed_otp_pct,2) AS completed_pct,
       round(scheduled_otp_pct,2) AS scheduled_pct, round(gap_pp,2) AS gap_pp
FROM perf WHERE level_name='day' ORDER BY gap_pp DESC NULLS LAST, flight_date LIMIT 5;

-- Compare scheduled flights at local departure time within common carrier-route groups.
-- Volume weighting gives both windows the same route mix. This is descriptive.
\echo Q04 | Does the morning advantage persist at three minimum sample sizes?
CREATE TEMP TABLE windows_check ON COMMIT DROP AS
WITH grouped AS (
  SELECT carrier, route,
         count(*) FILTER (WHERE departure_window='morning') AS n_am,
         count(*) FILTER (WHERE departure_window='evening') AS n_pm,
         sum(is_on_time) FILTER (WHERE departure_window='morning') AS ok_am,
         sum(is_on_time) FILTER (WHERE departure_window='evening') AS ok_pm
  FROM ops.flights WHERE departure_window IN ('morning','evening')
  GROUP BY carrier, route
), eligible AS (
  SELECT t.min_n, g.*, n_am+n_pm AS weight
  FROM grouped g CROSS JOIN (VALUES (10),(20),(30)) AS t(min_n)
  WHERE least(n_am,n_pm)>=t.min_n
), weighted AS (
  SELECT min_n, count(*) AS groups_kept, sum(weight) AS flights,
         100.0*sum(weight)/(SELECT sum(n_am+n_pm) FROM grouped) AS coverage_pct,
         100.0*sum(weight*ok_am::numeric/n_am)/sum(weight) AS am_pct,
         100.0*sum(weight*ok_pm::numeric/n_pm)/sum(weight) AS pm_pct
  FROM eligible GROUP BY min_n
)
SELECT min_n, groups_kept, flights, round(coverage_pct,2) AS coverage_pct,
       round(am_pct,2) AS am_pct, round(pm_pct,2) AS pm_pct, round(am_pct-pm_pct,2) AS gap_pp
FROM weighted;
SELECT * FROM windows_check ORDER BY min_n;

\echo [7] KPI bias and carrier rankings
\echo Q05 | Which carriers change rank across denominators?
SELECT carrier, scheduled, cancelled, diverted, round(completed_otp_pct,2) AS completed_pct,
       round(scheduled_otp_pct,2) AS scheduled_pct, round(gap_pp,2) AS gap_pp,
       completed_rank, scheduled_rank, places_gained
FROM ranks ORDER BY scheduled_rank, carrier;

\echo Q06 | Which carrier pairs reverse order when disruptions count?
SELECT a.carrier AS ahead_on_completed, b.carrier AS ahead_on_schedule,
       round(a.completed_otp_pct-b.completed_otp_pct,3) AS prior_lead_pp,
       round(b.scheduled_otp_pct-a.scheduled_otp_pct,3) AS new_lead_pp
FROM ranks a JOIN ranks b ON a.completed_rank < b.completed_rank
                        AND a.scheduled_rank > b.scheduled_rank
ORDER BY new_lead_pp DESC, a.carrier, b.carrier;

-- Algebra: gap = completed OTP (in percent) * disrupted / scheduled.
-- Each component describes the denominator effect, not minutes or passenger harm.
\echo Q07 | How much of each large rate gap comes from cancellations vs diversions?
SELECT carrier, round(completed_otp_pct*cancelled/scheduled,3) AS cancellation_pp,
       round(completed_otp_pct*diverted/scheduled,3) AS diversion_pp,
       round(gap_pp,3) AS total_gap_pp
FROM ranks ORDER BY gap_pp DESC NULLS LAST, carrier LIMIT 5;

\echo [8] Origin airport and directional route risk
\echo Q08 | Where is the largest volume of cancelled or diverted departures?
SELECT origin, scheduled, cancelled, diverted, disrupted,
       round(disruption_pct,2) AS disrupted_pct,
       round(100.0*disrupted/sum(disrupted) OVER (),2) AS network_share_pct
FROM perf WHERE level_name='airport' ORDER BY disrupted DESC, origin LIMIT 10;

\echo Q09 | Where is disruption most frequent among airports with at least 1000 departures?
SELECT origin, scheduled, disrupted, round(disruption_pct,2) AS disrupted_pct,
       round(scheduled_otp_pct,2) AS scheduled_pct
FROM perf WHERE level_name='airport' AND scheduled>=1000
ORDER BY disruption_pct DESC, scheduled DESC, origin LIMIT 10;

\echo Q10 | Which airport-days had the most disruptions and when did no flight complete?
WITH days AS (
  SELECT *, row_number() OVER (ORDER BY disrupted DESC,origin,flight_date) AS volume_rank
  FROM perf WHERE level_name='airport_day'
)
SELECT origin, flight_date, scheduled, completed, cancelled, diverted,
       round(completed_otp_pct,2) AS completed_pct, round(scheduled_otp_pct,2) AS scheduled_pct
FROM days WHERE volume_rank<=6 OR (completed=0 AND scheduled>=50)
ORDER BY volume_rank;

\echo Q11 | Which directional routes have the highest disruption rate at 150 or more flights?
SELECT origin, destination, scheduled, cancelled, diverted,
       round(disruption_pct,2) AS disrupted_pct, round(scheduled_otp_pct,2) AS scheduled_pct,
       round(gap_pp,2) AS gap_pp
FROM perf WHERE level_name='route' AND scheduled>=150
ORDER BY disruption_pct DESC, scheduled DESC, origin, destination LIMIT 10;

-- Match both directions once. The scheduled volume floor applies independently to each leg.
\echo Q12 | Which routes have the largest reliability differences by direction?
SELECT a.origin || '-' || a.destination AS lower_direction,
       a.scheduled AS outbound_n, b.scheduled AS reverse_n,
       round(a.scheduled_otp_pct,2) AS outbound_pct,
       round(b.scheduled_otp_pct,2) AS reverse_pct,
       round(b.scheduled_otp_pct-a.scheduled_otp_pct,2) AS difference_pp
FROM perf a JOIN perf b ON a.origin=b.destination AND a.destination=b.origin
WHERE a.level_name='route' AND b.level_name='route'
  AND least(a.scheduled,b.scheduled)>=150 AND a.scheduled_otp_pct<b.scheduled_otp_pct
ORDER BY b.scheduled_otp_pct-a.scheduled_otp_pct DESC, a.origin, a.destination LIMIT 10;

DO $final$
BEGIN
  IF NOT EXISTS (SELECT FROM windows_check WHERE min_n=20 AND groups_kept=1388
                 AND flights=102390 AND gap_pp=8.12)
     OR (SELECT count(*) FROM windows_check)<>3
     OR NOT EXISTS (SELECT FROM ranks WHERE carrier='YX' AND completed_rank=3 AND scheduled_rank=5)
     OR NOT EXISTS (SELECT FROM perf WHERE level_name='network' AND round(completed_otp_pct,2)=81.21
                    AND round(scheduled_otp_pct,2)=78.58 AND round(gap_pp,2)=2.63)
     OR (SELECT count(*) FROM perf WHERE level_name='route')<>5649 THEN
    RAISE EXCEPTION 'Notebook reconciliation failed. Transaction aborted.';
  END IF;
END
$final$;
COMMIT;
SELECT 'STEPS 6-8 PASS | 539,747 flights | 14/14 carriers | 329 origins | 5,649 routes | Q01-Q12' AS result;
\endif
