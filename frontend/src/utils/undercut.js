// src/utils/undercut.js
// Undercut maths. The numbers come from ml/undercut.py, which fits them on every
// real undercut attempt since 2023.

/** Seconds behind the leader, or null when a car is lapped or the gap is unknown. */
export function gapSeconds(row) {
  if (!row) return null;
  if (row.position === 1) return 0;
  const text = String(row.gap_to_leader ?? '').trim();
  return /^\+?\d+(\.\d+)?$/.test(text) ? parseFloat(text) : null; // not "1 LAP", "1L", "OUT"
}

/**
 * The attacker stops at the end of the next lap; the defender answers
 * `response` laps later. Rows are timing-table rows.
 * Returns { error } or { gap, margin, chance, attackerAge, defenderAge };
 * margin > 0 means the attacker comes out ahead.
 */
export function simulateUndercut(model, attacker, defender, response) {
  if (!attacker || !defender) return { error: 'Pick two drivers.' };
  const a = gapSeconds(attacker);
  const d = gapSeconds(defender);
  if (a === null || d === null) return { error: 'Both cars must be on the lead lap.' };
  const gap = a - d;
  if (gap <= 0) return { error: `${attacker.driver_code} is already ahead of ${defender.driver_code}.` };
  if (gap > model.max_gap_s) {
    return { error: `${attacker.driver_code} is ${gap.toFixed(1)}s behind. An undercut needs a gap under ${model.max_gap_s}s.` };
  }
  // Tyre ages when the attacker reaches the pits, one lap from now
  const attackerAge = Number(attacker.tyre_age) + 1;
  const defenderAge = Number(defender.tyre_age) + 1;
  if (!Number.isFinite(attackerAge) || !Number.isFinite(defenderAge)) return { error: 'Tyre ages are not known yet.' };
  const c = model.coefficients;
  const margin = model.intercept + c.gap * gap + c.response * response
    + c.defender_age * defenderAge + c.attacker_age * attackerAge;
  const chance = 1 / (1 + Math.exp(-(model.chance_intercept + model.chance_slope * margin)));
  return { gap, margin, chance, attackerAge, defenderAge };
}
