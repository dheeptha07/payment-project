import React, { useEffect, useState } from 'react';
import './fraud-insights.css';

export default function FraudInsights({ token, refreshKey }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      setLoading(true); setError('');
      try {
        const response = await fetch('/api/admin/fraud-insights', {
          headers: { Authorization: `Bearer ${token}` }, signal: controller.signal,
        });
        if (!response.ok) throw new Error(`Could not load insights (HTTP ${response.status}).`);
        const result = await response.json();
        if (!controller.signal.aborted) setData(result);
      } catch (err) {
        if (!controller.signal.aborted) { setData(null); setError(err.message || 'Could not load insights.'); }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    load();
    return () => controller.abort();
  }, [token, refreshKey]);

  const days = data?.daily || [];
  const reasons = data?.reasons || [];
  const max = Math.max(1, ...days.map(day => Number(day.total)));
  const total = days.reduce((sum, day) => sum + Number(day.total), 0);
  const flagged = days.reduce((sum, day) => sum + Number(day.flagged), 0);

  return <section className="insights-card" aria-labelledby="insights-title">
    <div className="insights-heading"><div><div className="eyebrow">FRAUD ANALYTICS</div>
      <h2 id="insights-title">Recent risk activity</h2>
      <p>Last 7 calendar days by payment creation date · UTC</p></div>
      {data && <div className="insights-total"><strong>{flagged}</strong><span> of {total} payments flagged</span></div>}
    </div>
    {loading && <p className="insights-message">Loading insights…</p>}
    {!loading && error && <p className="insights-error" role="alert">{error} Select Refresh to try again.</p>}
    {!loading && data && <div className="insights-grid">
      <div><h3>Payments per day</h3><p className="insights-hint">Bar length shows total payments; flagged count includes reviewed payments.</p>
        <ul className="insights-days">{days.map(day => <li key={day.day}>
          <span className="insights-date">{day.day.slice(5)}</span>
          <div className="insights-track" aria-hidden="true"><div className="insights-bar" style={{width: `${100 * Number(day.total) / max}%`}} /></div>
          <span className="insights-count">{day.total} total · {day.flagged} flagged</span>
        </li>)}</ul>
      </div>
      <div><h3>Flag reasons</h3><p className="insights-hint">Original reasons, including payments already reviewed.</p>
        {reasons.length ? <ul className="insights-reasons">{reasons.map(item => <li key={item.reason}><span>{item.reason}</span><strong>{item.total}</strong></li>)}</ul> : <p className="insights-message">No flagged payments in this period.</p>}
      </div>
    </div>}
    <p className="insights-footnote">Based on demo activity and synthetic fraud scoring; counts are not validated fraud outcomes.</p>
  </section>;
}
