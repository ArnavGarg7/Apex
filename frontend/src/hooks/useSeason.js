// src/hooks/useSeason.js
// Which season to show. Nothing should hard-code a year: in the winter break the
// finished season has the results and the next season has the upcoming race.
import { useRaceData } from '@/hooks/useRaceData';

const FIRST_SEASON = 2018;

/** Latest season likely to have results. Seasons start in March. */
export function latestResultsYear(now = new Date()) {
  const seasonStarted = now >= new Date(now.getFullYear(), 2, 15);
  return seasonStarted ? now.getFullYear() : now.getFullYear() - 1;
}

/** Seasons for a dropdown, newest first. */
export function seasonOptions(newest = latestResultsYear(), oldest = FIRST_SEASON) {
  return Array.from({ length: newest - oldest + 1 }, (_, i) => newest - i);
}

/** Backend view of the season: next_race, stats_year, races_completed, ... */
export function useSeason() {
  const { data, loading, error } = useRaceData('/api/calendar/season', { immediate: true });
  return { season: data, loading, error };
}
