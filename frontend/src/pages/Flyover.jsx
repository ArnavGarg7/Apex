// src/pages/Flyover.jsx: ride a real qualifying lap in 3D. Public, static data, shareable.
import { useCallback, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import PageTransition from '@/components/animations/PageTransition';
import ShareButton from '@/components/shared/ShareButton';
import FlyoverScene from '@/components/three/FlyoverScene';
import { ALL_CIRCUITS } from '@/utils/circuitList';
import { clock, telemetryAt } from '@/utils/flyover';
import { reducedMotion } from '@/utils/motionPrefs';
import { loadNewest } from '@/utils/replayFiles';

const VIEWS = [['chase', 'Chase'], ['cockpit', 'Cockpit'], ['heli', 'Helicopter'], ['map', 'Whole track']];
const RATES = [0.5, 1, 2];
const TEXT = { fontFamily: 'Titillium Web, sans-serif', fontSize: '0.9rem', color: '#bbb' };
const NUMBER = { fontFamily: 'Orbitron, monospace', fontWeight: 800, color: '#fff' };

const has3D = (() => {
  try { return !!document.createElement('canvas').getContext('webgl2'); } catch { return false; }
})();

function Segments({ options, value, onChange, label }) {
  return (
    <div className="seg-control" role="group" aria-label={label} style={{ flexWrap: 'wrap' }}>
      {options.map(([key, text]) => <button key={key} type="button" aria-pressed={value === key} className={`seg-btn ${value === key ? 'active' : ''}`} onClick={() => onChange(key)}>{text}</button>)}
    </div>
  );
}

export default function Flyover() {
  const [params, setParams] = useSearchParams();
  const track = ALL_CIRCUITS.find((c) => c.id === params.get('track')) || ALL_CIRCUITS.find((c) => c.id === 'spa');
  const view = VIEWS.some(([key]) => key === params.get('view')) ? params.get('view') : 'chase';
  const [lap, setLap] = useState(null);
  const [error, setError] = useState(false);
  const [mode, setMode] = useState('speed');
  const [playing, setPlaying] = useState(!reducedMotion);
  const [rate, setRate] = useState(1);
  const ride = useRef({ at: 0, playing, rate });
  const [hud, setHud] = useState({ at: 0 });
  const drawn = useRef(-1);

  useEffect(() => { ride.current.playing = playing; ride.current.rate = rate; }, [playing, rate]);
  useEffect(() => {
    let current = true;
    setLap(null); setError(false); ride.current.at = 0; drawn.current = -1;
    loadNewest(`laps/${track.id}.json`).then((data) => { if (current) setLap(data); }).catch(() => { if (current) setError(true); });
    return () => { current = false; };
  }, [track.id]);

  // The scene runs at 60 frames a second; the numbers only need about 10
  const onTick = useCallback((at) => {
    if (Math.abs(at - drawn.current) > 0.45) { drawn.current = at; setHud({ at }); }
  }, []);
  const go = (changes) => setParams({ track: track.id, view, ...changes }, { replace: true });

  const now = lap && telemetryAt(lap.points, hud.at);
  const real = !!lap?.lap_time;
  return (
    <PageTransition>
      <title>APEX | Track Flyover</title>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 12, flexWrap: 'wrap', marginBottom: 16 }}>
        <div>
          <h1 style={{ fontSize: '1.2rem', marginBottom: 4 }}>Track Flyover</h1>
          <p style={{ color: '#999', fontSize: '0.9rem' }}>
            {!lap ? 'Ride a real qualifying lap in 3D.' : real ? `${lap.driver}, ${lap.year} qualifying, ${clock(lap.lap_time)}. Real speed, line and height.` : 'Layout only: F1 has not raced here since 2021, so there is no lap data yet. Speed and height are not real.'}
          </p>
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <select id="flyover-track" aria-label="Track" className="apex-select" style={{ width: 'auto' }} value={track.id} onChange={(e) => go({ track: e.target.value })}>
            {ALL_CIRCUITS.map((c) => <option key={c.id} value={c.id}>{c.flag} {c.name}</option>)}
          </select>
          <ShareButton id="flyover-share" label="Share" url={`${window.location.origin}/flyover?track=${track.id}&view=${view}`} text={`Fly a lap of ${track.name} in 3D:`} />
        </div>
      </div>

      <div className="panel" style={{ padding: 0, overflow: 'hidden', position: 'relative', height: 'clamp(340px, 62vh, 680px)' }}>
        {!has3D && <div style={{ ...TEXT, padding: 40, textAlign: 'center' }}>This browser cannot show 3D. Try a newer one, or see the flat map on the Circuits page.</div>}
        {has3D && error && <div style={{ ...TEXT, padding: 40, textAlign: 'center' }}>This lap could not be loaded. Please pick another track.</div>}
        {has3D && !lap && !error && <div style={{ display: 'flex', justifyContent: 'center', padding: 120 }}><div className="apex-spinner" style={{ width: 36, height: 36 }} /></div>}
        {has3D && lap && <FlyoverScene key={track.id} points={lap.points} mode={mode} view={view} ride={ride} onTick={onTick} />}
        {now && (
          <div id="flyover-hud" style={{ position: 'absolute', left: 14, bottom: 14, padding: '12px 16px', borderRadius: 6, background: 'rgba(10,10,12,0.78)', pointerEvents: 'none', display: 'flex', gap: 18, alignItems: 'flex-end' }}>
            <div>
              <div style={{ ...NUMBER, fontSize: '1.9rem', lineHeight: 1, minWidth: 82 }}>{now.speed}</div>
              <div style={{ ...TEXT, fontSize: '0.75rem' }}>km/h</div>
            </div>
            <div>
              <div style={{ ...NUMBER, fontSize: '1.3rem', lineHeight: 1 }}>{now.gear || 'N'}</div>
              <div style={{ ...TEXT, fontSize: '0.75rem' }}>gear</div>
            </div>
            {[['#2EE66B', now.throttle, 'Throttle'], ['#FF2A1F', now.brake ? 100 : 0, 'Brake']].map(([color, value, label]) => (
              <div key={label} title={label} aria-label={`${label} ${value}%`} style={{ width: 10, height: 44, background: '#2a2a2a', borderRadius: 2, display: 'flex', alignItems: 'flex-end' }}>
                <div style={{ width: '100%', height: `${value}%`, background: color, borderRadius: 2 }} />
              </div>
            ))}
            <div style={{ ...NUMBER, fontSize: '0.95rem' }}>{clock(hud.at * lap.step)}</div>
          </div>
        )}
        {lap && (
          <div style={{ ...TEXT, position: 'absolute', right: 14, top: 12, fontSize: '0.75rem', pointerEvents: 'none', textAlign: 'right', color: '#ccc' }}>
            {real && mode === 'speed' && <><div style={{ width: 130, height: 6, borderRadius: 3, background: 'linear-gradient(90deg,#30123b,#28bbec,#a2fc3c,#fb8022,#7a0403)' }} /><div style={{ display: 'flex', justifyContent: 'space-between' }}><span>50</span><span>350 km/h</span></div></>}
            {real && mode === 'pedals' && <div>Green: throttle. Red: brake.</div>}
            {view === 'map' && <div>Drag to turn, scroll to zoom</div>}
          </div>
        )}
      </div>

      {lap && has3D && (
        <div className="panel" style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap', marginTop: 14, padding: '14px 18px' }}>
          <button id="flyover-play" type="button" className="btn btn-primary" style={{ minWidth: 92 }} onClick={() => setPlaying(!playing)}>{playing ? 'Pause' : 'Play'}</button>
          <input
            type="range" aria-label="Place on the lap" min={0} max={lap.points.length - 1} step={0.5} value={hud.at}
            onChange={(e) => { ride.current.at = Number(e.target.value); setHud({ at: ride.current.at }); }}
            style={{ flex: '1 1 180px', accentColor: '#E10600' }}
          />
          <Segments label="Speed of the ride" options={RATES.map((r) => [r, `${r}x`])} value={rate} onChange={setRate} />
          <Segments label="Camera" options={VIEWS} value={view} onChange={(v) => go({ view: v })} />
          {real && <Segments label="Colour of the racing line" options={[['speed', 'Speed'], ['pedals', 'Pedals']]} value={mode} onChange={setMode} />}
        </div>
      )}
    </PageTransition>
  );
}
