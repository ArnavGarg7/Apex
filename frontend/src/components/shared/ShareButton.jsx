import { useState } from 'react';

/** Phones open their share sheet; everywhere else the link is copied. */
export default function ShareButton({ url, text, label = 'Share', id }) {
  const [message, setMessage] = useState(null);

  const share = async () => {
    const link = typeof url === 'function' ? url() : url;
    if (navigator.share && window.matchMedia('(pointer: coarse)').matches) {
      try { await navigator.share({ title: 'APEX', text, url: link }); } catch { /* closed the sheet */ }
      return;
    }
    try {
      await navigator.clipboard.writeText(text ? `${text}\n${link}` : link);
      setMessage('Link copied');
    } catch {
      window.prompt('Copy this link:', link);
    }
    setTimeout(() => setMessage(null), 2500);
  };

  return (
    <button id={id} type="button" className="btn btn-ghost" onClick={share} style={{ padding: '8px 16px', fontSize: '0.62rem' }} aria-live="polite">
      {message || label}
    </button>
  );
}
