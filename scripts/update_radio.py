"""
scripts/update_radio.py
Team radio for the Race Replay: which clip was sent on which lap, and its mood.

Writes frontend/public/data/radio/{season}-{round}.json. The audio itself stays on F1's
server; we store a link, a mood and a one-line summary in our own words.

Moods come from Gemini and need GEMINI_API_KEY (in .env, or as a GitHub secret).
Without a key the clips are still listed. Progress is saved after every request, so
the script can be stopped and started again.

Usage: python -m scripts.update_radio
"""
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta

import requests

from ml import replay
from ml.features import race_distance

OUT_DIR = './frontend/public/data/radio'
MOODS = ('happy', 'calm', 'tense', 'frustrated', 'angry')
CLIPS_PER_REQUEST = 8
SECONDS_BETWEEN_REQUESTS = 7

PROMPT = f"""These are short Formula 1 team radio clips, in order. They are noisy; both the driver
and the race engineer may speak. For every clip return an object with:
  "clip": its number, starting at 0
  "mood": how the DRIVER sounds, one of {', '.join(MOODS)}. If only the engineer
          speaks, or you cannot tell, use "calm".
  "summary": what is said, in your own words, one plain English sentence of at most
          14 words. No quotes. If you cannot understand the clip, use "".
Never guess names, numbers or events that you do not hear.
Return only a JSON list with one object per clip."""


def spoken_at(url: str, published: str):
    """
    When a clip was recorded. The file name has the track's local time and `published`
    is in UTC, a little later (much later for clips from before the feed started), so
    the time zone is worked out over all clips by the caller.
    """
    stamp = re.search(r'_(\d{8})_(\d{6})\.mp3$', url)
    if not stamp:
        return None, None
    local = datetime.strptime(''.join(stamp.groups()), '%Y%m%d%H%M%S')
    utc = datetime.fromisoformat(published.replace('Z', '+00:00')).replace(tzinfo=None)
    return local, utc


def build_clips(raw: list, laps: list) -> list:
    """
    raw:  [[driver number, published, url]] from OpenF1
    laps: OpenF1 laps of the race
    Returns [{driver, lap, url}] from lights out on, in the order they were spoken.
    """
    starts = {}
    for lap in laps:
        if lap.get('date_start'):
            begin = datetime.fromisoformat(lap['date_start'].replace('Z', '+00:00')).replace(tzinfo=None)
            starts.setdefault(lap['driver_number'], []).append((begin, lap['lap_number']))
    if not raw or not starts:
        return []
    final_lap = race_distance(laps)
    lights_out = min(min(s) for s in starts.values())[0]

    times = [(driver, url, *spoken_at(url, published)) for driver, published, url in raw]
    times = [t for t in times if t[2]]
    # Track time minus UTC, to the nearest quarter of an hour. Late publishing can only
    # make this look smaller, so the largest value is the real one.
    quarters = [round((local - utc).total_seconds() / 900 + 0.02) for _, _, local, utc in times]
    if not quarters:
        return []
    offset = timedelta(minutes=15 * max(quarters))

    clips = []
    for driver, url, local, _ in times:
        said = local - offset
        begun = [lap for begin, lap in starts.get(driver, []) if begin <= said]
        if said >= lights_out and begun:
            clips.append((said, {'driver': driver, 'lap': min(max(begun), final_lap), 'url': url}))
    return [clip for _, clip in sorted(clips, key=lambda c: c[0])]


def read_answer(text: str, count: int) -> dict:
    """{clip number: (mood, summary)}. Anything malformed is left out and asked again."""
    found = re.search(r'\[.*\]', text or '', re.DOTALL)
    try:
        rows = json.loads(found.group(0)) if found else []
    except json.JSONDecodeError:
        return {}
    out = {}
    for row in rows:
        if isinstance(row, dict) and row.get('clip') in range(count) and row.get('mood') in MOODS:
            out[row['clip']] = (row['mood'], ' '.join(str(row.get('summary') or '').split())[:140])
    return out


def ask_gemini(client, model: str, audio: list) -> dict:
    from google.genai import types
    parts = [PROMPT]
    for i, sound in enumerate(audio):
        parts += [f'Clip {i}:', types.Part.from_bytes(data=sound, mime_type='audio/mp3')]
    answer = client.models.generate_content(
        model=model, contents=parts,
        config=types.GenerateContentConfig(response_mime_type='application/json', temperature=0))
    return read_answer(answer.text, len(audio))


def add_moods(clips: list, ask, save, fetch=None, wait=time.sleep) -> bool:
    """Fill in mood and summary. Returns False if it had to stop early."""
    fetch = fetch or (lambda url: requests.get(url, timeout=30))
    todo = [c for c in clips if 'mood' not in c]
    for i in range(0, len(todo), CLIPS_PER_REQUEST):
        batch, audio = [], []
        for clip in todo[i:i + CLIPS_PER_REQUEST]:
            sound = fetch(clip['url'])
            if sound.status_code == 200:
                batch.append(clip)
                audio.append(sound.content)
            else:
                print(f"  F1 did not send {clip['url'].rsplit('/', 1)[-1]} (error {sound.status_code})")
        if not batch:
            continue
        for attempt in range(4):
            try:
                answers = ask(audio)
                break
            except Exception as e:
                text = re.sub(r'AIza[\w-]+|AQ\.[\w-]+', '<key>', str(e))[:200]
                print(f'  Gemini: {text}')
                if attempt == 3 or 'API key' in text or 'PERMISSION' in text:
                    return False
                wait(30 * (attempt + 1))
        for n, (mood, summary) in answers.items():
            batch[n].update(mood=mood, summary=summary)
        save()
        wait(SECONDS_BETWEEN_REQUESTS)
    return True


def gemini():
    """A function that asks Gemini, or None without a key."""
    from backend.config import get_settings
    settings = get_settings()
    if not settings.GEMINI_API_KEY:
        return None
    from google import genai
    client = genai.Client(api_key=settings.GEMINI_API_KEY)
    return lambda audio: ask_gemini(client, settings.GEMINI_MODEL, audio)


def main():
    from scripts.export_openf1 import RAW_DIR, finished_races, get, load_race
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(RAW_DIR, exist_ok=True)
    paths = {(r['season'], r['round']): os.path.join(OUT_DIR, r['file']) for r in replay.read_index()}

    new = {key for key, path in paths.items() if not os.path.exists(path)}
    for year in sorted({season for season, _ in new}):
        for race in finished_races(year):
            if (year, race['round']) in new:
                raw = [[c['driver_number'], c['date'], c['recording_url']]
                       for c in get('team_radio', session_key=race['session_key'])]
                clips = build_clips(raw, load_race(race['session_key'], race['weekend'])['laps']) if raw else []
                write(paths[year, race['round']], clips)
                print(f"{race['name']} {year}: {len(clips)} clips")

    ask = gemini()
    if not ask:
        print('GEMINI_API_KEY is not set: clips are listed without moods')
        return
    for path in paths.values():
        with open(path, encoding='utf-8') as f:
            clips = json.load(f)['clips']
        left = sum('mood' not in c for c in clips)
        if left:
            print(f'{os.path.basename(path)}: listening to {left} clips')
            if not add_moods(clips, ask, lambda: write(path, clips)):
                sys.exit('Stopped. What is done is saved: run the script again later to continue.')
    print('Done')


def write(path: str, clips: list):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'clips': clips}, f, indent=1, ensure_ascii=False)


if __name__ == '__main__':
    main()
