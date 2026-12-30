// src/pages/BeatTheModel.jsx: guess real pit stops against the AI. Public, like Race Replay.
import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import PageTransition from '@/components/animations/PageTransition';
import CompoundBadge from '@/components/shared/CompoundBadge';
import ShareButton from '@/components/shared/ShareButton';
import { WINDOW_LAPS, pickQuestions, score, situation } from '@/utils/game';
import { formatGap } from '@/utils/formatLap';
import { loadReplay, loadReplayIndex } from '@/utils/replayFiles';
import { replayLink } from '@/utils/replayLink';

const TYRES = ['SOFT', 'MEDIUM', 'HARD', 'INTERMEDIATE', 'WET'];
const TEXT = { fontFamily: 'Titillium Web, sans-serif', fontSize: '0.95rem', color: '#ccc', lineHeight: 1.5 };
const NUMBER = { fontFamily: 'Orbitron, monospace', fontWeight: 800, color: '#fff' };
const name = (tyre) => tyre.toLowerCase();
const newSeed = () => 1 + Math.floor(Math.random() * 9999);
const pickRace = (races) => races[Math.floor(Math.random() * races.length)];

function Fact({ label, children }) {
  return (
    <div>
      <div style={{ fontFamily: 'Orbitron, monospace', fontSize: '0.55rem', color: '#888', letterSpacing: '0.1em', marginBottom: 4 }}>{label}</div>
      <div style={{ ...TEXT, color: '#fff' }}>{children}</div>
    </div>
  );
}

function Situation({ replay, question }) {
  const { row, ahead, behind, stints, fitted } = situation(replay, question);
  const tyre = stints[stints.length - 1];
  const others = Object.entries(fitted).sort((a, b) => b[1] - a[1]);
  const gap = (from, to) => (typeof from?.gap_to_leader === 'number' && typeof to?.gap_to_leader === 'number'
    ? `${formatGap(Math.abs(from.gap_to_leader - to.gap_to_leader))}s` : 'lapped');
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 18 }}>
      <Fact label="LAP">{question.asked} of {replay.total_laps}</Fact>
      <Fact label="POSITION">P{row.position}</Fact>
      <Fact label="TYRES"><CompoundBadge compound={tyre.compound} /> {tyre.age + question.asked - tyre.start + 1} laps old</Fact>
      <Fact label="STOPS SO FAR">{stints.length - 1}</Fact>
      <Fact label="CAR AHEAD">{ahead ? `${ahead.driver_code} ${gap(ahead, row)}` : 'none, leading'}</Fact>
      <Fact label="CAR BEHIND">{behind && !behind.out ? `${behind.driver_code} ${gap(row, behind)}` : 'none'}</Fact>
      <Fact label="TYRES OTHERS HAVE FITTED">{others.length ? others.map(([t, n]) => `${n} ${name(t)}`).join(', ') : 'nobody has stopped'}</Fact>
    </div>
  );
}

function Answer({ who, guess, points, winner }) {
  return (
    <div className="panel" style={{ padding: '16px 18px', borderTop: `2px solid ${winner ? '#39B54A' : '#333'}` }}>
      <div className="panel-header" style={{ marginBottom: 8 }}>{who}</div>
      <div style={{ ...TEXT, display: 'flex', alignItems: 'center', gap: 8 }}>Lap {guess.lap} <CompoundBadge compound={guess.tyre} /></div>
      {points && <div style={{ ...NUMBER, fontSize: '1.2rem', marginTop: 8 }}>+{points.total}</div>}
    </div>
  );
}

function Game({ race, replay, seed, onNewGame }) {
  const questions = useMemo(() => pickQuestions(replay, seed), [replay, seed]);
  const [round, setRound] = useState(0);
  const [lap, setLap] = useState(null);
  const [tyre, setTyre] = useState(null);
  const [answers, setAnswers] = useState([]);

  if (questions.length < 3) {
    return (
      <div className="panel" style={TEXT}>
        This race has too few normal pit stops for a game.{' '}
        <button className="btn btn-primary" onClick={onNewGame}>Try another race</button>
      </div>
    );
  }

  const total = (who) => answers.reduce((sum, a) => sum + a[who].total, 0);
  const question = questions[round];

  if (!question) {
    const you = total('you');
    const model = total('model');
    const verdict = you > model ? 'You beat the model!' : you === model ? 'A draw with the model.' : 'The model wins this time.';
    const link = `${window.location.origin}/beat-the-model?race=${race.file.replace('.json', '')}&game=${seed}`;
    return (
      <div className="panel" id="game-result" style={{ textAlign: 'center', padding: '40px 24px' }}>
        <div style={{ ...NUMBER, fontSize: '1.3rem', marginBottom: 18 }}>{verdict}</div>
        <div style={{ display: 'flex', justifyContent: 'center', gap: 48, marginBottom: 20 }}>
          <div><div style={{ ...NUMBER, fontSize: '2.4rem', color: '#39B54A' }}>{you}</div><div style={TEXT}>You</div></div>
          <div><div style={{ ...NUMBER, fontSize: '2.4rem', color: '#E10600' }}>{model}</div><div style={TEXT}>Model</div></div>
        </div>
        <p style={{ ...TEXT, marginBottom: 20 }}>Out of {questions.length * 8} points. The model never saw this race in training.</p>
        <div style={{ display: 'flex', justifyContent: 'center', gap: 12, flexWrap: 'wrap' }}>
          <button id="game-again" className="btn btn-primary" onClick={onNewGame}>Play again</button>
          <ShareButton id="game-share" label="Challenge a friend" url={link} text={`I scored ${you} against the AI's ${model} calling pit stops in the ${race.season} ${race.name}. Same questions for you:`} />
        </div>
      </div>
    );
  }

  const driver = replay.drivers[question.driver];
  const done = answers[round];
  const last = Math.min(question.asked + WINDOW_LAPS, replay.total_laps - 1);
  const guessLap = lap ?? Math.min(question.asked + 8, last);

  const submit = () => {
    const guess = { lap: guessLap, tyre };
    setAnswers([...answers, { guess, you: score(question, guess), model: score(question, question.model) }]);
  };
  const next = () => { setRound(round + 1); setLap(null); setTyre(null); };

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10, ...TEXT }}>
        <span>Question {round + 1} of {questions.length}</span>
        <span>You <strong style={{ color: '#39B54A' }}>{total('you')}</strong> · Model <strong style={{ color: '#E10600' }}>{total('model')}</strong></span>
      </div>

      <div className="panel" style={{ borderTop: '2px solid #E10600' }}>
        <div style={{ ...NUMBER, fontSize: '1.05rem', marginBottom: 4 }}>{driver.code}: when is the next stop, and for which tyre?</div>
        <div style={{ ...TEXT, color: '#999', marginBottom: 18 }}>{driver.team}, {race.season} {race.name}</div>
        <Situation replay={replay} question={question} />
      </div>

      {!done ? (
        <div className="panel">
          <label htmlFor="game-lap" style={TEXT}>Stops at the end of lap <strong style={NUMBER}>{guessLap}</strong></label>
          <input id="game-lap" type="range" min={question.asked + 1} max={last} value={guessLap} onChange={(e) => setLap(Number(e.target.value))} style={{ width: '100%', accentColor: '#E10600', margin: '12px 0 18px' }} />
          <div role="group" aria-label="Next tyre" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 18 }}>
            {TYRES.map((t) => (
              <button key={t} type="button" aria-pressed={tyre === t} aria-label={name(t)} onClick={() => setTyre(t)} style={{ background: tyre === t ? 'rgba(225,6,0,0.15)' : 'transparent', border: `1px solid ${tyre === t ? '#E10600' : '#333'}`, borderRadius: 6, padding: '10px 14px', cursor: 'pointer' }}>
                <CompoundBadge compound={t} size="lg" showName />
              </button>
            ))}
          </div>
          <button id="game-submit" className="btn btn-primary" onClick={submit} disabled={!tyre}>{tyre ? 'Lock it in' : 'Pick a tyre'}</button>
        </div>
      ) : (
        <>
          <div id="game-reveal" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 14 }}>
            <Answer who="The team did" guess={question} />
            <Answer who="You said" guess={done.guess} points={done.you} winner={done.you.total > done.model.total} />
            <Answer who="Model said" guess={question.model} points={done.model} winner={done.model.total > done.you.total} />
          </div>
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
            <button id="game-next" className="btn btn-primary" onClick={next}>{round + 1 < questions.length ? 'Next question' : 'See the result'}</button>
            <Link to={replayLink({ file: race.file, lap: question.asked, driver: driver.code, tab: 'strategy' })} target="_blank" style={{ ...TEXT, color: '#ccc' }}>See this moment in the replay</Link>
          </div>
        </>
      )}
    </div>
  );
}

export default function BeatTheModel() {
  const [params, setParams] = useSearchParams();
  const [races, setRaces] = useState(null);
  const [replay, setReplay] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => { loadReplayIndex().then(setRaces).catch(() => setError('The races could not be loaded. Please refresh the page.')); }, []);

  const race = races?.find((r) => r.file === `${params.get('race')}.json`);
  const seed = Math.trunc(Number(params.get('game'))) || 0;
  const start = (to) => setParams({ race: to.file.replace('.json', ''), game: newSeed() }, { replace: true });

  // A plain visit gets a random race; a shared link already names one
  useEffect(() => { if (races && (!race || seed < 1)) start(race || pickRace(races)); }, [races, race, seed]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!race) return undefined;
    let current = true;
    setReplay(null); setError(null);
    loadReplay(race).then((data) => { if (current) setReplay(data); }).catch(() => { if (current) setError('This race could not be loaded. Please pick another one.'); });
    return () => { current = false; };
  }, [race?.file]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <PageTransition>
      <title>APEX | Beat the Model</title>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 12, flexWrap: 'wrap', marginBottom: 20 }}>
        <div>
          <h1 style={{ fontSize: '1.2rem', marginBottom: 4 }}>Beat the Model</h1>
          <p style={{ color: '#999', fontSize: '0.9rem' }}>Call real pit stops better than the AI. 5 points for the exact lap, one less per lap out, 3 for the tyre.</p>
        </div>
        {race && (
          <select id="game-race" aria-label="Race" value={race.file} onChange={(e) => start(races.find((r) => r.file === e.target.value))} className="apex-select" style={{ width: 'auto', maxWidth: '100%' }}>
            {races.map((r) => <option key={r.file} value={r.file}>{r.season} R{r.round} {r.name}</option>)}
          </select>
        )}
      </div>
      {error && <div className="panel" style={{ ...TEXT, borderTop: '2px solid #E10600' }}>{error}</div>}
      {!error && (!replay || !race) && <div style={{ display: 'flex', justifyContent: 'center', padding: 60 }}><div className="apex-spinner" style={{ width: 36, height: 36 }} /></div>}
      {replay && race && <Game key={`${race.file}-${seed}`} race={race} replay={replay} seed={seed} onNewGame={() => start(pickRace(races))} />}
    </PageTransition>
  );
}
