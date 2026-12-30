"""The scripts that build radio, laps and driver history. No network, no Gemini."""
import json
from types import SimpleNamespace

import numpy as np

from scripts import update_laps, update_legends, update_radio

URL = 'https://livetiming.formula1.com/static/x/HAM_44_20261206_{}.mp3'


def laps():
    return [{'driver_number': 44, 'lap_number': n, 'lap_duration': 60.0, 'date_start': f'2026-12-06T13:{n:02d}:00+00:00'} for n in range(1, 30)]


def test_clips_get_the_lap_they_were_spoken_on():
    raw = [[44, '2026-12-06T12:55:14+00:00', URL.format('162343')],  # hours old, sent when the feed started
           [44, '2026-12-06T13:10:58+00:00', URL.format('171035')],  # 13:10:35 UTC
           [44, '2026-12-06T13:20:20.500000+00:00', URL.format('172005')]]
    clips = update_radio.build_clips(raw, laps())
    assert [(c['driver'], c['lap']) for c in clips] == [(44, 10), (44, 20)]
    assert update_radio.build_clips([], laps()) == []


def test_only_sensible_answers_are_used():
    text = '```json\n[{"clip":0,"mood":"calm","summary":"Asks  about tyres."},{"clip":1,"mood":"bored"},{"clip":9,"mood":"calm"}]```'
    assert update_radio.read_answer(text, 2) == {0: ('calm', 'Asks about tyres.')}
    assert update_radio.read_answer('sorry', 2) == {} == update_radio.read_answer('[{]', 2)


def test_moods_are_saved_as_it_goes_and_can_continue():
    clips = [{'driver': 44, 'lap': n, 'url': str(n)} for n in range(12)]
    saved, calls = [], []

    def ask(audio):
        calls.append(len(audio))
        if len(calls) == 2:
            raise RuntimeError('API key not valid AIzaSECRET')
        return {i: ('tense', 'x') for i in range(len(audio))}

    def fetch(url):
        return SimpleNamespace(status_code=404 if url == '0' else 200, content=b'mp3')
    run = lambda: update_radio.add_moods(clips, ask, lambda: saved.append(1), fetch, wait=lambda s: None)  # noqa: E731
    assert run() is False and len(saved) == 1
    assert run() is True
    assert [c['lap'] for c in clips if 'mood' not in c] == [0]  # F1 removed that clip


def test_a_lap_from_jittery_positions():
    """A 1000 m circle at 180 km/h, with a clock that is up to 0.12 s off."""
    rng, radius, speed = np.random.default_rng(1), 1000 / (2 * np.pi), 50.0
    position = []
    for t in np.arange(-1, 21.2, 0.26):
        angle = speed * t / radius
        position.append([int(1000 * (t + rng.uniform(-0.12, 0.12))), 10 * radius * np.cos(angle), 10 * radius * np.sin(angle), 50 + 20 * np.sin(angle)])
    car = [[int(1000 * t), 180, 100, 0, 6] for t in np.arange(-1, 21.2, 0.27)]
    points = update_laps.build_lap(position, car, 20.0)
    assert len(points) == 100
    assert update_laps.mismatch(points) < update_laps.MAX_MISMATCH
    p = np.array(points)
    assert np.allclose(np.hypot(p[:, 0], p[:, 1]) / 10, radius, atol=6)
    assert p[:, 2].min() == 0 and 30 <= p[:, 2].max() <= 45


def test_driver_history(tmp_path):
    def put(path, rows):
        path = tmp_path / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rows))  # JSON is valid YAML
    put('countries/brazil.yml', {'name': 'Brazil'})
    put('constructors/lotus.yml', {'name': 'Lotus'})
    for d in ('a', 'b'):
        put(f'drivers/{d}.yml', {'name': d.upper(), 'abbreviation': d, 'nationalityCountryId': 'brazil', 'dateOfBirth': '1960-01-01'})
    row = lambda pos, d, grid: {'position': pos, 'driverId': d, 'constructorId': 'lotus', 'gridPosition': grid}  # noqa: E731
    put('seasons/1990/races/01-x/race-results.yml', [row(1, 'a', 2), row('DNF', 'b', 1)])
    put('seasons/1990/races/01-x/starting-grid-positions.yml', [row(1, 'b', 1)])
    put('seasons/1990/races/02-y/race-results.yml', [row(1, 'a', 2), row('DNS', 'b', 1)])
    put('seasons/1990/races/02-y/starting-grid-positions.yml', [row(1, 'b', 1)])
    put('seasons/1990/driver-standings.yml', [row(1, 'a', 0)])
    put('seasons/1991/races/01-x/race-results.yml', [row(1, 'b', 1)])
    put('seasons/1991/races/02-y/race.yml', {})  # not run yet
    put('seasons/1991/driver-standings.yml', [row(1, 'b', 0)])
    out = update_legends.build(tmp_path)
    a, b = (next(d for d in out['drivers'] if d['id'] == i) for i in 'ab')
    assert out['races'] == [1990, 1990, 1991]
    assert a['titles'] == [1990] and a['results'] == [0, 1, 2, 0, 0, 1, 1, 2, 0, 0]
    assert b['titles'] == [] and b['standings'] == {'1991': 1}  # leading is not champion
    assert b['results'][:5] == [0, 0, 1, 0, 1] and b['unused_poles'] == 1
