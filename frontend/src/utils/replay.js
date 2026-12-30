// src/utils/replay.js
// Turns a replay file (ml/replay.py) into the same shapes the live pages use.
const COMPOUNDS = { S: 'SOFT', M: 'MEDIUM', H: 'HARD', I: 'INTERMEDIATE', W: 'WET' };

function stintAt(replay, driver, lap) {
  const stints = replay.stints[driver] || [];
  const index = stints.findIndex((s) => s.start <= lap && lap <= s.end);
  return { stint: stints[index], index };
}

/** Timing-table rows at the moment the leader completes `lap`. */
export function timingAt(replay, lap) {
  let ahead = null;
  return replay.frames[lap - 1].map(([number, done, gap, lapsDown, out], i) => {
    const driver = replay.drivers[number];
    const times = replay.lap_times[number] || {};
    const soFar = Object.entries(times).filter(([l]) => Number(l) <= done).map(([, t]) => t);
    const { stint, index } = stintAt(replay, number, done);
    const interval = gap !== null && ahead !== null ? gap - ahead : null;
    ahead = gap;
    const label = out ? 'OUT' : `${lapsDown} LAP${lapsDown > 1 ? 'S' : ''}`;
    return {
      driver_number: Number(number),
      driver_code: driver.code,
      driver_name: driver.name,
      team_name: driver.team,
      position: i + 1,
      laps_done: done,
      out: Boolean(out),
      gap_to_leader: gap !== null ? gap : label,
      interval: i === 0 ? '—' : interval !== null ? interval : '',
      last_lap_time: times[done] ?? null,
      best_lap_time: soFar.length ? Math.min(...soFar) : null,
      compound: stint?.compound || 'UNKNOWN',
      tyre_age: stint ? stint.age + done - stint.start + 1 : null,
      pit_stops: Math.max(index, 0),
    };
  });
}

/** What the models said at the end of a driver's lap, shaped like /api/strategy/predict. */
export function predictionAt(replay, number, done) {
  const p = replay.predictions[number]?.[done];
  if (!p) return null; // the in-lap itself, or a car that is out
  const [score, pit, tyre, stopLap, shap] = p;
  return {
    driver_number: number,
    should_pit: Boolean(pit),
    pit_confidence: score,
    recommended_compound: COMPOUNDS[tyre],
    optimal_pit_lap: stopLap,
    shap_values: replay.features
      .map((feature, i) => ({ feature, value: shap[i], direction: shap[i] > 0 ? 'pit' : 'stay' }))
      .sort((a, b) => Math.abs(b.value) - Math.abs(a.value)),
    actual_stints: (replay.stints[number] || [])
      .filter((s) => s.start <= done)
      .map((s) => ({ compound: s.compound, startLap: s.start, endLap: Math.min(s.end, done) })),
    total_laps: replay.total_laps,
  };
}

/** Data for the lap chart, up to and including `lap`. */
export function lapChartAt(replay, lap) {
  const chart = {};
  replay.frames.slice(0, lap).forEach((frame, i) => {
    frame.forEach(([number, , , , out], position) => {
      if (out) return;
      const driver = replay.drivers[number];
      chart[driver.code] ??= {
        teamName: driver.team,
        laps: [],
        pitLaps: (replay.stints[number] || []).slice(0, -1).map((s) => s.end).filter((l) => l <= lap),
      };
      chart[driver.code].laps.push({ lap: i + 1, position: position + 1 });
    });
  });
  return chart;
}
