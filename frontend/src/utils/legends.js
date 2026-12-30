// src/utils/legends.js: career numbers from legends.json (see scripts/update_legends.py)

/** The flat results list as [{race, place, grid, team, pole, fastest}] */
export function starts(driver) {
  const out = [];
  for (let i = 0; i < driver.results.length; i += 5) {
    const [race, place, grid, team, honours] = driver.results.slice(i, i + 5);
    out.push({ race, place, grid, team, pole: honours % 2 === 1, fastest: honours >= 2 });
  }
  return out;
}

export function career(driver, races) {
  const all = starts(driver);
  const count = (test) => all.filter(test).length;
  const years = [...new Set(all.map((s) => races[s.race]))];
  const places = Object.values(driver.standings);
  return {
    starts: all.length,
    seasons: years.length,
    from: years[0],
    to: years[years.length - 1],
    titles: driver.titles.length,
    wins: count((s) => s.place === 1),
    podiums: count((s) => s.place >= 1 && s.place <= 3),
    poles: count((s) => s.pole) + (driver.unused_poles || 0),
    fastest: count((s) => s.fastest),
    finished: count((s) => s.place > 0),
    best: places.length ? Math.min(...places) : null,
  };
}

const share = (part, whole) => (whole ? (100 * part) / whole : 0);

/**
 * Rows to compare. Shares come first because seasons grew from 7 races to 24,
 * so totals favour modern drivers. `lower` marks rows where a smaller number is better.
 */
export function comparison(a, b, mode) {
  const row = (label, value, format) => ({ label, a: value(a), b: value(b), format });
  const percent = (v) => `${v.toFixed(1)}%`;
  if (mode === 'totals') {
    return [
      row('World titles', (c) => c.titles, String), row('Wins', (c) => c.wins, String),
      row('Podiums', (c) => c.podiums, String), row('Poles', (c) => c.poles, String),
      row('Fastest laps', (c) => c.fastest, String), row('Races', (c) => c.starts, String),
    ];
  }
  return [
    row('Seasons won', (c) => share(c.titles, c.seasons), percent), row('Races won', (c) => share(c.wins, c.starts), percent),
    row('On the podium', (c) => share(c.podiums, c.starts), percent), row('Pole position', (c) => share(c.poles, c.starts), percent),
    row('Fastest lap', (c) => share(c.fastest, c.starts), percent), row('Classified at the finish', (c) => share(c.finished, c.starts), percent),
  ];
}

/** Races both started: who came home first, overall and in the same team. */
export function duels(a, b) {
  const other = new Map(starts(b).map((s) => [s.race, s]));
  const tally = () => ({ races: 0, a: 0, b: 0, gridA: 0, gridB: 0 });
  const all = tally();
  const team = tally();
  for (const mine of starts(a)) {
    const theirs = other.get(mine.race);
    if (theirs) {
      for (const t of mine.team === theirs.team ? [all, team] : [all]) {
        t.races += 1;
        // Not classified counts as behind; if neither was classified nobody scores
        if (mine.place !== theirs.place) {
          if (mine.place && (!theirs.place || mine.place < theirs.place)) t.a += 1;
          else t.b += 1;
        }
        if (mine.grid && theirs.grid) t[mine.grid < theirs.grid ? 'gridA' : 'gridB'] += 1;
      }
    }
  }
  return { all, team };
}

/** [{n: season of the career, year, place, wins, races}] */
export function seasons(driver, races) {
  const byYear = new Map();
  for (const s of starts(driver)) {
    const year = races[s.race];
    const entry = byYear.get(year) || { year, races: 0, wins: 0, place: driver.standings[year] ?? null };
    entry.races += 1;
    entry.wins += s.place === 1;
    byYear.set(year, entry);
  }
  return [...byYear.values()].map((s, i) => ({ n: i + 1, ...s }));
}

/** Teams in the order the driver joined them. */
export const teamsOf = (driver, names) => [...new Set(starts(driver).map((s) => s.team))].map((t) => names[t]);

const plain = (text) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

/** Find a driver by id, exact name, or the best match for what was typed. */
export function findDriver(drivers, text) {
  const q = plain((text || '').trim());
  if (!q) return null;
  return drivers.find((d) => d.id === q || plain(d.name) === q) || null;
}

/** Drivers are sorted by number of starts, so well-known names come first. */
export function searchDrivers(drivers, text, limit = 8) {
  const q = plain((text || '').trim());
  if (!q) return [];
  const names = drivers.map((d) => [d, plain(d.name)]);
  const start = names.filter(([, n]) => n.split(' ').some((w) => w.startsWith(q)) || n.startsWith(q));
  return start.slice(0, limit).map(([d]) => d);
}
