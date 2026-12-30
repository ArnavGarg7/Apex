import { useState, useEffect } from 'react';
import PageTransition from '@/components/animations/PageTransition';
import { useRaceData } from '@/hooks/useRaceData';
import * as d3 from 'd3';

// Comprehensive list of all F1 circuits with their canonical IDs for FastF1 lookup
const ALL_CIRCUITS = [
  { id: 'bahrain',     name: 'Bahrain',      country: 'BH', flag: '🇧🇭' },
  { id: 'saudi_arabia',name: 'Saudi Arabia', country: 'SA', flag: '🇸🇦' },
  { id: 'australia',   name: 'Australia',    country: 'AU', flag: '🇦🇺' },
  { id: 'japan',       name: 'Japan',        country: 'JP', flag: '🇯🇵' },
  { id: 'china',       name: 'China',        country: 'CN', flag: '🇨🇳' },
  { id: 'miami',       name: 'Miami',        country: 'US', flag: '🇺🇸' },
  { id: 'imola',       name: 'Imola',        country: 'IT', flag: '🇮🇹' },
  { id: 'monaco',      name: 'Monaco',       country: 'MC', flag: '🇲🇨' },
  { id: 'canada',      name: 'Canada',       country: 'CA', flag: '🇨🇦' },
  { id: 'spain',       name: 'Spain',        country: 'ES', flag: '🇪🇸' },
  { id: 'austria',     name: 'Austria',      country: 'AT', flag: '🇦🇹' },
  { id: 'silverstone', name: 'Silverstone',  country: 'GB', flag: '🇬🇧' },
  { id: 'hungary',     name: 'Hungary',      country: 'HU', flag: '🇭🇺' },
  { id: 'spa',         name: 'Spa',          country: 'BE', flag: '🇧🇪' },
  { id: 'zandvoort',   name: 'Zandvoort',    country: 'NL', flag: '🇳🇱' },
  { id: 'monza',       name: 'Monza',        country: 'IT', flag: '🇮🇹' },
  { id: 'baku',        name: 'Baku',         country: 'AZ', flag: '🇦🇿' },
  { id: 'singapore',   name: 'Singapore',    country: 'SG', flag: '🇸🇬' },
  { id: 'austin',      name: 'Austin (COTA)',country: 'US', flag: '🇺🇸' },
  { id: 'mexico',      name: 'Mexico City',  country: 'MX', flag: '🇲🇽' },
  { id: 'brazil',      name: 'São Paulo',    country: 'BR', flag: '🇧🇷' },
  { id: 'vegas',       name: 'Las Vegas',    country: 'US', flag: '🇺🇸' },
  { id: 'qatar',       name: 'Qatar',        country: 'QA', flag: '🇶🇦' },
  { id: 'abu_dhabi',   name: 'Abu Dhabi',    country: 'AE', flag: '🇦🇪' },
  { id: 'madrid',      name: 'Madrid',       country: 'ES', flag: '🇪🇸' },
  { id: 'portimao',    name: 'Portimão',     country: 'PT', flag: '🇵🇹' },
  { id: 'istanbul',    name: 'Istanbul',     country: 'TR', flag: '🇹🇷' },
];

function CircuitSVG({ topology, mode, loading }) {
  if (loading) return (
    <div style={{ height: 280, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ textAlign: 'center' }}>
        <div className="apex-spinner" style={{ margin: '0 auto 12px', width: 28, height: 28 }} />
        <div style={{ fontFamily: 'Orbitron, monospace', fontSize: '0.55rem', color: '#444', letterSpacing: '0.2em' }}>LOADING TELEMETRY</div>
      </div>
    </div>
  );

  if (!topology || topology.length === 0) return (
    <div style={{ height: 280, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ fontFamily: 'Titillium Web', fontSize: '0.9rem', color: '#999', textAlign: 'center', padding: '0 20px' }}>
        No {mode} data yet: F1 has not raced here since 2021. The layout is available.
      </div>
    </div>
  );

  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  topology.forEach(p => {
    if (p.x < minX) minX = p.x; if (p.x > maxX) maxX = p.x;
    if (-p.y < minY) minY = -p.y; if (-p.y > maxY) maxY = -p.y;
  });
  const pw  = Math.max(maxX - minX, maxY - minY) * 0.12;
  const vb  = `${minX - pw} ${minY - pw} ${(maxX - minX) + pw * 2} ${(maxY - minY) + pw * 2}`;
  const sw  = ((maxX - minX) + pw * 2) / 60;

  // Scales
  const speedScale = d3.scaleSequential(d3.interpolateTurbo).domain([70, Math.max(...topology.map(p => p.speed || 0))]);
  const brakeScale = d3.scaleSequential(d3.interpolateReds).domain([0, 100]);
  const throttleScale = d3.scaleSequential(d3.interpolateGreens).domain([0, 100]);

  const getColor = (p) => {
    if (mode === 'speed') return speedScale(p.speed || 0);
    if (mode === 'brake') return brakeScale(p.brake ? 100 : 0);
    if (mode === 'throttle') return throttleScale(p.throttle || 0);
    return '#E10600'; // base layout
  };

  return (
    <div style={{ padding: '16px 0', display: 'flex', justifyContent: 'center' }}>
      <svg viewBox={vb} style={{ width: '100%', maxWidth: 380, display: 'block', filter: 'drop-shadow(0 0 12px rgba(225,6,0,0.25))' }}>
        {/* Draw background path (faded) */}
        <polyline points={topology.map(p => `${p.x},${-p.y}`).join(' ')} fill="none" stroke="rgba(255,255,255,0.05)" strokeWidth={sw * 1.5} strokeLinejoin="round" strokeLinecap="round" />
        {/* Draw segments for heatmap */}
        {topology.slice(0, -1).map((p, i) => {
          const next = topology[i + 1];
          return (
            <line
              key={i}
              x1={p.x} y1={-p.y}
              x2={next.x} y2={-next.y}
              stroke={getColor(p)}
              strokeWidth={sw}
              strokeLinecap="round"
            />
          );
        })}
      </svg>
    </div>
  );
}

// src/pages/Circuit.jsx — Full circuit explorer with rich SVG maps + circuit switcher
export default function Circuit() {
  const [selected, setSelected] = useState('bahrain');
  const [mode, setMode] = useState('layout'); // layout | speed | brake | throttle

  // If layout, fast load the topology endpoint. Else, the slower heatmap endpoint.
  const endpoint = mode === 'layout' ? 'topology' : 'heatmap';

  const [circuitsData, setCircuitsData] = useState(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    fetch('/data/circuits.json?v=3')
      .then(res => res.json())
      .then(data => {
        setCircuitsData(data);
        setIsLoading(false);
      })
      .catch(err => {
        console.error('Failed to load static circuits data:', err);
        setIsLoading(false);
      });
  }, []);

  const topology = circuitsData?.[selected]?.[endpoint] || [];
  const history = circuitsData?.[selected]?.history || [];
  const topoLoading = isLoading;
  const histLoading = isLoading;

  const circuit = ALL_CIRCUITS.find(c => c.id === selected) || ALL_CIRCUITS[0];

  return (
    <PageTransition>
      <title>APEX | Circuit Explorer</title>

      <div style={{ marginBottom: 24 }}>
        <h1 style={{ fontSize: '1.2rem', marginBottom: 4 }}>Circuit Explorer</h1>
        <p style={{ color: '#555', fontSize: '0.8rem' }}>Real telemetry-plotted 2D track maps for every circuit in F1 history.</p>
      </div>

      {/* Circuit picker grid */}
      <div className="panel" style={{ marginBottom: 20, padding: '16px 20px' }}>
        <div className="panel-header" style={{ marginBottom: 12 }}>Select Circuit</div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {ALL_CIRCUITS.map(({ id, name, flag }) => (
            <button
              key={id}
              onClick={() => setSelected(id)}
              style={{
                fontFamily: 'Titillium Web, sans-serif',
                fontSize: '0.72rem',
                fontWeight: selected === id ? 700 : 400,
                padding: '5px 12px',
                borderRadius: 4,
                border: selected === id ? '1px solid #E10600' : '1px solid #222',
                background: selected === id ? 'rgba(225,6,0,0.12)' : 'rgba(255,255,255,0.02)',
                color: selected === id ? '#fff' : '#666',
                cursor: 'pointer',
                transition: 'all 0.15s ease',
                display: 'flex', alignItems: 'center', gap: 5,
              }}
            >
              <span style={{ fontSize: '0.85rem' }}>{flag}</span>
              {name}
            </button>
          ))}
        </div>
      </div>

      {/* Main content */}
      <div className="split-side" style={{ '--side': '340px' }}>
        {/* Circuit map */}
        <div className="panel" style={{ borderTop: '2px solid #E10600' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
            <div className="panel-header" style={{ marginBottom: 0 }}>
              {circuit.flag} {circuit.name.toUpperCase()} CIRCUIT
            </div>
            
            {/* Heatmap Mode Toggles */}
            <div style={{ display: 'flex', gap: 2, background: 'rgba(255,255,255,0.02)', padding: 3, borderRadius: 20 }}>
              {['layout', 'speed', 'brake', 'throttle'].map(m => (
                <button
                  key={m}
                  onClick={() => setMode(m)}
                  style={{
                    background: mode === m ? (m === 'layout' ? '#E10600' : '#444') : 'transparent',
                    color: mode === m ? '#fff' : '#666',
                    border: 'none', padding: '4px 10px', borderRadius: 20,
                    fontFamily: 'Orbitron, monospace', fontSize: '0.48rem', fontWeight: 600,
                    cursor: 'pointer', transition: 'all 0.2s', letterSpacing: '0.05em'
                  }}
                >
                  {m.toUpperCase()}
                </button>
              ))}
            </div>
          </div>
          <CircuitSVG key={`${selected}-${mode}`} topology={topology} mode={mode} loading={topoLoading} />

          {/* Legend */}
          <div style={{ display: 'flex', justifyContent: 'center', gap: 16, padding: '8px 0', borderTop: '1px solid rgba(255,255,255,0.04)', marginTop: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <div style={{ width: 16, height: 3, background: mode === 'layout' ? '#E10600' : 'rgba(255,255,255,0.2)', borderRadius: 2 }} />
              <span style={{ fontFamily: 'Orbitron, monospace', fontSize: '0.5rem', color: '#555' }}>
                {mode === 'layout' ? 'TRACK LAYOUT' : `${mode.toUpperCase()} TRACE`}
              </span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
               {mode === 'speed' ? (
                <div style={{ background: 'linear-gradient(90deg, #30123b, #28bbec, #a2fc3c, #fb8022, #7a0403)', width: 60, height: 4, borderRadius: 2 }} />
               ) : mode === 'brake' ? (
                <div style={{ background: 'linear-gradient(90deg, #fee5d9, #cb181d)', width: 60, height: 4, borderRadius: 2 }} />
               ) : mode === 'throttle' ? (
                <div style={{ background: 'linear-gradient(90deg, #edf8e9, #238b45)', width: 60, height: 4, borderRadius: 2 }} />
               ) : (
                <div style={{ width: 16, height: 3, background: 'rgba(225,6,0,0.15)', borderRadius: 2 }} />
               )}
              <span style={{ fontFamily: 'Orbitron, monospace', fontSize: '0.5rem', color: '#555' }}>
                {mode === 'layout' ? 'TELEMETRY SOURCE' : 'HEATMAP SCALE'}
              </span>
            </div>
          </div>
        </div>

        {/* Sidebar stats + history */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {/* Circuit info */}
          <div className="panel">
            <div className="panel-header">Circuit Info</div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 4 }}>
              {[
                { label: 'Country',  value: circuit.country },
                { label: 'Circuit',  value: circuit.name   },
                { label: 'Data Src', value: topology ? `${topology.length} pts` : 'Fetching...' },
              ].map(({ label, value }) => (
                <div key={label} style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ fontFamily: 'Orbitron, monospace', fontSize: '0.55rem', color: '#555', letterSpacing: '0.1em' }}>{label}</span>
                  <span style={{ fontFamily: 'Titillium Web', fontWeight: 700, fontSize: '0.8rem' }}>{value}</span>
                </div>
              ))}
            </div>
          </div>

          {/* Race history */}
          <div className="panel">
            <div className="panel-header">Recent Winners</div>
            {!history || histLoading ? (
              <div className="apex-spinner" style={{ margin: '12px auto' }} />
            ) : (history || []).length === 0 ? (
              <div style={{ color: '#444', fontFamily: 'Titillium Web', fontSize: '0.75rem', padding: '12px 0' }}>
                No history data available.
              </div>
            ) : (
              <table className="apex-table">
                <thead><tr><th>YEAR</th><th>WINNER</th><th>TEAM</th></tr></thead>
                <tbody>
                  {(history || []).slice(0,5).map((h, i) => (
                    <tr key={i}>
                      <td style={{ fontFamily: 'Orbitron, monospace', fontSize: '0.72rem' }}>{h.year}</td>
                      <td style={{ fontWeight: 700, fontSize: '0.8rem' }}>{h.winner}</td>
                      <td style={{ fontSize: '0.72rem', color: '#808080' }}>{h.team}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      </div>
    </PageTransition>
  );
}
