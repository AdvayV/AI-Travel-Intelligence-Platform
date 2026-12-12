import React, { useEffect, useState } from 'react';
import useSurge from '../hooks/useSurge';
import { BookingCurve, DemandChart, SurgeCalendar, inr } from '../components/SurgeCharts';

const longDate = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' });

function Tile({ eyebrow, value, detail, tone }) {
  return (
    <div className="panel p-4">
      <div className="eyebrow">{eyebrow}</div>
      <div className={`mt-2 font-display text-[28px] font-semibold leading-none ${tone || 'text-text-primary'}`}>{value}</div>
      <div className="mt-2 text-xs leading-relaxed text-text-secondary">{detail}</div>
    </div>
  );
}

function Panel({ eyebrow, title, children, aside }) {
  return (
    <section className="panel p-5">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
        <div>
          <div className="eyebrow">{eyebrow}</div>
          <h2 className="mt-1 font-display text-xl font-semibold">{title}</h2>
        </div>
        {aside}
      </div>
      {children}
    </section>
  );
}

function PriceBreakdown({ data, quote }) {
  if (!quote) return null;
  const steps = [
    ['Demand forecast', `${quote.demand_index.toFixed(2)}×`, `Chronos-2 expects ${data.destination_name} interest at ${quote.demand_index.toFixed(2)}× its usual level on ${longDate(quote.departure)}.`],
    ['Seats already sold', `${quote.seats_sold_pct}%`, `Booking ${quote.days_before} days ahead, the simulated flight is ${quote.seats_sold_pct}% full${quote.seats_sold_pct >= 30 ? ', so the cheapest buckets have closed' : ', so the cheapest buckets are still open'}.`],
    ['Fare bucket', `${quote.multiplier.toFixed(2)}×`, `The lowest open bucket is "${quote.bucket}"${quote.days_before < 7 ? ', plus a last-week premium' : ''}.`],
    ['Fare', inr(quote.price_inr), `${inr(data.base_fare_inr)} base fare (${data.distance_km.toLocaleString('en-IN')} km) × ${quote.multiplier.toFixed(2)}. Range ${inr(quote.price_low_inr)}–${inr(quote.price_high_inr)} from the forecast band.`],
  ];
  return (
    <ol className="space-y-3">
      {steps.map(([label, value, text], index) => (
        <li key={label} className="grid grid-cols-[28px_1fr] gap-3">
          <span className="grid h-7 w-7 place-items-center rounded-full bg-ink font-figures text-[11px] text-white">{index + 1}</span>
          <div>
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-sm font-semibold">{label}</span>
              <span className="font-figures text-sm font-semibold">{value}</span>
            </div>
            <p className="mt-0.5 text-xs leading-relaxed text-text-secondary">{text}</p>
          </div>
        </li>
      ))}
    </ol>
  );
}

export default function SurgePage() {
  const [routes, setRoutes] = useState(null);
  const [origin, setOrigin] = useState('BOM');
  const [destination, setDestination] = useState('DXB');
  const [departure, setDeparture] = useState(null);
  const { data, loading, error, warming } = useSurge(origin, destination, departure);

  useEffect(() => {
    fetch('/api/surge/routes').then((response) => response.json()).then(setRoutes).catch(() => setRoutes(null));
  }, []);

  const changeRoute = (nextOrigin, nextDestination) => {
    setOrigin(nextOrigin);
    setDestination(nextDestination);
    setDeparture(null);
  };

  const selectedQuote = data?.surge_calendar.find((quote) => quote.departure === data.selected_departure);
  const nextFour = data?.forecast.slice(0, 28) || [];
  const demandAhead = nextFour.length ? nextFour.reduce((sum, day) => sum + day.index_q50, 0) / nextFour.length : null;
  const models = data?.status?.backtest?.models;
  const production = models && Object.entries(models).find(([label]) => label.includes('production'))?.[1];
  const naive = models && Object.entries(models).find(([label]) => label.startsWith('Seasonal'))?.[1];

  return (
    <main className="mx-auto w-full max-w-[1600px] p-4 sm:p-6">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-5">
        <div className="max-w-2xl">
          <div className="eyebrow">Surge simulator · Chronos-2</div>
          <h1 className="mt-2 font-display text-[34px] font-semibold leading-[1.05] tracking-tight sm:text-[40px]">
            How busy will {data?.destination_name || 'it'} get, and what would a seat cost?
          </h1>
          <p className="mt-3 text-sm leading-relaxed text-text-secondary">
            Real demand, simulated prices. Chronos-2 forecasts eight weeks of interest in each destination from years of daily
            Wikipedia data: each city's share of all English Wikipedia reading, so site-wide dips like Christmas cancel out. A fare-bucket model then turns that demand into an illustrative fare.
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <div className="eyebrow mb-1.5">From</div>
            <div className="flex rounded-lg border border-border bg-surface-raised p-1" role="radiogroup" aria-label="Origin">
              {(routes?.origins || [{ code: 'BOM' }]).map((item) => (
                <button key={item.code} role="radio" aria-checked={origin === item.code} title={item.name}
                  onClick={() => changeRoute(item.code, destination)}
                  className={`rounded-md px-3 py-1.5 font-figures text-xs font-semibold ${origin === item.code ? 'bg-ink text-white' : 'text-text-secondary hover:text-text-primary'}`}>
                  {item.code}
                </button>
              ))}
            </div>
          </div>
          <label className="block">
            <span className="eyebrow mb-1.5 block">To</span>
            <select value={destination} onChange={(event) => changeRoute(origin, event.target.value)}
              className="h-[38px] min-w-[200px] rounded-lg border border-border bg-surface-raised px-3 text-sm font-semibold">
              {(routes?.destinations || [{ code: 'DXB', name: 'Dubai' }]).map((item) => (
                <option key={item.code} value={item.code}>{item.name} ({item.code})</option>
              ))}
            </select>
          </label>
        </div>
      </header>

      {error && <p role="alert" className="mb-4 rounded-lg border border-danger/20 bg-danger-light p-3 text-xs text-danger">{error}</p>}
      {warming && !data && (
        <div className="panel p-10 text-center">
          <div className="font-display text-xl">Chronos-2 is forecasting all destinations…</div>
          <p className="mt-2 text-sm text-text-secondary">This takes under a minute after the backend starts. The page will update on its own.</p>
        </div>
      )}
      {!data && loading && !warming && <div className="panel p-10 text-center text-sm text-text-secondary">Loading route…</div>}

      {data && (
        <div className={`space-y-5 transition-opacity ${loading ? 'opacity-60' : ''}`}>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Tile eyebrow="Demand, next 4 weeks" value={demandAhead ? `${demandAhead.toFixed(2)}×` : 'n/a'}
              detail={`Average forecast interest in ${data.destination_name} relative to its typical day over the past year.`} />
            <Tile eyebrow="Peak-demand departure" tone="text-signal" value={`${data.peak_departure.demand_index.toFixed(2)}× demand`}
              detail={`${longDate(data.peak_departure.departure)} · ${inr(data.peak_departure.price_inr)} booked ${data.calendar_lead_days} days ahead, ${data.peak_departure.bucket} bucket (${data.peak_departure.multiplier.toFixed(2)}×).`} />
            <Tile eyebrow="Cheapest departure" value={inr(data.cheapest_departure.price_inr)}
              detail={`${longDate(data.cheapest_departure.departure)} · ${data.cheapest_departure.bucket} bucket, ${data.cheapest_departure.multiplier.toFixed(2)}× base, booked ${data.calendar_lead_days} days ahead.`} />
            <Tile eyebrow="Forecast accuracy (backtest)"
              value={production && naive ? `${Math.round((1 - production.mase / naive.mase) * 100)}% less error` : 'Not run'}
              detail={production && naive
                ? `MASE ${production.mase.toFixed(2)} vs ${naive.mase.toFixed(2)} for "repeat last week", over ${production.windows} held-out 28-day windows.`
                : 'Run python -m evals.eval_surge to measure.'} />
          </div>

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_380px]">
            <Panel eyebrow="Demand signal" title={`Daily interest in ${data.destination_name}`}
              aside={<span className="text-[11px] text-text-tertiary">Data through {data.status.data_through} · {data.unit} · usual ≈ {data.baseline_share.toFixed(1)}</span>}>
              <DemandChart data={data} />
            </Panel>
            <Panel eyebrow={`${data.origin} → ${data.destination}`} title={`Pricing ${longDate(data.selected_departure)}`}>
              <PriceBreakdown data={data} quote={selectedQuote} />
              <p className="mt-4 border-t border-border pt-3 text-[11px] leading-relaxed text-text-tertiary">
                Pick any day in the calendar to price it; the booking curve below shows how the fare changes with timing. Fares are simulated: they illustrate the mechanism, not a market quote.
              </p>
            </Panel>
          </div>

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
            <Panel eyebrow="Surge calendar" title={`Fare by departure date, booked ${data.calendar_lead_days} days ahead`}>
              <SurgeCalendar calendar={data.surge_calendar} selected={data.selected_departure} onSelect={setDeparture} leadDays={data.calendar_lead_days} />
            </Panel>
            <Panel eyebrow="Booking curve" title={`When to book for ${longDate(data.selected_departure)}`}>
              <BookingCurve curve={data.booking_curve} />
            </Panel>
          </div>

          <section className="grid grid-cols-1 gap-3 text-xs leading-relaxed text-text-secondary md:grid-cols-3">
            {Object.entries(data.provenance).map(([key, text]) => (
              <div key={key} className="rounded-lg border border-dashed border-border-strong p-3">
                <div className="eyebrow mb-1">{key}</div>{text}
              </div>
            ))}
          </section>
        </div>
      )}
    </main>
  );
}
