# Chronos-2 surge simulator — design

## Intent
A portfolio demo (personal project) of a believable, explainable airfare surge simulator.
Real seasonal demand drives it; the price mechanics are openly simulated; a backtest proves
the forecasts beat a naive baseline. Replaces nothing in the policy/booking flow.

## Goals
- Feed Chronos-2 years of **real daily demand signal** instead of 3 synthetic snapshots.
- Use **known-future covariates** (holidays) and **past covariates** (weather) in the model.
- Turn forecast demand into surge prices through a transparent fare-bucket model.
- Measure: rolling backtest vs seasonal-naive and Chronos-Bolt, added to `evals/RESULTS.md`.
- A new, well-designed "Surge simulator" page in the v2 frontend, plus a visual refresh.

## Non-goals / anti-goals
- Not real fare prediction; never presented as bookable prices or measured bookings.
- No scraping of fare sites; no paid APIs; no accounts.
- Must not change policy compliance decisions or live comparison fares.

## Approaches considered
A. Fully synthetic market (instant, but nothing real). B. **Chosen:** real demand proxy
(Wikipedia page views) + simulated price mechanics, Chronos-2 with covariates. C. Log real
Google Flights fares for weeks (most real, nothing to show for weeks, scraping risk).

## Data
- **Demand proxy:** English Wikipedia daily page views (agent `user`) for each destination
  city article, 2022-01-01 → yesterday, via the Wikimedia REST pageviews API. Cached as CSV
  under `travelsolsv2/backend/data/` so evals run offline. Configurable User-Agent
  (`WIKIMEDIA_USER_AGENT`) with a generic default; no personal details sent.
- **Holidays:** `holidays` package, India (origin market) + destination country, as
  known-future 0/1 covariates.
- **Weather:** Open-Meteo historical archive (daily max temp, precipitation) per destination
  as past-only covariates.

## Model
- `amazon/chronos-2` via `Chronos2Pipeline`, local CPU, weights downloaded once then
  loaded with `local_files_only`. Horizon 56 days, quantiles 0.1/0.5/0.9.
- Demand index = forecast ÷ trailing-365-day median for that destination (≈1.0 = normal).

## Surge model (simulated, documented)
- Base fare (illustrative INR) from great-circle distance between airports.
- Final load factor for a departure grows with the demand index; a booking curve fills
  seats as departure nears; fare buckets (0.75×…2.4×) open as load factor passes thresholds,
  plus a last-week premium. Multiplier clamped to 0.75–2.5 (existing contract).
- Outputs: surge calendar (multiplier per departure date if booked today) and a booking
  curve (price vs days before departure) for a chosen departure.

## Evaluation
Rolling origin, 3 cutoffs × 28-day horizon over all destinations. Models: seasonal-naive
(7-day), Chronos-Bolt (no covariates), Chronos-2 (no covariates), Chronos-2 (+covariates).
Metrics: MASE vs seasonal-naive, weighted quantile loss, 80% interval coverage.

## API
- `GET /api/surge/destinations` — available routes and data status.
- `GET /api/surge/{origin}/{dest}?departure=YYYY-MM-DD` — history tail, demand forecast with
  bands, holidays, surge calendar, booking curve, explanation.
- Forecasts computed in the background and cached; the endpoint never blocks on the model.

## Builder's calls
Exact bucket thresholds, booking-curve shape, base-fare constants, chart styling, and how
the existing pages are restyled — all documented in code and labelled "simulated".

## Decisions made during the build (evidence-driven)
- **Target is attention share, not raw views.** Raw English Wikipedia views dip site-wide over
  Christmas, which made every route's cheapest day 26 December. Dividing by total English
  Wikipedia views removes that artefact.
- **Production forecasts from history only.** The backtest showed holiday and weather
  covariates made Chronos-2 slightly worse on this proxy; covariate variants stay in the eval,
  holidays stay on the chart as context.
- **Calendar uses a fixed 14-day booking lead**, so date-to-date differences reflect demand;
  "booked today" pricing mostly showed days-to-departure. In-bucket fares move with
  √demand so quiet and busy dates differ inside one bucket.
- **Chronos Bolt removed everywhere.** v2's old sample-snapshot pipeline was replaced by the
  surge service; v1 keeps its damped-trend baseline without loading a model.
