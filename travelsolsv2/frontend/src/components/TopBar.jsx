import React, { useEffect, useState } from 'react';

const TABS = [
  { id: 'booking', label: 'Booking' },
  { id: 'policy', label: 'Policy graph' },
  { id: 'surge', label: 'Surge simulator' },
];

function Dot({ state }) {
  const color = state === 'ok' ? 'bg-emerald-400' : state === 'warn' ? 'bg-amber-400' : 'bg-rose-400';
  return <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${color}`} />;
}

function Status({ state, label }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/5 px-2.5 py-1 text-[11px] font-medium text-white/80">
      <Dot state={state} />
      <span>{label}</span>
    </span>
  );
}

export default function TopBar({ onNewBooking, activeTab, setActiveTab }) {
  const [health, setHealth] = useState(null);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const response = await fetch('/api/health');
        if (response.ok && alive) setHealth(await response.json());
      } catch {
        if (alive) setHealth(null);
      }
    };
    load();
    const timer = setInterval(load, 15000);
    return () => { alive = false; clearInterval(timer); };
  }, []);

  const chromaReady = health?.chroma && !health.chroma.error && Object.values(health.chroma).every((count) => count > 0);
  const model = health?.surge?.model?.status;
  const modelState = model === 'ready' ? 'ok' : model === 'unavailable' ? 'bad' : 'warn';

  return (
    <header className="sticky top-0 z-50 bg-ink text-white shadow-lg">
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
        <div className="flex items-center gap-3">
          <div className="grid h-9 w-9 place-items-center rounded-lg border border-white/15 bg-white/5 font-display text-lg italic">T</div>
          <div className="leading-tight">
            <div className="font-display text-[19px] font-semibold tracking-tight">TravelRoute</div>
            <div className="text-[10px] font-semibold uppercase tracking-[0.18em] text-white/50">Corporate travel intelligence</div>
          </div>
        </div>

        <nav aria-label="Workspaces" className="order-3 flex w-full gap-1 rounded-xl bg-white/5 p-1 sm:order-none sm:w-auto">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              aria-current={activeTab === tab.id ? 'page' : undefined}
              className={`flex-1 rounded-lg px-4 py-1.5 text-xs font-semibold transition-colors sm:flex-none ${
                activeTab === tab.id ? 'bg-[#FFFDF8] text-ink shadow-sm' : 'text-white/70 hover:bg-white/10 hover:text-white'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </nav>

        <div className="flex items-center gap-2">
          <div className="hidden items-center gap-1.5 xl:flex">
            <Status state={health?.neo4j ? 'ok' : 'warn'} label={health?.neo4j ? 'Neo4j live' : 'Graph: demo data'} />
            <Status state={chromaReady ? 'ok' : 'bad'} label={chromaReady ? 'Vector store' : 'Vector store missing'} />
            <Status state={modelState} label={model === 'ready' ? 'Chronos-2 ready' : model ? `Chronos-2 ${model.replaceAll('_', ' ')}` : 'Chronos-2 idle'} />
          </div>
          {activeTab === 'booking' && (
            <button onClick={onNewBooking} className="rounded-lg bg-[#FFFDF8] px-4 py-2 text-xs font-bold text-ink transition-colors hover:bg-white">
              New booking
            </button>
          )}
          {activeTab === 'policy' && (
            <button
              onClick={() => fetch('/api/policy/ingest', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })}
              className="rounded-lg border border-white/20 px-4 py-2 text-xs font-bold text-white transition-colors hover:bg-white/10"
            >
              Re-index policy
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
