// src/components/replay/ModelVsReality.jsx
import CompoundBadge from '@/components/shared/CompoundBadge';

const CELL = { fontFamily: 'Orbitron, monospace', fontSize: '0.72rem' };

function Score({ label, right, total, note }) {
  return (
    <div className="panel" style={{ padding: '16px 20px' }}>
      <div className="panel-header" style={{ marginBottom: 8 }}>{label}</div>
      <div style={{ fontFamily: 'Orbitron, monospace', fontSize: '1.3rem', fontWeight: 800, color: '#fff' }}>
        {right}<span style={{ color: '#666', fontSize: '0.8rem' }}> of {total}</span>
      </div>
      <div style={{ fontFamily: 'Titillium Web', fontSize: '0.75rem', color: '#888', marginTop: 4 }}>{note}</div>
    </div>
  );
}

function Mark({ ok }) {
  return <span style={{ color: ok ? '#39B54A' : '#E10600', fontWeight: 700, marginLeft: 8 }} aria-label={ok ? 'right' : 'wrong'}>{ok ? '✓' : '✗'}</span>;
}

export default function ModelVsReality({ replay, lap, driver, onDriver }) {
  const s = replay.summary;
  const stops = replay.stops
    .filter((stop) => stop.lap <= lap && stop.made_on && (!driver || stop.driver === driver))
    .sort((a, b) => b.lap - a.lap);

  return (
    <div style={{ display: 'grid', gap: 16 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 14 }}>
        <Score label="Stop lap" right={s.lap_ok} total={s.stops} note={`Forecast within ${s.close} laps, made up to ${s.look_ahead} laps before the stop`} />
        <Score label="Next tyre" right={s.tyre_ok} total={s.stops} note="Forecast the tyre the team fitted" />
        <Score label="Pit window calls" right={s.alarms_ok} total={s.alarms} note={`The car stopped within the next ${s.close} laps`} />
      </div>

      <div className="panel">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 12 }}>
          <div className="panel-header" style={{ marginBottom: 0 }}>Stops so far (lap {lap})</div>
          <select className="apex-select" style={{ width: 'auto' }} value={driver || ''} onChange={(e) => onDriver(Number(e.target.value) || null)} aria-label="Filter by driver">
            <option value="">All drivers</option>
            {Object.entries(replay.drivers).map(([n, d]) => <option key={n} value={n}>{d.code}</option>)}
          </select>
        </div>
        {stops.length === 0 ? (
          <div style={{ fontFamily: 'Titillium Web', color: '#777', fontSize: '0.8rem', padding: '16px 0' }}>No stops yet. Press play or drag the lap slider.</div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table className="apex-table" style={{ minWidth: 560 }}>
              <thead><tr><th>DRIVER</th><th>MODEL SAID</th><th>TEAM STOPPED</th><th>MODEL TYRE</th><th>REAL TYRE</th></tr></thead>
              <tbody>
                {stops.map((stop) => (
                  <tr key={`${stop.driver}-${stop.lap}`}>
                    <td style={{ ...CELL, fontWeight: 700 }}>{replay.drivers[stop.driver].code}</td>
                    <td style={CELL}>
                      Lap {stop.said_lap}<Mark ok={stop.lap_ok} />
                      <span style={{ fontFamily: 'Titillium Web', color: '#777', marginLeft: 8 }}>on lap {stop.made_on}</span>
                    </td>
                    <td style={CELL}>Lap {stop.lap}</td>
                    <td><span style={{ display: 'inline-flex', alignItems: 'center' }}><CompoundBadge compound={stop.said_tyre} /><Mark ok={stop.tyre_ok} /></span></td>
                    <td><CompoundBadge compound={stop.to} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
