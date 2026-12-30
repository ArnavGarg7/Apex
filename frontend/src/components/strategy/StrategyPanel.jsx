// src/components/strategy/StrategyPanel.jsx
// Model output for one driver. Shared by the live Strategy page and Race Replay.
import { Suspense } from 'react';
import TyreStintBar from '@/components/strategy/TyreStintBar';
import PitGauge from '@/components/strategy/PitGauge';
import ShapWaterfall from '@/components/strategy/ShapWaterfall';
import TyreScene from '@/components/three/TyreScene';
import CompoundBadge from '@/components/shared/CompoundBadge';

export default function StrategyPanel({ prediction }) {
  const compound = prediction.recommended_compound || 'UNKNOWN';
  return (
    <>
      <div style={{ fontFamily: 'Titillium Web', fontSize: '0.75rem', color: '#F59E0B' }}>
        Experimental. The percentage is the real chance of a stop on the very next lap. On an average lap that is about 3%.
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 16 }}>
        <div className="panel" style={{ flex: '1 1 340px', minWidth: 0 }}>
          <div className="panel-header">Chance of a stop</div>
          <PitGauge confidence={prediction.pit_confidence} isPitWindow={prediction.should_pit} />
        </div>
        <div className="panel" style={{ flex: '0 1 220px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12, padding: 20 }}>
          <div className="panel-header">Next Tyre</div>
          <Suspense fallback={null}>
            <TyreScene compound={compound} />
          </Suspense>
          <CompoundBadge compound={compound} size="lg" showName />
        </div>
      </div>
      <div className="panel" style={{ overflowX: 'auto' }}>
        <div className="panel-header">Tyre Stint History</div>
        <TyreStintBar
          stints={prediction.actual_stints || []}
          totalLaps={prediction.total_laps || 60}
          pitLapPrediction={prediction.optimal_pit_lap}
          confidence={prediction.pit_confidence}
        />
      </div>
      <div className="panel" style={{ overflowX: 'auto' }}>
        <div className="panel-header">AI Decision Factors (SHAP)</div>
        <ShapWaterfall shapValues={prediction.shap_values || []} />
      </div>
    </>
  );
}
