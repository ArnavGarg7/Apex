// src/utils/replayFiles.js
// Replays from the last deploy ship with the site. Newer ones are added to GitHub
// after each race (see .github/workflows/update-replays.yml) and read from there,
// so new races appear without deploying again.
const LOCAL = '/data/replays/';
const GITHUB = 'https://raw.githubusercontent.com/ArnavGarg7/Apex/main/frontend/public/data/replays/';

const GITHUB_WAIT_MS = 2500; // the shipped races must not wait for a slow GitHub

async function loadJson(url, options) {
  const res = await fetch(url, options);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

/** Add races that only GitHub has, oldest first. */
export function mergeIndexes(local, remote) {
  const known = new Set(local.map((r) => r.file));
  return [...local, ...remote.filter((r) => !known.has(r.file)).map((r) => ({ ...r, remote: true }))]
    .sort((a, b) => a.season - b.season || a.round - b.round);
}

export async function loadReplayIndex() {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), GITHUB_WAIT_MS);
  const [local, remote] = await Promise.all([
    loadJson(`${LOCAL}index.json`),
    loadJson(`${GITHUB}index.json`, { signal: controller.signal }).catch(() => []),
  ]);
  clearTimeout(timer);
  return mergeIndexes(local, remote);
}

export const loadReplay = (race) => loadJson(`${race.remote ? GITHUB : LOCAL}${race.file}`);
