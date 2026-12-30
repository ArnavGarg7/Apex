// Team radio in the replay: clips appear on the lap they were sent
import { useEffect, useRef, useState } from 'react';
import { getTeamColor } from '@/utils/f1Colors';
import { MOODS, clipsAt, moodCounts } from '@/utils/radio';
import { loadNewest } from '@/utils/replayFiles';

const TEXT = { fontFamily: 'Titillium Web, sans-serif', fontSize: '0.9rem', color: '#ccc', lineHeight: 1.45 };

function Mood({ mood }) {
  const { label, color } = MOODS[mood];
  return <span style={{ ...TEXT, fontSize: '0.75rem', color, border: `1px solid ${color}`, borderRadius: 20, padding: '1px 10px', whiteSpace: 'nowrap' }}>{label}</span>;
}

export default function RadioTab({ file, replay, lap, driver, onDriver }) {
  const [clips, setClips] = useState(null);
  const [playing, setPlaying] = useState(null);
  const [broken, setBroken] = useState(null);
  const audio = useRef(null);

  useEffect(() => {
    let current = true;
    setClips(null);
    loadNewest(`radio/${file}`).then((d) => d.clips).catch(() => []).then((c) => { if (current) setClips(c); });
    return () => { current = false; audio.current?.pause(); };
  }, [file]);

  const toggle = (url) => {
    audio.current?.pause();
    if (playing === url) { setPlaying(null); return; }
    const sound = new Audio(url);
    const failed = () => { setBroken(url); setPlaying(null); };
    sound.onended = () => setPlaying((p) => (p === url ? null : p));
    sound.onerror = failed;
    sound.play().catch((e) => { if (e.name !== 'AbortError') failed(); });
    audio.current = sound;
    setBroken(null);
    setPlaying(url);
  };

  if (!clips) return <div style={{ display: 'flex', justifyContent: 'center', padding: 50 }}><div className="apex-spinner" style={{ width: 32, height: 32 }} /></div>;
  if (!clips.length) return <div className="panel" style={TEXT}>No team radio was published in the data for this race. Try a race from Round 5 onwards.</div>;

  const talkers = [...new Set(clips.map((c) => c.driver))].filter((n) => replay.drivers[n]).sort((a, b) => replay.drivers[a].code.localeCompare(replay.drivers[b].code));
  const chosen = talkers.includes(driver) ? driver : null;
  const shown = clipsAt(clips, lap, chosen);
  const moods = moodCounts(shown);
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: 16 }}>
      <div className="panel" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 14, flexWrap: 'wrap', padding: '14px 18px' }}>
        <span style={TEXT}>{shown.length} of {clips.filter((c) => !chosen || c.driver === chosen).length} clips sent by lap {lap}</span>
        <select id="radio-driver" className="apex-select" aria-label="Driver" style={{ width: 'auto' }} value={chosen || ''} onChange={(e) => onDriver(Number(e.target.value) || null)}>
          <option value="">All drivers</option>
          {talkers.map((n) => <option key={n} value={n}>{replay.drivers[n].code}</option>)}
        </select>
      </div>

      {moods.some((m) => m.count) && (
        <div className="panel" id="radio-moods">
          <div className="panel-header">Mood so far</div>
          <div style={{ display: 'flex', height: 14, gap: 2, marginBottom: 12 }}>
            {moods.filter((m) => m.count).map((m) => <div key={m.mood} style={{ flex: m.share, background: MOODS[m.mood].color, borderRadius: 2 }} />)}
          </div>
          <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
            {moods.filter((m) => m.count).map((m) => <span key={m.mood} style={{ ...TEXT, fontSize: '0.8rem' }}><strong style={{ color: MOODS[m.mood].color }}>{m.count}</strong> {MOODS[m.mood].label.toLowerCase()}</span>)}
          </div>
        </div>
      )}

      <div className="panel" id="radio-clips" style={{ padding: 0 }}>
        {!shown.length && <div style={{ ...TEXT, padding: 24 }}>Nothing yet. Press play and wait for the first message.</div>}
        {shown.map((c) => {
          const who = replay.drivers[c.driver];
          return (
            <div key={c.url} style={{ display: 'flex', alignItems: 'center', gap: 14, padding: '12px 18px', borderBottom: '1px solid #222', borderLeft: `3px solid ${getTeamColor(who?.team)}` }}>
              <button type="button" aria-label={`${playing === c.url ? 'Stop' : 'Play'} the message from ${who?.code || c.driver} on lap ${c.lap}`} onClick={() => toggle(c.url)} style={{ width: 40, height: 40, padding: 0, borderRadius: '50%', flexShrink: 0, border: 'none', cursor: 'pointer', background: playing === c.url ? '#E10600' : '#333' }}>
                <svg viewBox="0 0 24 24" width="22" height="22" fill="#fff" style={{ display: 'block', margin: '0 auto' }}>{playing === c.url ? <rect x="6" y="6" width="12" height="12" rx="1" /> : <path d="M8 5v14l11-7z" />}</svg>
              </button>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
                  <strong style={{ fontFamily: 'Orbitron, monospace', fontSize: '0.8rem', color: '#fff' }}>{who?.code || c.driver}</strong>
                  <span style={{ ...TEXT, fontSize: '0.8rem', color: '#999' }}>Lap {c.lap}</span>
                  {MOODS[c.mood] && <Mood mood={c.mood} />}
                </div>
                {c.summary && <div style={{ ...TEXT, marginTop: 4 }}>{c.summary}</div>}
                {broken === c.url && <div style={{ ...TEXT, fontSize: '0.8rem', color: '#F59E0B', marginTop: 4 }}>F1 no longer offers this clip.</div>}
              </div>
            </div>
          );
        })}
      </div>
      <div style={{ ...TEXT, fontSize: '0.75rem', color: '#888' }}>Audio plays from Formula 1&apos;s own server. Moods and summaries are written by AI and can be wrong.</div>
    </div>
  );
}
