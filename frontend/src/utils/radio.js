// src/utils/radio.js: team radio clips and their moods (see scripts/update_radio.py)
export const MOODS = {
  happy: { label: 'Happy', color: '#2EE66B' },
  calm: { label: 'Calm', color: '#64C4FF' },
  tense: { label: 'Tense', color: '#F5C542' },
  frustrated: { label: 'Frustrated', color: '#FF8A3D' },
  angry: { label: 'Angry', color: '#FF3B30' },
};

/** Clips sent up to this lap, newest first. */
export const clipsAt = (clips, lap, driver = null) => clips
  .filter((c) => c.lap <= lap && (!driver || c.driver === driver)).reverse();

/** [{mood, count, share}] in the fixed order from happy to angry */
export function moodCounts(clips) {
  const known = clips.filter((c) => MOODS[c.mood]);
  return Object.keys(MOODS).map((mood) => {
    const count = known.filter((c) => c.mood === mood).length;
    return { mood, count, share: known.length ? count / known.length : 0 };
  });
}
