// How the models did, race by race. Grows by itself as new replays are added.
import { useState } from 'react';

const SERIES = [
  { key: 'lap_ok', of: 'stops', label: 'Stop lap', color: '#E10600' },
  { key: 'tyre_ok', of: 'stops', label: 'Next tyre', color: '#F59E0B' },
];

export default function SeasonForm({ races, current, onPick }) {
  const seasons = [...new Set(races.map((r) => r.season))].sort((a, b) => b - a);
  const [season, setSeason] = useState(seasons[0]);
  const shown = races.filter((r) => r.season === season);
  const total = (key) => shown.reduce((sum, r) => sum + r.summary[key], 0);

  return (
    <div className="panel">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 14 }}>
        <div className="panel-header" style={{ marginBottom: 0 }}>Season form {season}</div>
        {seasons.length > 1 && (
          <select className="apex-select" style={{ width: 'auto' }} value={season} onChange={(e) => setSeason(Number(e.target.value))} aria-label="Season">
            {seasons.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        )}
      </div>
      <div style={{ display: 'flex', gap: 20, flexWrap: 'wrap', marginBottom: 14, fontFamily: 'Titillium Web', fontSize: '0.8rem', color: '#bbb' }}>
        {SERIES.map((s) => (
          <span key={s.key} style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            <span style={{ width: 10, height: 10, borderRadius: 2, background: s.color }} />
            {s.label}: {Math.round((100 * total(s.key)) / Math.max(total(s.of), 1))}% right
          </span>
        ))}
      </div>
      <div style={{ overflowX: 'auto' }}>
        <div style={{ display: 'flex', alignItems: 'flex-end', gap: 6, minWidth: shown.length * 34 }}>
          {shown.map((r) => (
            <button
              key={r.file} type="button" onClick={() => onPick(r)} aria-pressed={r.file === current}
              title={`${r.name}: stop lap ${r.summary.lap_ok} of ${r.summary.stops}, tyre ${r.summary.tyre_ok} of ${r.summary.stops}`}
              style={{ flex: '1 0 28px', background: r.file === current ? 'rgba(255,255,255,0.08)' : 'none', border: 'none', borderRadius: 4, padding: '4px 2px', cursor: 'pointer' }}
            >
              <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'center', gap: 2, height: 110 }}>
                {SERIES.map((s) => (
                  <div key={s.key} style={{ width: 9, height: `${Math.max((100 * r.summary[s.key]) / Math.max(r.summary[s.of], 1), 1.5)}%`, background: s.color, borderRadius: '2px 2px 0 0' }} />
                ))}
              </div>
              <div style={{ fontFamily: 'Orbitron, monospace', fontSize: '0.5rem', color: '#999', marginTop: 6 }}>R{r.round}</div>
            </button>
          ))}
        </div>
      </div>
      <div style={{ fontFamily: 'Titillium Web', fontSize: '0.75rem', color: '#888', marginTop: 10 }}>
        Full height is 100% right. Tap a race to open it. New races are added automatically after each Grand Prix.
      </div>
    </div>
  );
}
