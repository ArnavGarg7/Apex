// src/utils/formatLap.js

/**
 * Format a lap time in seconds to M:SS.mmm
 * @param {number|string|null} seconds
 * @returns {string}
 */
export function formatLapTime(seconds) {
  // The live feed sends lap times already formatted, e.g. "1:23.456"
  if (typeof seconds === 'string' && seconds.includes(':')) return seconds;
  if (seconds == null || seconds === '' || isNaN(seconds)) return '--:--.---';
  const ms = Math.round(Number(seconds) * 1000);
  return `${Math.floor(ms / 60000)}:${((ms % 60000) / 1000).toFixed(3).padStart(6, '0')}`;
}

/**
 * Format a gap string (e.g. "+1.234" or "1 LAP")
 */
export function formatGap(gap) {
  if (!gap || gap === '0') return 'LEADER';
  if (typeof gap === 'string' && gap.includes('LAP')) return gap;
  const n = parseFloat(gap);
  if (isNaN(n)) return gap;
  return n > 0 ? `+${n.toFixed(3)}` : n.toFixed(3);
}
