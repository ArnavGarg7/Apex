"""
ml/split.py
Split the data by RACE, so laps from one race can never sit on both sides.
"""
import numpy as np
import pandas as pd

MIN_TEST_RACES = 5
VAL_FRACTION = 0.2
SEED = 42


def split_by_race(df: pd.DataFrame) -> dict:
    """
    Returns {'train': df, 'val': df, 'test': df}.

    test - the latest season. With a single season (or a latest season with too
           few races) it is the last 20% of races in date order instead.
    val  - a random 20% of the remaining races, used for early stopping and for
           choosing the pit threshold.
    """
    races = (df[['season', 'round', 'race']].drop_duplicates()
             .sort_values(['season', 'round']).reset_index(drop=True))
    if len(races) < 5:
        raise ValueError(f'Need at least 5 races to split, got {len(races)}')

    latest = races[races['season'] == races['season'].max()]
    if races['season'].nunique() > 1 and len(latest) >= MIN_TEST_RACES:
        test = latest['race']
    else:
        test = races['race'].tail(max(1, round(len(races) * 0.2)))

    rest = races.loc[~races['race'].isin(test), 'race'].to_numpy()
    n_val = max(1, round(len(rest) * VAL_FRACTION))
    val = np.random.default_rng(SEED).choice(rest, size=n_val, replace=False)
    train = [r for r in rest if r not in set(val)]

    return {name: df[df['race'].isin(ids)].copy()
            for name, ids in (('train', train), ('val', val), ('test', test))}
