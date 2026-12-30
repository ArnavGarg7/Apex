// src/utils/game.js: rules of "Beat the Model"
import { predictionAt, timingAt } from './replay.js';

export const QUESTIONS = 5;
export const WINDOW_LAPS = 20; // how far ahead a guess can be
const MIN_LEAD = 4;
const MAX_LEAD = 12;

/** Small seeded random generator, so a shared link gives everybody the same game. */
function randomFrom(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * Real stops to guess. The question comes 4-12 laps before the stop, chosen at
 * random so that being asked says little about when the stop is. Stops under a
 * safety car are left out: nobody can see those coming.
 */
export function pickQuestions(replay, seed) {
  const random = randomFrom(seed);
  const calm = new Set(replay.safety_car);
  const options = [];
  for (const stop of replay.stops) {
    const stint = (replay.stints[stop.driver] || []).find((s) => s.end === stop.lap);
    if (stint && !calm.has(stop.lap) && !calm.has(stop.lap - 1) && stop.to !== 'UNKNOWN') {
      const lead = MIN_LEAD + Math.floor(random() * (MAX_LEAD - MIN_LEAD + 1));
      const asked = stop.lap - lead;
      const model = asked >= stint.start + 2 && !calm.has(asked) ? predictionAt(replay, stop.driver, asked) : null;
      if (model) options.push({ driver: stop.driver, asked, lap: stop.lap, tyre: stop.to, model: { lap: model.optimal_pit_lap, tyre: model.recommended_compound }, order: random() });
    }
  }
  const drivers = new Set();
  return options
    .sort((a, b) => a.order - b.order)
    .filter((q) => !drivers.has(q.driver) && drivers.add(q.driver))
    .slice(0, QUESTIONS)
    .sort((a, b) => a.asked - b.asked);
}

/** 5 points for the exact lap, one less per lap out, and 3 for the right tyre. */
export function score(question, guess) {
  const lap = Math.max(5 - Math.abs(guess.lap - question.lap), 0);
  const tyre = guess.tyre === question.tyre ? 3 : 0;
  return { lap, tyre, total: lap + tyre };
}

/** What a strategist would know at that moment. */
export function situation(replay, question) {
  // The first frame where this driver has completed the lap in question
  const at = replay.frames.findIndex((frame) => frame.some(([n, done]) => Number(n) === question.driver && done >= question.asked)) + 1;
  const rows = timingAt(replay, at);
  const place = rows.findIndex((r) => r.driver_number === question.driver);
  const stints = replay.stints[question.driver].filter((s) => s.start <= question.asked);
  const fitted = {};
  Object.entries(replay.stints).forEach(([n, runs]) => runs.slice(1).forEach((s) => {
    if (Number(n) !== question.driver && s.start <= question.asked) fitted[s.compound] = (fitted[s.compound] || 0) + 1;
  }));
  return { row: rows[place], ahead: rows[place - 1], behind: rows[place + 1], stints, fitted, raceLap: at };
}
