// src/components/strategy/UndercutSim.jsx
// Works on any timing table: a live race or a replay.
import { useState } from 'react';
import model from '@/data/undercutModel.json';
import { simulateUndercut } from '@/utils/undercut';

const LABEL = { fontFamily: 'Orbitron, monospace', fontSize: '0.55rem', letterSpacing: '0.1em', color: '#777' };
const SELECT = { background: '#1A1A1A', border: '1px solid #333', color: '#fff', padding: '6px 10px', borderRadius: 4, fontFamily: 'Orbitron, monospace', fontSize: '0.65rem' };

function verdict(chance) {
  if (chance >= 0.6) return { text: 'UNDERCUT IS ON', color: '#39B54A' };
  if (chance >= 0.4) return { text: 'TOSS-UP', color: '#F59E0B' };
  return { text: 'STAY OUT', color: '#909090' };
}

function DriverSelect({ id, label, value, onChange, rows }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <label htmlFor={id} style={LABEL}>{label}</label>
      <select id={id} value={value} onChange={(e) => onChange(Number(e.target.value))} style={SELECT}>
        <option value="">Select driver</option>
        {rows.map((r) => <option key={r.driver_number} value={r.driver_number}>P{r.position} {r.driver_code}</option>)}
      </select>
    </div>
  );
}

export default function UndercutSim({ rows = [] }) {
  const [attacker, setAttacker] = useState('');
  const [defender, setDefender] = useState('');
  const [response, setResponse] = useState(1);

  const running = rows.filter((r) => !r.out);
  const find = (number) => running.find((r) => r.driver_number === number);
  const pickAttacker = (number) => {
    setAttacker(number);
    // The natural target is the car directly ahead
    const ahead = running[running.findIndex((r) => r.driver_number === number) - 1];
    setDefender(ahead?.driver_number ?? '');
  };

  const a = find(attacker);
  const d = find(defender);
  const result = attacker && defender ? simulateUndercut(model, a, d, response) : null;
  const { text, color } = verdict(result?.chance ?? 0);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <DriverSelect id="undercut-attacker" label="PITS FIRST" value={attacker} onChange={pickAttacker} rows={running} />
        <DriverSelect id="undercut-defender" label="CAR TO PASS" value={defender} onChange={setDefender} rows={running} />
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <label htmlFor="undercut-response" style={LABEL}>RIVAL ANSWERS AFTER</label>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <input
              id="undercut-response" type="range" min={1} max={model.max_response_laps} value={response}
              onChange={(e) => setResponse(Number(e.target.value))} style={{ accentColor: '#E10600', width: 120 }}
            />
            <span style={{ fontFamily: 'Orbitron, monospace', fontSize: '0.7rem', color: '#ccc' }}>
              {response} lap{response > 1 ? 's' : ''}
            </span>
          </div>
        </div>
      </div>

      {!result && <div style={{ fontFamily: 'Titillium Web', fontSize: '0.8rem', color: '#777' }}>Pick the driver who pits first. The car ahead is chosen for you.</div>}
      {result?.error && <div style={{ fontFamily: 'Titillium Web', fontSize: '0.8rem', color: '#F59E0B' }}>{result.error}</div>}
      {result && !result.error && (
        <div style={{ display: 'flex', gap: 24, alignItems: 'center', flexWrap: 'wrap' }} data-testid="undercut-result">
          <div style={{ minWidth: 110 }}>
            <div style={{ fontFamily: 'Orbitron, monospace', fontSize: '2rem', fontWeight: 800, color }}>{Math.round(result.chance * 100)}%</div>
            <div style={{ height: 4, background: 'rgba(255,255,255,0.08)', borderRadius: 2 }}>
              <div style={{ width: `${result.chance * 100}%`, height: '100%', background: color, borderRadius: 2, transition: 'width 0.3s ease' }} />
            </div>
          </div>
          <div style={{ flex: 1, minWidth: 220 }}>
            <div style={{ fontFamily: 'Orbitron, monospace', fontSize: '0.8rem', fontWeight: 700, color, marginBottom: 4 }}>{text}</div>
            <div style={{ fontFamily: 'Titillium Web, sans-serif', fontSize: '0.8rem', color: '#aaa', lineHeight: 1.5 }}>
              {a.driver_code} is {result.gap.toFixed(1)}s behind, on {result.attackerAge}-lap tyres against {result.defenderAge}-lap tyres.
              Once both have stopped, expect {a.driver_code} to be {Math.abs(result.margin).toFixed(1)}s {result.margin > 0 ? 'ahead' : 'behind'}.
            </div>
          </div>
        </div>
      )}

      <div style={{ fontFamily: 'Titillium Web', fontSize: '0.7rem', color: '#666' }}>
        Learned from {model.test.trained_on} real undercut attempts. It called {Math.round(model.test.accuracy * 100)}% of
        {' '}{model.test.attempts} attempts in {model.test.season} correctly. Assumes clean stops and no safety car.
      </div>
    </div>
  );
}
