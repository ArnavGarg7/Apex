"""The OpenF1 exporter must produce the same rows the FastF1 exporter did."""
import pytest

from ml.features import safety_car_laps
from scripts.export_openf1 import build_race, driver_laps

# Real OpenF1 data: Verstappen, Bahrain 2024 (laps 1-20 and 36-40)
TIMES = {1: 97.759, 2: 96.296, 3: 96.753, 4: 96.647, 5: 97.173, 6: 97.092, 7: 97.038, 8: 97.024, 9: 97.229,
         10: 96.96, 11: 97.085, 12: 97.045, 13: 97.03, 14: 97.028, 15: 97.011, 16: 97.168, 17: 99.896,
         18: 117.854, 19: 95.283, 20: 95.16, 36: 96.205, 37: 99.234, 38: 116.445, 39: 92.608, 40: 96.589}
LAPS = [{'driver_number': 1, 'lap_number': n, 'lap_duration': t} for n, t in TIMES.items()]
STINTS = [
    {'driver_number': 1, 'stint_number': 1, 'lap_start': 1, 'lap_end': 17, 'compound': 'SOFT', 'tyre_age_at_start': 3},
    {'driver_number': 1, 'stint_number': 2, 'lap_start': 18, 'lap_end': 37, 'compound': 'HARD', 'tyre_age_at_start': 0},
    {'driver_number': 1, 'stint_number': 3, 'lap_start': 38, 'lap_end': 57, 'compound': 'SOFT', 'tyre_age_at_start': 0},
]
RAW = {'laps': LAPS, 'stints': STINTS, 'drivers': [{'driver_number': 1, 'name_acronym': 'VER'}],
       'race_control': [{'category': 'SafetyCar', 'message': 'VSC DEPLOYED', 'lap_number': 5, 'date': '1'},
                        {'category': 'SafetyCar', 'message': 'VSC ENDING', 'lap_number': 6, 'date': '2'}]}


def test_matches_the_real_race():
    rows = build_race(RAW, 2024, 1, 'Bahrain Grand Prix').set_index('lap_number')
    assert set(rows['race']) == {'2024_01_bahrain'} and set(rows['driver']) == {'VER'}
    assert 17 not in rows.index and 37 not in rows.index  # in-laps
    assert rows.loc[16, 'tyre_age'] == 19 and rows.loc[18, 'tyre_age'] == 1  # started on 3-lap-old softs
    assert rows.loc[13, 'laps_to_stop'] == 4 and rows.loc[13, 'next_compound_enc'] == 2
    assert rows.loc[14, 'lap_time_delta'] == pytest.approx(97.028 - 96.296)
    assert list(rows.index[rows['pitted_next_lap'] == 1]) == [16, 36]
    assert list(rows.index[rows['sc_lap'] == 1]) == [5, 6]
    assert rows.loc[38:, 'laps_to_stop'].isna().all()


def test_red_flag_ends_the_safety_car():
    """São Paulo 2023: this used to mark all 71 laps as safety car laps."""
    def message(lap, text, category='Other', flag=None):
        return {'lap_number': lap, 'message': text, 'category': category, 'flag': flag, 'date': f'{lap:03d}'}
    deployed = message(1, 'SAFETY CAR DEPLOYED', 'SafetyCar')
    assert safety_car_laps([deployed, message(2, 'RED FLAG', 'Flag', 'RED')], 71) == {1, 2}
    assert safety_car_laps([deployed, message(4, 'RACE WILL RESUME AT 15:39')], 71) == {1, 2, 3, 4}


def test_laps_without_tyre_data_are_left_out():
    laps = driver_laps(LAPS, [s for s in STINTS if s['stint_number'] != 2], set())
    assert laps['LapNumber'].between(18, 37).sum() == 0
