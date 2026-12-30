// src/hooks/useRaceData.js
import { useState, useCallback, useEffect, useRef } from 'react';
import { useServerStore } from '@/store/serverStore';
import { useUserStore } from '@/store/userStore';
import { getJson } from '@/utils/api';

const API_BASE = 'https://apex-backend-uqtw7bvyla-uc.a.run.app';

/**
 * Generic fetch hook for authenticated API calls.
 * Returns { data, loading, error, refetch }
 *
 * Options:
 *   immediate: boolean  — fetch on mount, when idToken arrives and when the endpoint
 *                         changes. Without it nothing loads until refetch() is called.
 *   cacheKey, cacheTTL  — keep the answer in localStorage
 *   shouldCache: fn     — return false for a response that must not be cached
 *   deps: any[]         — extra dependencies that trigger a re-fetch when changed
 */
export function useRaceData(endpoint, { immediate = false, deps = [], cacheKey = null, cacheTTL = 86400000, shouldCache = () => true } = {}) {
  const idToken = useUserStore((s) => s.idToken);
  const retryAttempt = useServerStore((s) => s.attempt);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [currentUrl, setCurrentUrl] = useState(endpoint);
  const latest = useRef(endpoint);
  const failed = useRef(false);
  latest.current = endpoint;

  // The old answer does not belong to the new endpoint. Only show "loading" if a
  // request really follows, or the page would wait for one that never comes.
  if (endpoint !== currentUrl) {
    setCurrentUrl(endpoint);
    setData(null);
    setError(null);
    setLoading(immediate);
  }

  const fetch_ = useCallback(async (forceRefresh = false) => {
    if (!idToken || !endpoint) return null;

    if (cacheKey && !forceRefresh) {
      try {
        const cached = JSON.parse(localStorage.getItem(cacheKey));
        if (cached && Date.now() - cached.timestamp < cacheTTL) {
          setData(cached.data);
          setLoading(false);
          return cached.data;
        }
      } catch (e) {
        console.warn('Cache error', e);
      }
    }

    setLoading(true);
    setError(null);
    failed.current = false;
    try {
      const json = await getJson(`${API_BASE}${endpoint}`, { Authorization: `Bearer ${idToken}`, Accept: 'application/json' }, {
        onStatus: useServerStore.getState().setStatus,
      });
      if (cacheKey && shouldCache(json)) {
        try { localStorage.setItem(cacheKey, JSON.stringify({ timestamp: Date.now(), data: json })); } catch { /* storage full or blocked */ }
      }
      if (latest.current === endpoint) setData(json); // ignore answers to an older question
      return json;
    } catch (err) {
      if (latest.current === endpoint) {
        failed.current = true;
        setError(err.message);
      }
      return null;
    } finally {
      if (latest.current === endpoint) setLoading(false);
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [endpoint, idToken, cacheKey, cacheTTL]);

  useEffect(() => {
    if (immediate && idToken) fetch_();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [immediate, idToken, endpoint, ...deps]);

  // The visitor pressed Retry: repeat only what failed
  useEffect(() => {
    if (retryAttempt > 0 && failed.current) fetch_(true);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [retryAttempt]);

  return { data, loading, error, refetch: fetch_ };
}
