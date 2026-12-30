"""
scripts/export_training_data.py
Read all cached FastF1 race sessions and export a consolidated training CSV.

Usage:
  python scripts/export_training_data.py
  python scripts/export_training_data.py --start-year 2022 --end-year 2026
"""
import os
import sys
import argparse
import logging
import pandas as pd
import fastf1

# Add project root to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from ml.features import RACE_CONTEXT, TYRE_CONTEXT, circuit_key, engineer_features, get_pit_loss, race_context

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger(__name__)

CACHE_DIR = os.getenv('FASTF1_CACHE_DIR', './data/cache')
OUTPUT_DIR = './data/processed'
OUTPUT_FILE = os.path.join(OUTPUT_DIR, 'training_data.csv')

def process_session(session) -> pd.DataFrame:
    laps = session.laps
    if laps is None or laps.empty:
        return pd.DataFrame()

    season, round_num = int(session.event.year), int(session.event['RoundNumber'])
    circuit_id = circuit_key(session.event.get('EventName', 'unknown'), season)
    # Scheduled distance: known before the start, unlike the laps actually run
    total_laps = int(session.total_laps or laps['LapNumber'].max())

    done = laps[laps['Time'].notna()]
    ends = {d: dict(zip(g['LapNumber'].astype(int), g['Time'].dt.total_seconds())) for d, g in done.groupby('Driver')}
    stops = {d: g.loc[g['PitInTime'].notna() & (g['Stint'].shift(-1) > g['Stint']), 'LapNumber'].astype(int).tolist()
             for d, g in laps.groupby('Driver')}

    all_frames = []
    for driver in laps['Driver'].unique():
        driver_laps = laps[laps['Driver'] == driver]
        if len(driver_laps) < 5:
            continue
        try:
            feat_df = engineer_features(driver_laps, circuit_id, total_laps, get_pit_loss(circuit_id))
        except Exception as e:
            logger.warning(f"    Driver {driver} failed: {e}")
            continue
        context = [race_context(ends, stops, driver, lap) for lap in feat_df['lap_number']]
        feat_df[RACE_CONTEXT] = pd.DataFrame(context, index=feat_df.index, columns=RACE_CONTEXT).astype(float)
        feat_df[TYRE_CONTEXT] = float('nan')  # not available from FastF1
        # Identifiers, for splitting by race. ml/train.py never trains on them.
        feat_df.insert(0, 'season', season)
        feat_df.insert(1, 'round', round_num)
        feat_df.insert(2, 'race', f'{season}_{round_num:02d}_{circuit_id}')
        feat_df.insert(3, 'driver', driver)
        all_frames.append(feat_df)

    if all_frames:
        return pd.concat(all_frames, ignore_index=True)
    return pd.DataFrame()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--start-year', type=int, default=2018)
    parser.add_argument('--end-year', type=int, default=2026)
    args = parser.parse_args()

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    fastf1.Cache.enable_cache(CACHE_DIR)

    all_data = []

    for year in range(args.start_year, args.end_year + 1):
        try:
            schedule = fastf1.get_event_schedule(year, include_testing=False)
        except Exception as e:
            logger.warning(f"Could not fetch schedule for {year}: {e}")
            continue

        for _, event in schedule.iterrows():
            round_num = event['RoundNumber']
            marker = os.path.join(CACHE_DIR, f'.done_{year}_{round_num}_R')
            if not os.path.exists(marker):
                logger.info(f"  [{year} R{round_num}] Not cached, skipping — run fetch_history.py first")
                continue

            try:
                logger.info(f"  [{year} R{round_num}] {event.get('EventName', '')} — processing...")
                session = fastf1.get_session(year, round_num, 'R')
                session.load(laps=True, telemetry=False, weather=False, messages=False)
                df = process_session(session)
                if not df.empty:
                    all_data.append(df)
                    logger.info(f"    → {len(df)} rows")
            except Exception as e:
                logger.warning(f"  [{year} R{round_num}] FAILED: {e}")

    if not all_data:
        logger.error("No data collected. Have you run fetch_history.py?")
        return

    final = pd.concat(all_data, ignore_index=True)
    final.to_csv(OUTPUT_FILE, index=False)
    logger.info(f"Exported {len(final)} rows to {OUTPUT_FILE}")


if __name__ == '__main__':
    main()
