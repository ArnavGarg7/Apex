// src/utils/replayLink.js: a link for every moment of every replay
export const TABS = ['timing', 'chart', 'strategy', 'radio', 'reality'];

/** /replay?race=2026-23&lap=34&driver=VER&tab=strategy */
export function replayLink({ file, lap, driver, tab }) {
  const params = new URLSearchParams({ race: file.replace('.json', '') });
  if (lap > 1) params.set('lap', lap);
  if (driver) params.set('driver', driver);
  if (tab && tab !== 'timing') params.set('tab', tab);
  return `/replay?${params}`;
}

/** Links can be old or mistyped, so everything is checked. */
export function readReplayLink(search, races) {
  const params = new URLSearchParams(search);
  const race = races.find((r) => r.file === `${params.get('race')}.json`) || races[races.length - 1];
  const lap = Math.trunc(Number(params.get('lap'))) || 1;
  return {
    race,
    lap: Math.min(Math.max(lap, 1), race.total_laps),
    driver: params.get('driver')?.toUpperCase() || null,
    tab: TABS.includes(params.get('tab')) ? params.get('tab') : TABS[0],
  };
}
