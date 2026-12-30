// src/utils/replayFiles.js
// Replays from the last deploy ship with the site. Newer ones are added to GitHub
// after each race (see .github/workflows/update-replays.yml) and read from there,
// so new races appear without deploying again.
const LOCAL = '/data/';
const GITHUB = 'https://raw.githubusercontent.com/ArnavGarg7/Apex/main/frontend/public/data/';

const GITHUB_WAIT_MS = 2500; // the shipped races must not wait for a slow GitHub

export async function loadJson(url, options) {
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

/** A data file from GitHub, or null when GitHub is slow, down or does not have it. */
async function fromGitHub(path, wait = GITHUB_WAIT_MS) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), wait);
  try {
    return await loadJson(`${GITHUB}${path}`, { signal: controller.signal });
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

export async function loadReplayIndex() {
  const [local, remote] = await Promise.all([loadJson(`${LOCAL}replays/index.json`), fromGitHub('replays/index.json')]);
  return mergeIndexes(local, remote || []);
}

/** The newest version of a file that the GitHub job keeps up to date. */
export const loadNewest = async (path) => (await fromGitHub(path, 4000)) || loadJson(`${LOCAL}${path}`);

export const loadReplay = (race) => loadJson(`${race.remote ? GITHUB : LOCAL}replays/${race.file}`);
