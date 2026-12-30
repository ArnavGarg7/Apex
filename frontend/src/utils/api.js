// src/utils/api.js
// The backend sleeps when nobody uses it and needs up to 30 s to start. Requests
// wait and try again meanwhile, instead of failing on the first visitor.
const SLOW_AFTER_MS = 4000;
const RETRY_DELAYS_MS = [2000, 5000, 10000];

/** The message is written for visitors. `serverDown` means the backend never answered. */
export class ApiError extends Error {
  constructor(message, { status = 0, serverDown = false } = {}) {
    super(message);
    this.status = status;
    this.serverDown = serverDown;
  }
}

async function readError(res) {
  const body = await res.json().catch(() => null);
  return typeof body?.detail === 'string' ? body.detail : null;
}

/**
 * GET JSON with retries. onStatus receives 'waking', 'down' or 'ok'.
 * fetchFn, wait and slowAfter exist for the tests.
 */
export async function getJson(url, headers = {}, {
  onStatus = () => {}, fetchFn = fetch, wait = (ms) => new Promise((r) => { setTimeout(r, ms); }), slowAfter = SLOW_AFTER_MS,
} = {}) {
  const slow = setTimeout(() => onStatus('waking'), slowAfter);
  try {
    for (let attempt = 0; ; attempt += 1) {
      let res = null;
      try {
        res = await fetchFn(url, { headers });
      } catch { /* no answer at all: asleep, or the visitor is offline */ }

      if (res?.ok) {
        const data = await res.json();
        onStatus('ok');
        return data;
      }
      const detail = res && await readError(res);
      // Our own API explains its errors in `detail`; without one it is the platform talking
      if (res && (detail || res.status < 500)) {
        onStatus('ok');
        if (res.status === 401) throw new ApiError('Your sign-in has expired. Please sign in again.', { status: 401 });
        throw new ApiError(detail || `Something went wrong (error ${res.status}).`, { status: res.status });
      }
      if (attempt >= RETRY_DELAYS_MS.length) {
        onStatus('down');
        throw new ApiError('The server is not answering. Please try again in a minute.', { serverDown: true });
      }
      onStatus('waking');
      await wait(RETRY_DELAYS_MS[attempt]);
    }
  } finally {
    clearTimeout(slow);
  }
}
