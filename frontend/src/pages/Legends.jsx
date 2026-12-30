// src/pages/Legends.jsx: compare any two drivers since 1950. Public, static data, shareable.
import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import PageTransition from '@/components/animations/PageTransition';
import ShareButton from '@/components/shared/ShareButton';
import { career, comparison, duels, findDriver, searchDrivers, seasons, teamsOf } from '@/utils/legends';
import { loadNewest } from '@/utils/replayFiles';

const COLORS = ['#E10600', '#3B9BFF'];
const TEXT = { fontFamily: 'Titillium Web, sans-serif', fontSize: '0.9rem', color: '#bbb', lineHeight: 1.5 };
const NUMBER = { fontFamily: 'Orbitron, monospace', fontWeight: 800, color: '#fff' };
const MATCHUPS = [
  ['ayrton-senna', 'alain-prost'], ['ayrton-senna', 'michael-schumacher'], ['lewis-hamilton', 'michael-schumacher'],
  ['juan-manuel-fangio', 'jim-clark'], ['max-verstappen', 'lewis-hamilton'], ['niki-lauda', 'james-hunt'], ['kimi-antonelli', 'george-russell'],
];

function Picker({ label, color, driver, drivers, onPick }) {
  const [text, setText] = useState(null); // null: show the chosen driver
  const found = useMemo(() => (text === null ? [] : searchDrivers(drivers, text)), [drivers, text]);
  const pick = (d) => { setText(null); onPick(d); };
  return (
    <div style={{ position: 'relative' }}>
      <input
        className="apex-select" aria-label={label} placeholder="Type a name" value={text ?? driver.name}
        onFocus={(e) => e.target.select()} onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && found[0]) { pick(found[0]); e.target.blur(); } if (e.key === 'Escape') setText(null); }}
        onBlur={() => setTimeout(() => setText(null), 200)}
        style={{ width: '100%', borderLeft: `3px solid ${color}`, fontSize: '1rem', padding: '12px 14px' }}
      />
      {text !== null && text.trim() && (
        <div className="panel" style={{ position: 'absolute', zIndex: 20, top: '100%', left: 0, right: 0, padding: 6 }}>
          {found.map((d) => (
            <button key={d.id} type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => pick(d)} style={{ ...TEXT, display: 'flex', justifyContent: 'space-between', gap: 10, width: '100%', textAlign: 'left', background: 'none', border: 'none', color: '#eee', padding: '9px 10px', cursor: 'pointer' }}>
              <span>{d.name}</span><span style={{ color: '#888' }}>{d.country}</span>
            </button>
          ))}
          {!found.length && <div style={{ ...TEXT, padding: '8px 10px' }}>No driver with that name has started a Grand Prix.</div>}
        </div>
      )}
    </div>
  );
}

function Card({ driver, stats, teams, color }) {
  return (
    <div className="panel" style={{ borderTop: `3px solid ${color}` }}>
      <div style={{ ...NUMBER, fontSize: 'clamp(0.95rem, 2.6vw, 1.3rem)', lineHeight: 1.3 }}>{driver.name}</div>
      <div style={{ ...TEXT, marginTop: 6 }}>{driver.country}, born {driver.born}. Raced {stats.from === stats.to ? `in ${stats.from}` : `${stats.from}–${stats.to}`}.</div>
      <div style={{ ...TEXT, color: '#fff', marginTop: 10 }}>
        {stats.titles ? `Champion in ${driver.titles.join(', ')}` : stats.best ? `Best season: P${stats.best} in the championship` : 'Never ranked in the championship'}
      </div>
      <div style={{ ...TEXT, fontSize: '0.8rem', color: '#999', marginTop: 6 }}>{teams.slice(0, 6).join(', ')}{teams.length > 6 && ` and ${teams.length - 6} more`}</div>
    </div>
  );
}

function Bars({ rows }) {
  return rows.map((r) => {
    const top = Math.max(r.a, r.b) || 1;
    return (
      <div key={r.label} style={{ marginBottom: 14 }}>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr auto 1fr', alignItems: 'baseline', gap: 10, marginBottom: 5 }}>
          <span style={{ ...NUMBER, fontSize: '0.95rem', color: r.a >= r.b ? '#fff' : '#888' }}>{r.format(r.a)}</span>
          <span style={{ ...TEXT, fontSize: '0.8rem' }}>{r.label}</span>
          <span style={{ ...NUMBER, fontSize: '0.95rem', textAlign: 'right', color: r.b >= r.a ? '#fff' : '#888' }}>{r.format(r.b)}</span>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 4 }}>
          {[r.a, r.b].map((v, i) => (
            <div key={COLORS[i]} style={{ height: 8, background: '#222', borderRadius: 2, display: 'flex', justifyContent: i ? 'flex-start' : 'flex-end' }}>
              <div style={{ width: `${(100 * v) / top}%`, background: COLORS[i], borderRadius: 2, transition: 'width 0.5s' }} />
            </div>
          ))}
        </div>
      </div>
    );
  });
}

/** Championship position in each season of the career, so different eras line up. */
function CareerChart({ lines }) {
  const W = 640;
  const H = 250;
  const length = Math.max(...lines.map((l) => l.data.length), 2);
  const worst = Math.min(Math.max(...lines.flatMap((l) => l.data.map((s) => s.place || 1)), 5), 22);
  const x = (n) => 34 + ((n - 1) / (length - 1)) * (W - 50);
  const y = (place) => 14 + ((Math.min(place ?? worst, worst) - 1) / (worst - 1)) * (H - 46);
  return (
    <div style={{ overflowX: 'auto' }}>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', minWidth: 420, display: 'block' }} role="img" aria-label="Championship position in each season of both careers">
        {[1, 5, 10, 15, 20].filter((p) => p <= worst).map((p) => (
          <g key={p}><line x1={34} x2={W - 16} y1={y(p)} y2={y(p)} stroke="#2a2a2a" /><text x={26} y={y(p) + 4} fill="#888" fontSize="11" textAnchor="end">P{p}</text></g>
        ))}
        {Array.from({ length }, (_, i) => i + 1).filter((n) => n === 1 || n % 5 === 0).map((n) => <text key={n} x={x(n)} y={H - 8} fill="#888" fontSize="11" textAnchor="middle">{n}</text>)}
        {lines.map(({ color, data, name }) => (
          <g key={name}>
            <polyline points={data.map((s) => `${x(s.n)},${y(s.place)}`).join(' ')} fill="none" stroke={color} strokeWidth="2" opacity="0.6" />
            {data.map((s) => (
              <circle key={s.year} cx={x(s.n)} cy={y(s.place)} r={s.place === 1 ? 6 : 3.5} fill={s.place === 1 ? color : '#111'} stroke={color} strokeWidth="2">
                <title>{`${name} ${s.year}: ${s.place ? `P${s.place}` : 'not ranked'}, ${s.wins} wins in ${s.races} races`}</title>
              </circle>
            ))}
          </g>
        ))}
      </svg>
    </div>
  );
}

function Duel({ title, tally, names }) {
  return (
    <div>
      <div style={{ ...TEXT, color: '#fff', marginBottom: 8 }}>{title}: {tally.races} {tally.races === 1 ? 'race' : 'races'}</div>
      {[['Finished ahead', tally.a, tally.b], ['Started ahead', tally.gridA, tally.gridB]].map(([label, a, b]) => (
        <div key={label} style={{ marginBottom: 10 }}>
          <div style={{ ...TEXT, fontSize: '0.8rem', display: 'flex', justifyContent: 'space-between' }}><span>{names[0]} {a}</span><span>{label}</span><span>{b} {names[1]}</span></div>
          <div style={{ display: 'flex', height: 10, gap: 2, marginTop: 4 }}>
            <div style={{ flex: a || 0.001, background: COLORS[0], borderRadius: 2 }} /><div style={{ flex: b || 0.001, background: COLORS[1], borderRadius: 2 }} />
          </div>
        </div>
      ))}
    </div>
  );
}

export default function Legends() {
  const [params, setParams] = useSearchParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);
  const [mode, setMode] = useState('rates');

  useEffect(() => { loadNewest('legends.json').then(setData).catch(() => setError(true)); }, []);

  const pair = data && [findDriver(data.drivers, params.get('a')) || findDriver(data.drivers, MATCHUPS[0][0]), findDriver(data.drivers, params.get('b')) || findDriver(data.drivers, MATCHUPS[0][1])];
  const choose = (a, b) => setParams({ a, b }, { replace: true });
  const view = useMemo(() => {
    if (!pair) return null;
    return { stats: pair.map((d) => career(d, data.races)), lines: pair.map((d, i) => ({ name: d.name, color: COLORS[i], data: seasons(d, data.races) })), duel: duels(...pair), teams: pair.map((d) => teamsOf(d, data.teams)) };
  }, [data, pair?.[0].id, pair?.[1].id]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <PageTransition>
      <title>APEX | Legends</title>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 12, flexWrap: 'wrap', marginBottom: 20 }}>
        <div>
          <h1 style={{ fontSize: '1.2rem', marginBottom: 4 }}>Legends Head to Head</h1>
          <p style={{ color: '#999', fontSize: '0.9rem' }}>Compare any two drivers who have started a Grand Prix since 1950.</p>
        </div>
        {pair && <ShareButton id="legends-share" label="Share this duel" url={`${window.location.origin}/legends?a=${pair[0].id}&b=${pair[1].id}`} text={`${pair[0].name} vs ${pair[1].name}: who was better?`} />}
      </div>

      {error && <div className="panel" style={{ ...TEXT, borderTop: '2px solid #E10600' }}>The driver history could not be loaded. Please refresh the page.</div>}
      {!data && !error && <div style={{ display: 'flex', justifyContent: 'center', padding: 60 }}><div className="apex-spinner" style={{ width: 36, height: 36 }} /></div>}

      {view && (
        <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: 16 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)', gap: 14 }}>
            <Picker label="First driver" color={COLORS[0]} driver={pair[0]} drivers={data.drivers} onPick={(d) => choose(d.id, pair[1].id)} />
            <Picker label="Second driver" color={COLORS[1]} driver={pair[1]} drivers={data.drivers} onPick={(d) => choose(pair[0].id, d.id)} />
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {MATCHUPS.map(([a, b]) => {
              const [x, y] = [findDriver(data.drivers, a), findDriver(data.drivers, b)];
              return <button key={a + b} type="button" onClick={() => choose(a, b)} style={{ ...TEXT, fontSize: '0.8rem', background: 'none', border: '1px solid #333', borderRadius: 20, padding: '6px 14px', cursor: 'pointer' }}>{x.last} vs {y.last}</button>;
            })}
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)', gap: 14 }}>
            {pair.map((d, i) => <Card key={COLORS[i]} driver={d} stats={view.stats[i]} teams={view.teams[i]} color={COLORS[i]} />)}
          </div>
          <div className="panel" id="legends-bars">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 18 }}>
              <div style={{ ...TEXT, fontSize: '0.85rem' }}>{mode === 'rates' ? 'Shares are the fairer view: a season had 7 races in 1950 and up to 24 today.' : 'Totals favour modern drivers, who race far more often.'}</div>
              <div className="seg-control">
                {[['rates', 'Per race'], ['totals', 'Totals']].map(([key, label]) => <button key={key} className={`seg-btn ${mode === key ? 'active' : ''}`} onClick={() => setMode(key)}>{label}</button>)}
              </div>
            </div>
            <Bars rows={comparison(...view.stats, mode)} />
          </div>
          <div className="panel">
            <div className="panel-header">On track together</div>
            {view.duel.all.races === 0
              ? <div style={TEXT}>They never raced each other.</div>
              : (
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 280px), 1fr))', gap: 28 }}>
                  <Duel title="All races" tally={view.duel.all} names={pair.map((d) => d.last)} />
                  {view.duel.team.races > 0 && <Duel title="As teammates" tally={view.duel.team} names={pair.map((d) => d.last)} />}
                </div>
              )}
          </div>
          <div className="panel">
            <div className="panel-header">Championship position by season of the career</div>
            <CareerChart lines={view.lines} />
            <div style={{ ...TEXT, fontSize: '0.8rem', marginTop: 8 }}>A filled dot is a title. Numbers below count seasons, so careers from different eras line up. At the bottom: not ranked that season.</div>
          </div>
          <div style={{ ...TEXT, fontSize: '0.75rem', color: '#888' }}>Data: <a href="https://github.com/f1db/f1db" target="_blank" rel="noreferrer" style={{ color: '#aaa' }}>F1DB</a>, CC BY 4.0, {data.races.length} races up to {data.races[data.races.length - 1]}.</div>
        </div>
      )}
    </PageTransition>
  );
}
