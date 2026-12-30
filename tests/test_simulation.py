"""Championship simulator: both titles must come from the same simulated races."""
import random

from backend.services import simulation_service as sim


def standings(points):
    teams = {}
    drivers = []
    for i, p in enumerate(points):
        team = f'Team {i // 2}'
        teams[team] = teams.get(team, 0) + p
        drivers.append({'driver_code': f'D{i}', 'driver_name': f'Driver {i}', 'team_name': team,
                        'points': p, 'wins': 0, 'position': i + 1})
    return {'drivers': drivers, 'constructors': [{'team_name': t, 'points': p} for t, p in teams.items()]}


def run(monkeypatch, points, remaining):
    asked = []
    monkeypatch.setattr(sim, 'get_calendar', lambda year: [{}] * 24)
    monkeypatch.setattr(sim, 'get_standings', lambda year, after=None: asked.append(after) or standings(points))
    random.seed(1)
    return sim.simulate_championship(2026, remaining, 300), asked


def test_starts_before_the_simulated_races(monkeypatch):
    out, asked = run(monkeypatch, [300, 290, 280, 100, 90, 80], 5)
    assert asked == [19]
    for table in ('drivers', 'constructors'):
        chances = [row['probability'] for row in out[table]]
        assert abs(sum(chances) - 100) < 1 and chances == sorted(chances, reverse=True)


def test_a_title_that_is_already_decided(monkeypatch):
    out, _ = run(monkeypatch, [400, 100, 90, 80], 1)
    assert [(d['driver_code'], d['probability']) for d in out['drivers']] == [('D0', 100.0)]


def test_two_cars_can_catch_a_team(monkeypatch):
    # 10 points behind with one race left: only a one-two (43 points to 27) can close that
    out, _ = run(monkeypatch, [60, 0, 25, 25], 1)
    assert {t['team_name'] for t in out['constructors']} == {'Team 0', 'Team 1'}


def test_no_standings(monkeypatch):
    monkeypatch.setattr(sim, 'get_calendar', lambda year: [])
    monkeypatch.setattr(sim, 'get_standings', lambda *a: {})
    assert sim.simulate_championship(2030)['drivers'] == []
