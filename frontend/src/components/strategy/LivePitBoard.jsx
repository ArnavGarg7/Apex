// Live: every running car, sorted by the chance of a stop on the next lap
import { useCallback, useState } from 'react';
import CompoundBadge from '@/components/shared/CompoundBadge';
import { useLivePoll } from '@/hooks/useLivePoll';
import { getTeamColor } from '@/utils/f1Colors';

export default function LivePitBoard({ live, selected, onSelect }) {
  const [rows, setRows] = useState([]);
  const receive = useCallback((data) => setRows([...data].sort((a, b) => b.pit_confidence - a.pit_confidence)), []);
  useLivePoll('/api/strategy/board', receive, 15000, live);
  if (!rows.length) return null;
  return (
    <div className="panel" id="pit-board">
      <div className="panel-header">Who stops next?</div>
      <div style={{ overflowX: 'auto' }}>
        <table className="apex-table">
          <thead><tr><th>DRIVER</th><th>POS</th><th>TYRE</th><th style={{ minWidth: 150 }}>STOPS NEXT LAP</th><th>EXPECTED</th><th>NEXT TYRE</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.driver_number} onClick={() => onSelect(r.driver_number)} style={{ cursor: 'pointer', background: selected === r.driver_number ? 'rgba(225,6,0,0.12)' : undefined }}>
                <td><button type="button" onClick={() => onSelect(r.driver_number)} style={{ background: 'none', border: 'none', borderLeft: `3px solid ${getTeamColor(r.team_name)}`, paddingLeft: 8, color: '#fff', fontWeight: 700, cursor: 'pointer' }}>{r.driver_code}</button></td>
                <td>P{r.position}</td>
                <td><CompoundBadge compound={r.compound} /> {r.tyre_age}</td>
                <td>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <div style={{ flex: 1, height: 8, background: '#222', borderRadius: 2 }}>
                      <div style={{ width: `${Math.min(r.pit_confidence * 200, 100)}%`, height: '100%', borderRadius: 2, background: r.should_pit ? '#E10600' : '#777' }} />
                    </div>
                    <span style={{ minWidth: 44, textAlign: 'right' }}>{(100 * r.pit_confidence).toFixed(1)}%</span>
                  </div>
                </td>
                <td>Lap {r.optimal_pit_lap}</td>
                <td><CompoundBadge compound={r.recommended_compound} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div style={{ fontFamily: 'Titillium Web', fontSize: '0.75rem', color: '#888', marginTop: 10 }}>A full bar means 50%. Red: the pit window is open. Tap a driver for the details.</div>
    </div>
  );
}
