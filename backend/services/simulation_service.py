"""
backend/services/simulation_service.py
Monte Carlo simulation for the F1 Drivers' and Constructors' Championships.
"""
import random
from collections import Counter
from backend.services.fastf1_service import get_standings
from backend.services.season_service import get_calendar

POINTS = (25, 18, 15, 12, 10, 8, 6, 4, 2, 1)


def simulate_championship(year: int, remaining_races: int = 5, iterations: int = 1000) -> dict:
    """
    Simulates the remainder of the F1 season using Monte Carlo.
    Returns the percentage probability of each driver and constructor winning the championship.
    """
    # Start from the standings as they were with `remaining_races` to go. Using the
    # latest standings would replay races that a finished season already scored.
    after_round = len(get_calendar(year)) - remaining_races
    standings = get_standings(year, after_round) if after_round > 0 else {}
    if not standings.get('drivers'):  # that round has not been run yet
        standings = get_standings(year)
    drivers = standings.get('drivers', [])
    constructors = standings.get('constructors', [])

    if not drivers:
        return {"drivers": [], "constructors": []}

    # Everyone starts at 1000; points, wins and position add a small advantage. The
    # random +-20% per race is larger than most gaps, so surprises stay possible.
    pace = {}
    for d in drivers:
        position = d.get('position') or len(drivers)
        pace[d['driver_code']] = (1000 + float(d.get('points') or 0) * 0.5
                                  + (d.get('wins') or 0) * 10 + (25 - position) * 2)
    team_of = {d['driver_code']: d.get('team_name') for d in drivers}
    driver_start = {d['driver_code']: float(d.get('points') or 0) for d in drivers}
    team_start = {c['team_name']: float(c.get('points') or 0) for c in constructors}
    driver_titles, team_titles = Counter(), Counter()

    for _ in range(iterations):
        driver_points, team_points = dict(driver_start), dict(team_start)
        for _ in range(remaining_races):
            result = sorted(pace, key=lambda code: pace[code] * random.uniform(0.8, 1.2), reverse=True)
            for code, points in zip(result, POINTS):
                driver_points[code] += points
                if team_of[code] in team_points:  # a team scores with both of its cars
                    team_points[team_of[code]] += points
        driver_titles[max(driver_points, key=driver_points.get)] += 1
        if team_points:
            team_titles[max(team_points, key=team_points.get)] += 1

    def chances(items, titles, id_key, name_key):
        return [{
            id_key: item[id_key],
            'name': item.get(name_key) or item[id_key],
            'current_points': item.get('points', 0),
            'probability': round(100 * titles[item[id_key]] / iterations, 1),
            'color_ref': item.get('team_name', ''),
        } for item in sorted(items, key=lambda item: -titles[item[id_key]]) if titles[item[id_key]]]

    return {
        'drivers': chances(drivers, driver_titles, 'driver_code', 'driver_name'),
        'constructors': chances(constructors, team_titles, 'team_name', 'team_name'),
        'iterations': iterations,
        'remaining_races_assumed': remaining_races,
    }
