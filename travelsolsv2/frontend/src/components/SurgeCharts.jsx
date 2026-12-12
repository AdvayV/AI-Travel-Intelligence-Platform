import React, { useMemo, useState } from 'react';
import {
  Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';

/* Chart roles. Blue ramp steps validated with the dataviz palette script (ordinal, light surface). */
const FORECAST = '#257de0';
const HISTORY = '#4F5866';
const GRID = 'rgba(15,27,45,0.08)';
export const SURGE_CLASSES = [
  { max: 0.9, color: '#84b9f3', ink: '#0F1B2D', label: 'Below 0.9×' },
  { max: 1.05, color: '#338ced', ink: '#0F1B2D', label: '0.9–1.05×' },
  { max: 1.3, color: '#2370cd', ink: '#FFFFFF', label: '1.05–1.3×' },
  { max: 1.7, color: '#1757ac', ink: '#FFFFFF', label: '1.3–1.7×' },
  { max: Infinity, color: '#0e3d7e', ink: '#FFFFFF', label: '1.7× and up' },
];
export const surgeClass = (multiplier) => SURGE_CLASSES.find((entry) => multiplier < entry.max);

const shortDate = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
const longDate = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });
export const inr = (value) => `₹${Math.round(value).toLocaleString('en-IN')}`;
const compact = (value) => (value >= 1000 ? `${(value / 1000).toFixed(value >= 10000 ? 0 : 1)}k` : `${Math.round(value)}`);
const share = (value) => (value >= 100 ? value.toFixed(0) : value.toFixed(1));

function TipCard({ title, rows }) {
  return (
    <div className="rounded-lg border border-border bg-[#FFFDF8] px-3 py-2 text-xs shadow-md">
      <div className="mb-1 font-semibold text-text-primary">{title}</div>
      {rows.filter(Boolean).map(([label, value]) => (
        <div key={label} className="flex justify-between gap-6 text-text-secondary">
          <span>{label}</span><span className="font-figures text-text-primary">{value}</span>
        </div>
      ))}
    </div>
  );
}

function TableToggle({ caption, columns, rows }) {
  return (
    <details className="mt-3 text-xs">
      <summary className="cursor-pointer select-none text-text-secondary hover:text-text-primary">View as table</summary>
      <div className="mt-2 max-h-64 overflow-auto rounded-lg border border-border">
        <table className="w-full text-left">
          <caption className="sr-only">{caption}</caption>
          <thead className="sticky top-0 bg-surface"><tr>{columns.map((column) => <th key={column} className="px-3 py-2 font-semibold">{column}</th>)}</tr></thead>
          <tbody className="font-figures">{rows.map((row, index) => <tr key={index} className="border-t border-border">{row.map((cell, cellIndex) => <td key={cellIndex} className="px-3 py-1.5">{cell}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </details>
  );
}

/** Attention share (views per million English Wikipedia views): 120 days of history, then the Chronos-2 median and 10–90% band. */
export function DemandChart({ data }) {
  const series = useMemo(() => {
    const rows = data.history.map((point) => ({ date: point.date, history: point.share, views: point.views }));
    const last = rows[rows.length - 1];
    if (last) Object.assign(last, { median: last.history, band: [last.history, last.history] });
    return rows.concat(data.forecast.map((point) => ({
      date: point.date, median: point.share_q50, band: [point.share_q10, point.share_q90], low: point.share_q10, high: point.share_q90,
    })));
  }, [data]);
  const today = data.history[data.history.length - 1]?.date;
  const holidayDates = [...new Set(data.holidays.map((holiday) => holiday.date))];
  const holidayNames = (date) => data.holidays.filter((holiday) => holiday.date === date).map((holiday) => `${holiday.name} (${holiday.where})`);

  return (
    <>
      <div className="h-[300px]" role="img" aria-label={`Daily share of English Wikipedia attention for ${data.destination_name}: history and Chronos-2 forecast with a 10 to 90 percent band.`}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={series} margin={{ top: 18, right: 12, bottom: 0, left: 0 }}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey="date" tickFormatter={shortDate} minTickGap={42} tick={{ fontSize: 11, fill: '#7E8592' }} axisLine={false} tickLine={false} />
            <YAxis tickFormatter={share} width={44} tick={{ fontSize: 11, fill: '#7E8592' }} axisLine={false} tickLine={false} />
            <Area dataKey="band" stroke="none" fill={FORECAST} fillOpacity={0.14} isAnimationActive={false} />
            <Line dataKey="history" stroke={HISTORY} strokeWidth={1.5} dot={false} isAnimationActive={false} />
            <Line dataKey="median" stroke={FORECAST} strokeWidth={2} dot={false} isAnimationActive={false} />
            {holidayDates.map((date) => <ReferenceLine key={date} x={date} stroke="#B9BDC6" strokeDasharray="3 4" />)}
            {today && <ReferenceLine x={today} stroke="#0F1B2D" strokeWidth={1} label={{ value: 'Today', position: 'top', fontSize: 10, fill: '#4F5866' }} />}
            <Tooltip
              cursor={{ stroke: '#0F1B2D', strokeOpacity: 0.25 }}
              content={({ active, payload, label }) => {
                if (!active || !payload?.length) return null;
                const row = payload[0].payload;
                const names = holidayNames(label);
                return <TipCard title={longDate(label)} rows={[
                  row.history != null && row.low == null && ['Share (per million)', share(row.history)],
                  row.views != null && row.low == null && ['Page views', row.views.toLocaleString('en-IN')],
                  row.low != null && ['Forecast (median)', share(row.median)],
                  row.low != null && ['10–90% range', `${share(row.low)} – ${share(row.high)}`],
                  row.median != null && ['vs usual', `${(row.median / data.baseline_share).toFixed(2)}×`],
                  ...names.map((name) => ['Holiday', name]),
                ]} />;
              }}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-4 text-[11px] text-text-secondary">
        <span className="flex items-center gap-1.5"><span className="h-0.5 w-5 rounded" style={{ background: HISTORY }} />Observed</span>
        <span className="flex items-center gap-1.5"><span className="h-0.5 w-5 rounded" style={{ background: FORECAST }} />Chronos-2 median</span>
        <span className="flex items-center gap-1.5"><span className="h-3 w-5 rounded-sm" style={{ background: FORECAST, opacity: 0.18 }} />10–90% range</span>
        <span className="flex items-center gap-1.5"><span className="h-3 w-0 border-l border-dashed border-[#B9BDC6]" />Holiday</span>
      </div>
      <TableToggle caption="Forecast attention share" columns={['Date', 'Median', '10%', '90%', 'vs usual']}
        rows={data.forecast.map((point) => [point.date, share(point.share_q50), share(point.share_q10), share(point.share_q90), `${point.index_q50.toFixed(2)}×`])} />
    </>
  );
}

/** Eight-week grid: fare multiplier per departure date if booked today. Click a day to price it. */
export function SurgeCalendar({ calendar, selected, onSelect, leadDays }) {
  const [hovered, setHovered] = useState(null);
  const weeks = useMemo(() => {
    if (!calendar.length) return [];
    const first = new Date(`${calendar[0].departure}T00:00:00`);
    const pad = (first.getDay() + 6) % 7; // Monday-first grid
    const cells = [...Array(pad).fill(null), ...calendar];
    const rows = [];
    for (let index = 0; index < cells.length; index += 7) rows.push(cells.slice(index, index + 7));
    return rows;
  }, [calendar]);
  const focus = hovered || calendar.find((quote) => quote.departure === selected);

  return (
    <>
      <div className="grid grid-cols-7 gap-[2px] text-center text-[10px] font-semibold uppercase tracking-wider text-text-tertiary">
        {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((day) => <div key={day} className="pb-1">{day}</div>)}
      </div>
      <div className="grid grid-cols-7 gap-[2px]" onMouseLeave={() => setHovered(null)}>
        {weeks.flat().map((quote, index) => {
          if (!quote) return <div key={`pad-${index}`} />;
          const tone = surgeClass(quote.multiplier);
          const isSelected = quote.departure === selected;
          return (
            <button
              key={quote.departure}
              onClick={() => onSelect(quote.departure)}
              onMouseEnter={() => setHovered(quote)}
              onFocus={() => setHovered(quote)}
              aria-pressed={isSelected}
              aria-label={`${longDate(quote.departure)}: ${quote.multiplier.toFixed(2)} times base fare, ${quote.bucket}, ${inr(quote.price_inr)}`}
              className={`flex h-12 flex-col items-center justify-center rounded-[4px] transition-transform hover:scale-[1.04] ${isSelected ? 'ring-2 ring-ink ring-offset-2 ring-offset-[#FFFDF8]' : ''}`}
              style={{ background: tone.color, color: tone.ink }}
            >
              <span className="text-[10px] opacity-80">{new Date(`${quote.departure}T00:00:00`).getDate()}</span>
              <span className="font-figures text-[11px] font-semibold">{quote.multiplier.toFixed(2)}×</span>
            </button>
          );
        })}
      </div>
      <div className="mt-3 min-h-[38px] rounded-lg bg-surface px-3 py-2 text-xs text-text-secondary">
        {focus ? (
          <span><span className="font-semibold text-text-primary">{longDate(focus.departure)}</span> · {focus.bucket} fare ·{' '}
            <span className="font-figures text-text-primary">{inr(focus.price_inr)}</span> ({inr(focus.price_low_inr)}–{inr(focus.price_high_inr)}) ·
            demand {focus.demand_index.toFixed(2)}× usual · {focus.seats_sold_pct}% of seats sold when booked {focus.days_before} days ahead</span>
        ) : 'Hover a day for details; click to see how its price builds up.'}
      </div>
      <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-text-secondary">
        {SURGE_CLASSES.map((entry) => <span key={entry.label} className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-sm" style={{ background: entry.color }} />{entry.label}</span>)}
      </div>
      <p className="mt-2 text-[11px] text-text-tertiary">Departures less than {leadDays} days away can only be booked today, so their fares include the late-booking climb.</p>
      <TableToggle caption="Surge calendar" columns={['Departure', 'Multiplier', 'Bucket', 'Price', 'Range', 'Demand']}
        rows={calendar.map((quote) => [quote.departure, `${quote.multiplier.toFixed(2)}×`, quote.bucket, inr(quote.price_inr), `${inr(quote.price_low_inr)}–${inr(quote.price_high_inr)}`, `${quote.demand_index.toFixed(2)}×`])} />
    </>
  );
}

/** Price for one departure depending on how many days ahead it is booked. */
export function BookingCurve({ curve }) {
  const series = curve.map((quote) => ({ ...quote, band: [quote.price_low_inr, quote.price_high_inr] }));
  return (
    <>
      <div className="h-[240px]" role="img" aria-label="Simulated fare by days booked before departure, with a range from the demand forecast band.">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={series} margin={{ top: 22, right: 12, bottom: 4, left: 0 }}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey="days_before" interval={9} tick={{ fontSize: 11, fill: '#7E8592' }} axisLine={false} tickLine={false}
              label={{ value: 'Days booked before departure', position: 'insideBottom', offset: -2, fontSize: 10, fill: '#7E8592' }} height={36} />
            <YAxis tickFormatter={(value) => `₹${compact(value)}`} width={52} tick={{ fontSize: 11, fill: '#7E8592' }} axisLine={false} tickLine={false} />
            <Area dataKey="band" type="stepAfter" stroke="none" fill={FORECAST} fillOpacity={0.14} isAnimationActive={false} />
            <Line dataKey="price_inr" type="stepAfter" stroke={FORECAST} strokeWidth={2} dot={false} isAnimationActive={false} />
            <ReferenceLine x={7} stroke="#B9BDC6" strokeDasharray="3 4" label={{ value: 'Last week', position: 'top', fontSize: 10, fill: '#7E8592' }} />
            <Tooltip
              cursor={{ stroke: '#0F1B2D', strokeOpacity: 0.25 }}
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null;
                const quote = payload[0].payload;
                return <TipCard title={`${quote.days_before} days before · booked ${shortDate(quote.booked_on)}`} rows={[
                  ['Fare', inr(quote.price_inr)], ['Range', `${inr(quote.price_low_inr)} – ${inr(quote.price_high_inr)}`],
                  ['Bucket', `${quote.bucket} (${quote.multiplier.toFixed(2)}×)`], ['Seats sold', `${quote.seats_sold_pct}%`],
                ]} />;
              }}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <TableToggle caption="Booking curve" columns={['Days before', 'Booked on', 'Bucket', 'Fare', 'Seats sold']}
        rows={curve.filter((quote) => quote.days_before % 5 === 0 || quote.days_before < 7).map((quote) => [quote.days_before, quote.booked_on, quote.bucket, inr(quote.price_inr), `${quote.seats_sold_pct}%`])} />
    </>
  );
}
