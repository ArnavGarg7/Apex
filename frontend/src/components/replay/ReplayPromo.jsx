// Shown on pages that are empty when no session is live
import { Link } from 'react-router-dom';

export default function ReplayPromo() {
  return (
    <div className="panel" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap', padding: '16px 24px', borderLeft: '3px solid #E10600' }}>
      <div style={{ fontFamily: 'Titillium Web, sans-serif', fontSize: '0.9rem', color: '#bbb' }}>
        No live session right now. Replay a past race to see this page in action.
      </div>
      <Link to="/replay" className="btn btn-primary" style={{ textDecoration: 'none', color: '#fff' }}>Open Race Replay</Link>
    </div>
  );
}
