// Explains a slow or missing backend instead of leaving "--" on the page
import { useServerStore } from '@/store/serverStore';

export default function ServerStatus() {
  const { status, retry } = useServerStore();
  if (status === 'ok') return null;
  const down = status === 'down';
  return (
    <div role="status" className="server-status" style={{ borderColor: down ? '#E10600' : '#F59E0B' }}>
      {!down && <div className="apex-spinner" style={{ width: 18, height: 18, borderWidth: 2, flexShrink: 0 }} />}
      <span style={{ flex: 1 }}>
        {down
          ? 'The server is not answering. Check your connection, or try again in a minute.'
          : 'Waking up the server. This can take up to 30 seconds after a quiet spell.'}
      </span>
      {down && <button className="btn btn-primary" style={{ padding: '6px 16px', fontSize: '0.62rem' }} onClick={retry}>Retry</button>}
    </div>
  );
}
