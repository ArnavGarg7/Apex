// src/pages/Replay.jsx: Race Replay. Public: static files, no login or backend needed.
import { useEffect, useMemo, useState } from 'react';
import PageTransition from '@/components/animations/PageTransition';
import TimingTable from '@/components/live/TimingTable';
import LapChart from '@/components/live/LapChart';
import StrategyPanel from '@/components/strategy/StrategyPanel';
import UndercutSim from '@/components/strategy/UndercutSim';
import ModelVsReality from '@/components/replay/ModelVsReality';
import { lapChartAt, predictionAt, timingAt } from '@/utils/replay';

const TABS = [['timing', 'TIMING'], ['chart', 'LAP CHART'], ['strategy', 'STRATEGY'], ['reality', 'MODEL VS REALITY']];
const SPEEDS = [1, 2, 4];
const MS_PER_LAP = 1600;

async function loadJson(file) {
  const res = await fetch(`/data/replays/${file}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

function StrategyTab({ replay, rows, lap, driver, onDriver }) {
  const running = rows.filter((r) => !r.out);
  const row = running.find((r) => r.driver_number === driver) || running[0];
  const prediction = predictionAt(replay, row.driver_number, row.laps_done);
  const nextStop = replay.stops
    .filter((s) => s.driver === row.driver_number && s.lap > row.laps_done)
    .sort((a, b) => a.lap - b.lap)[0];

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: 16 }}>
      <div className="panel" style={{ padding: '12px 16px', display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {running.map((r) => (
          <button key={r.driver_number} className={`btn ${r === row ? 'btn-primary' : 'btn-ghost'}`} onClick={() => onDriver(r.driver_number)} style={{ padding: '6px 12px', fontSize: '0.62rem' }}>
            {r.driver_code}
          </button>
        ))}
      </div>
      <div className="panel" style={{ borderLeft: '3px solid #E10600', fontFamily: 'Titillium Web', fontSize: '0.9rem', color: '#ccc' }}>
        <strong>What really happened next:</strong>{' '}
        {nextStop
          ? `${row.driver_code} stopped on lap ${nextStop.lap} for ${nextStop.to.toLowerCase()} tyres.`
          : `${row.driver_code} did not stop again.`}
        {prediction && nextStop && ` The model, on lap ${row.laps_done}, says lap ${prediction.optimal_pit_lap} and ${prediction.recommended_compound.toLowerCase()} tyres.`}
      </div>
      {prediction
        ? <StrategyPanel prediction={prediction} />
        : <div className="panel" style={{ textAlign: 'center', padding: 40, color: '#888', fontFamily: 'Titillium Web' }}>{row.driver_code} is in the pits on this lap.</div>}
      <div className="panel">
        <div className="panel-header">Undercut Simulator (lap {lap})</div>
        <UndercutSim rows={rows} />
      </div>
    </div>
  );
}

export default function Replay() {
  const [races, setRaces] = useState([]);
  const [file, setFile] = useState('');
  const [replay, setReplay] = useState(null);
  const [error, setError] = useState(null);
  const [lap, setLap] = useState(1);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [tab, setTab] = useState('timing');
  const [driver, setDriver] = useState(null);

  useEffect(() => {
    loadJson('index.json')
      .then((list) => { setRaces(list); setFile(list[list.length - 1].file); })
      .catch(() => setError('The replay list could not be loaded. Please refresh the page.'));
  }, []);

  useEffect(() => {
    if (!file) return undefined;
    let current = true;
    setReplay(null); setPlaying(false); setLap(1); setDriver(null); setError(null);
    loadJson(file)
      .then((data) => { if (current) setReplay(data); })
      .catch(() => { if (current) setError('This race could not be loaded. Please try another one.'); });
    return () => { current = false; };
  }, [file]);

  const total = replay?.total_laps ?? 1;
  useEffect(() => {
    if (!playing) return undefined;
    if (lap >= total) { setPlaying(false); return undefined; }
    const id = setTimeout(() => setLap((l) => Math.min(l + 1, total)), MS_PER_LAP / speed);
    return () => clearTimeout(id);
  }, [playing, lap, speed, total]);

  const rows = useMemo(() => (replay ? timingAt(replay, lap) : []), [replay, lap]);
  const chart = useMemo(() => (replay && tab === 'chart' ? lapChartAt(replay, lap) : {}), [replay, lap, tab]);

  const togglePlay = () => {
    if (!playing && lap >= total) setLap(1);
    setPlaying(!playing);
  };

  return (
    <PageTransition>
      <title>APEX | Race Replay</title>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 12, flexWrap: 'wrap', marginBottom: 20 }}>
        <div>
          <h1 style={{ fontSize: '1.2rem', marginBottom: 4 }}>Race Replay</h1>
          <p style={{ color: '#888', fontSize: '0.85rem' }}>Relive a real race lap by lap and see what the models would have said. They never trained on these races.</p>
        </div>
        <select id="replay-race" aria-label="Race" value={file} onChange={(e) => setFile(e.target.value)} className="apex-select" style={{ width: 'auto', maxWidth: '100%' }}>
          {races.map((r) => <option key={r.file} value={r.file}>{r.season} R{r.round} {r.name}</option>)}
        </select>
      </div>

      {error && <div className="panel" style={{ borderTop: '2px solid #E10600', color: '#ccc', fontFamily: 'Titillium Web' }}>{error}</div>}
      {!replay && !error && <div style={{ display: 'flex', justifyContent: 'center', padding: 60 }}><div className="apex-spinner" style={{ width: 36, height: 36 }} /></div>}

      {replay && (
        <>
          <div className="panel" style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap', marginBottom: 16, padding: '14px 18px' }}>
            <button id="replay-play" className="btn btn-primary" onClick={togglePlay} style={{ minWidth: 92 }}>
              {playing ? 'PAUSE' : lap >= total ? 'RESTART' : 'PLAY'}
            </button>
            <input
              id="replay-lap" type="range" min={1} max={total} value={lap} aria-label="Lap"
              onChange={(e) => { setPlaying(false); setLap(Number(e.target.value)); }}
              style={{ flex: '1 1 200px', accentColor: '#E10600' }}
            />
            <span style={{ fontFamily: 'Orbitron, monospace', fontSize: '0.8rem', color: '#fff', minWidth: 90 }}>LAP {lap}/{total}</span>
            <div className="seg-control">
              {SPEEDS.map((s) => <button key={s} className={`seg-btn ${speed === s ? 'active' : ''}`} onClick={() => setSpeed(s)}>{s}x</button>)}
            </div>
            {replay.safety_car.includes(lap) && <span className="badge" style={{ background: '#F59E0B', color: '#111' }}>SAFETY CAR</span>}
          </div>

          <div className="seg-control" style={{ marginBottom: 16, flexWrap: 'wrap' }}>
            {TABS.map(([key, label]) => (
              <button key={key} id={`replay-tab-${key}`} className={`seg-btn ${tab === key ? 'active' : ''}`} onClick={() => setTab(key)}>{label}</button>
            ))}
          </div>

          {tab === 'timing' && <div className="panel"><TimingTable data={rows} /></div>}
          {tab === 'chart' && <div className="panel"><LapChart data={chart} width={900} height={440} animate={false} maxLap={total} /></div>}
          {tab === 'strategy' && <StrategyTab replay={replay} rows={rows} lap={lap} driver={driver} onDriver={setDriver} />}
          {tab === 'reality' && <ModelVsReality replay={replay} lap={lap} driver={driver} onDriver={setDriver} />}
        </>
      )}
    </PageTransition>
  );
}
