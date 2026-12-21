import React, { useEffect, useState } from 'react';
import './payment-timing.css';

function duration(value) {
  if (value == null || !Number.isFinite(Number(value))) return '—';
  const ms = Number(value);
  return ms < 1000 ? `${ms.toFixed(0)} ms` : `${(ms / 1000).toFixed(2)} s`;
}

export default function PaymentTiming({ token, refreshKey }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      setLoading(true);
      setError('');
      try {
        const response = await fetch('/api/admin/payment-timing', {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
        });
        if (!response.ok) throw new Error(`Could not load timing (HTTP ${response.status}).`);
        const result = await response.json();
        if (!controller.signal.aborted) setData(result);
      } catch (err) {
        if (!controller.signal.aborted) { setData(null); setError(err.message || 'Could not load timing.'); }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    load();
    return () => controller.abort();
  }, [token, refreshKey]);

  return <section className="timing-card" aria-labelledby="timing-title">
    <div className="eyebrow">PAYMENT TIMING</div>
    <h2 id="timing-title">Time to complete</h2>
    <p className="timing-intro">Completed demo payments updated in the last 7 days</p>
    {loading && <p className="timing-message">Loading timing…</p>}
    {!loading && error && <p className="timing-error" role="alert">{error} Select Refresh to try again.</p>}
    {!loading && data && Number(data.sample_count) === 0 && <p className="timing-message">No completed payments in this period yet.</p>}
    {!loading && data && Number(data.sample_count) > 0 && <div className="timing-grid">
      <div><span>COMPLETED PAYMENTS</span><strong>{Number(data.sample_count).toLocaleString()}</strong><small>in this sample</small></div>
      <div><span>MEDIAN · P50</span><strong>{duration(data.p50_ms)}</strong><small>half completed within this time</small></div>
      <div><span>P95</span><strong>{duration(data.p95_ms)}</strong><small>95th percentile</small></div>
      <div><span>AVERAGE</span><strong>{duration(data.mean_ms)}</strong><small>mean elapsed time</small></div>
    </div>}
    <p className="timing-footnote">Time from request creation to completion, including queueing and any admin review. Excludes payments not currently completed. Database timestamps; not a load benchmark.</p>
  </section>;
}
