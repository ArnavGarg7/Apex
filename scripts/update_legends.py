"""
scripts/update_legends.py
Build frontend/public/data/legends.json: every driver who ever started a Grand Prix.

Source: F1DB (https://github.com/f1db/f1db), licensed CC BY 4.0. The site credits it.
Run by .github/workflows/update-replays.yml after each race weekend.

Usage: python -m scripts.update_legends [path to an F1DB checkout]
"""
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import yaml

REPO = 'https://github.com/f1db/f1db'
OUT = './frontend/public/data/legends.json'
NOT_STARTED = {'DNS', 'DNQ', 'DNPQ', 'DNP', 'EX'}
Loader = getattr(yaml, 'CSafeLoader', yaml.SafeLoader)


def load(path: Path):
    if not path.exists():
        return []
    with open(path, encoding='utf-8') as f:
        return yaml.load(f, Loader=Loader) or []


def first(rows: list) -> set:
    """Drivers on position 1. Usually one, but fastest laps can be shared."""
    return {r['driverId'] for r in rows if r.get('position') == 1}


def build(data: Path) -> dict:
    """
    {"races": [year of every race],
     "teams": [names],
     "drivers": [{id, name, last, code, country, born, titles, standings, results, unused_poles?}]}

    results is one flat list, 5 numbers per start:
      race index, finishing position (0 = not classified), grid (0 = pit lane or
      unknown), team index, honours (1 = pole, 2 = fastest lap, 3 = both)
    """
    countries = {p.stem: load(p)['name'] for p in (data / 'countries').glob('*.yml')}
    teams, team_index = [], {}
    races, results, standings = [], defaultdict(dict), defaultdict(dict)
    unused_poles = Counter()

    for season in sorted((data / 'seasons').iterdir()):
        year, run = int(season.name), 0
        for race in sorted((season / 'races').iterdir()):
            rows = load(race / 'race-results.yml')
            if not rows:
                continue  # still to be run
            run += 1
            index = len(races)
            races.append(year)
            # In 2022 the fastest qualifier kept the pole on sprint weekends. In every
            # other season it belongs to whoever starts the Grand Prix from first.
            sprint_grid = load(race / 'sprint-starting-grid-positions.yml') if year == 2022 else []
            pole = first(sprint_grid or load(race / 'starting-grid-positions.yml'))
            fastest = first(load(race / 'fastest-laps.yml'))
            for row in rows:
                if str(row['position']) in NOT_STARTED:
                    # e.g. Schumacher, France 1996: pole, then stopped on the formation lap
                    unused_poles[row['driverId']] += row['driverId'] in pole
                    continue
                team = row['constructorId']
                if team not in team_index:
                    team_index[team] = len(teams)
                    teams.append(load(data / 'constructors' / f'{team}.yml')['name'])
                driver = row['driverId']
                place = row['position'] if isinstance(row['position'], int) else 0
                before = results[driver].get(index)
                # In the 1950s one driver could share two cars: the better result counts
                if before and before[0] and (not place or before[0] <= place):
                    continue
                grid = row.get('gridPosition')
                results[driver][index] = [place, grid if isinstance(grid, int) else 0, team_index[team],
                                          (driver in pole) + 2 * (driver in fastest)]
        planned = sum(1 for _ in (season / 'races').iterdir())
        for row in load(season / 'driver-standings.yml') if run else []:
            if isinstance(row['position'], int):
                standings[row['driverId']][year] = row['position']
        if run and run < planned:  # a title is only won once the season is over
            for table in standings.values():
                if table.get(year) == 1:
                    table[year] = -1  # leading, not champion

    drivers = []
    for driver, starts in results.items():
        info = load(data / 'drivers' / f'{driver}.yml')
        table = standings[driver]
        drivers.append({
            'id': driver, 'name': info['name'], 'last': info.get('lastName') or info['name'], 'code': info.get('abbreviation'),
            'country': countries[info['nationalityCountryId']], 'born': str(info['dateOfBirth'])[:4],
            'titles': [y for y, place in table.items() if place == 1],
            'standings': {str(y): abs(place) for y, place in table.items()},
            'results': [n for race, r in starts.items() for n in (race, *r)],
            **({'unused_poles': unused_poles[driver]} if unused_poles[driver] else {}),
        })
    drivers.sort(key=lambda d: (-len(d['results']), d['name']))
    return {'races': races, 'teams': teams, 'drivers': drivers}


def main():
    with tempfile.TemporaryDirectory() as tmp:
        checkout = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tmp) / 'f1db'
        if len(sys.argv) < 2:
            subprocess.run(['git', 'clone', '--quiet', '--depth', '1', REPO, str(checkout)], check=True)
        out = build(checkout / 'src' / 'data')
    if len(out['races']) < 1172 or len(out['drivers']) < 770:
        raise SystemExit('F1DB looks incomplete, so legends.json was left as it is.')
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    print(f"{len(out['drivers'])} drivers and {len(out['races'])} races saved")


if __name__ == '__main__':
    main()
