// src/pages/Replay.jsx: Race Replay. Public: static files, no login or backend needed.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import PageTransition from '@/components/animations/PageTransition';
import TimingTable from '@/components/live/TimingTable';
import LapChart from '@/components/live/LapChart';
import StrategyPanel from '@/components/strategy/StrategyPanel';
import UndercutSim from '@/components/strategy/UndercutSim';
import RadioTab from '@/components/replay/RadioTab';
import ModelVsReality from '@/components/replay/ModelVsReality';
import SeasonForm from '@/components/replay/SeasonForm';
import ShareButton from '@/components/shared/ShareButton';
import { lapChartAt, predictionAt, timingAt } from '@/utils/replay';
import { loadReplay, loadReplayIndex } from '@/utils/replayFiles';
import { readReplayLink, replayLink } from '@/utils/replayLink';

const TAB_LABELS = [['timing', 'TIMING'], ['chart', 'LAP CHART'], ['strategy', 'STRATEGY'], ['radio', 'TEAM RADIO'], ['reality', 'MODEL VS REALITY']];
const SPEEDS = [1, 2, 4];
const MS_PER_LAP = 1600;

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
  const [params, setParams] = useSearchParams();
  const [races, setRaces] = useState([]);
  const [race, setRace] = useState(null);
  const opening = useRef(null); // where a shared link points, until its race has loaded
  const [replay, setReplay] = useState(null);
  const [error, setError] = useState(null);
  const [lap, setLap] = useState(1);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [tab, setTab] = useState('timing');
  const [driver, setDriver] = useState(null);

  useEffect(() => {
    loadReplayIndex()
      .then((list) => {
        const link = readReplayLink(params.toString(), list);
        opening.current = link;
        setTab(link.tab);
        setRaces(list);
        setRace(link.race);
      })
      .catch(() => setError('The replay list could not be loaded. Please refresh the page.'));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!race) return undefined;
    let current = true;
    setReplay(null); setPlaying(false); setLap(1); setDriver(null); setError(null);
    loadReplay(race)
      .then((data) => {
        if (!current) return;
        const link = opening.current;
        opening.current = null;
        if (link) {
          setLap(Math.min(link.lap, data.total_laps));
          const match = Object.entries(data.drivers).find(([, d]) => d.code === link.driver);
          setDriver(match ? Number(match[0]) : null);
        }
        setReplay(data);
      })
      .catch(() => { if (current) setError('This race could not be loaded. Please try another one.'); });
    return () => { current = false; };
  }, [race]);

  const total = replay?.total_laps ?? 1;
  useEffect(() => {
    if (!playing) return undefined;
    if (lap >= total) { setPlaying(false); return undefined; }
    const id = setTimeout(() => setLap((l) => Math.min(l + 1, total)), MS_PER_LAP / speed);
    return () => clearTimeout(id);
  }, [playing, lap, speed, total]);

  // Keep the address bar on this moment, so copying it works too
  const link = race && replay ? replayLink({ file: race.file, lap, driver: driver && replay.drivers[driver]?.code, tab }) : null;
  useEffect(() => {
    if (link && !playing) setParams(link.split('?')[1], { replace: true });
  }, [link, playing]); // eslint-disable-line react-hooks/exhaustive-deps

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
        <select id="replay-race" aria-label="Race" value={race?.file || ''} onChange={(e) => setRace(races.find((r) => r.file === e.target.value))} className="apex-select" style={{ width: 'auto', maxWidth: '100%' }}>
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
            <ShareButton id="replay-share" label="Share this moment" url={() => `${window.location.origin}${link}`} />
            {replay.safety_car.includes(lap) && <span className="badge" style={{ background: '#F59E0B', color: '#111' }}>SAFETY CAR</span>}
          </div>

          <div className="seg-control" style={{ marginBottom: 16, flexWrap: 'wrap' }}>
            {TAB_LABELS.map(([key, label]) => (
              <button key={key} id={`replay-tab-${key}`} className={`seg-btn ${tab === key ? 'active' : ''}`} onClick={() => setTab(key)}>{label}</button>
            ))}
          </div>

          {tab === 'timing' && <div className="panel"><TimingTable data={rows} /></div>}
          {tab === 'chart' && <div className="panel"><LapChart data={chart} width={900} height={440} animate={false} maxLap={total} /></div>}
          {tab === 'strategy' && <StrategyTab replay={replay} rows={rows} lap={lap} driver={driver} onDriver={setDriver} />}
          {tab === 'radio' && <RadioTab file={race.file} replay={replay} lap={lap} driver={driver} onDriver={setDriver} />}
          {tab === 'reality' && (
            <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: 16 }}>
              <div className="panel" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 14, flexWrap: 'wrap', padding: '14px 18px' }}>
                <span style={{ fontFamily: 'Titillium Web', fontSize: '0.9rem', color: '#ccc' }}>Think you can do better?</span>
                <Link to={`/beat-the-model?race=${race.file.replace('.json', '')}`} className="btn btn-primary" style={{ textDecoration: 'none', color: '#fff' }}>Beat the Model</Link>
              </div>
              <ModelVsReality replay={replay} lap={lap} driver={driver} onDriver={setDriver} />
              <SeasonForm races={races} current={race.file} onPick={setRace} />
            </div>
          )}
        </>
      )}
    </PageTransition>
  );
}
