import React, { useEffect, useState } from 'react';
import './fraud-insights.css';

export default function FraudInsights({ token, refreshKey }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();

    async function load() {
      setLoading(true);
      setError('');

      try {
        const response = await fetch('/api/admin/fraud-insights', {
          headers: {
            Authorization: `Bearer ${token}`,
          },
          signal: controller.signal,
        });

        if (!response.ok) {
          throw new Error(
            `Could not load insights (HTTP ${response.status}).`
          );
        }

        const result = await response.json();

        if (!controller.signal.aborted) {
          setData(result);
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setData(null);
          setError(err.message || 'Could not load insights.');
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    load();

    return () => controller.abort();
  }, [token, refreshKey]);

  const days = data?.daily || [];
  const reasons = data?.reasons || [];

  const total = days.reduce(
    (sum, day) => sum + (Number(day.total) || 0),
    0
  );

  const flagged = days.reduce(
    (sum, day) => sum + (Number(day.flagged) || 0),
    0
  );

  const largestDay = Math.max(
    0,
    ...days.map((day) => Number(day.total) || 0)
  );

  // Four evenly spaced intervals, always using whole payments.
  const tickStep = Math.max(1, Math.ceil(largestDay / 4));
  const chartMax = tickStep * 4;
  const ticks = [4, 3, 2, 1, 0].map((n) => n * tickStep);

  return (
    <section
      className="insights-card"
      aria-labelledby="insights-title"
    >
      <div className="insights-heading">
        <div>
          <div className="eyebrow">Fraud analytics</div>
          <h2 id="insights-title">Recent risk activity</h2>
          <p>Last 7 calendar days · Payment creation date · UTC</p>
        </div>

        {data && (
          <div className="insights-total">
            <strong>{flagged.toLocaleString()}</strong>
            <span>
              {' '}of {total.toLocaleString()} payments flagged
            </span>
          </div>
        )}
      </div>

      {loading && (
        <p className="insights-message">Loading insights…</p>
      )}

      {!loading && error && (
        <p className="insights-error" role="alert">
          {error} Select Refresh to try again.
        </p>
      )}

      {!loading && data && (
        <div className="insights-grid">
          <div className="risk-chart-panel">
            <div className="risk-chart-heading">
              <div>
                <h3>Payment activity</h3>
                <p className="insights-hint">
                  Daily totals, including reviewed payments
                </p>
              </div>

              <div className="risk-legend" aria-label="Chart legend">
                <span>
                  <i className="risk-legend-normal" aria-hidden="true" />
                  Not flagged
                </span>

                <span>
                  <i className="risk-legend-flagged" aria-hidden="true" />
                  Flagged
                </span>
              </div>
            </div>

            <div className="risk-chart-scroll">
              <div className="risk-chart">
                <div className="risk-axis" aria-hidden="true">
                  {ticks.map((tick) => (
                    <span key={tick}>{tick}</span>
                  ))}
                </div>

                <div className="risk-plot">
                  <div className="risk-gridlines" aria-hidden="true">
                    {ticks.map((tick) => (
                      <span key={tick} />
                    ))}
                  </div>

                  <ul
                    className="risk-bars"
                    aria-label="Daily payment activity"
                  >
                    {days.map((day) => {
                      const dayTotal = Number(day.total) || 0;
                      const dayFlagged = Number(day.flagged) || 0;
                      const dayNotFlagged = Math.max(
                        0,
                        dayTotal - dayFlagged
                      );

                      const description =
                        `${day.day}: ${dayTotal} payments, ` +
                        `${dayFlagged} flagged`;

                      return (
                        <li
                          key={day.day}
                          className="risk-day"
                          tabIndex={0}
                          title={description}
                          aria-label={description}
                        >
                          <div
                            className="risk-bar-area"
                            aria-hidden="true"
                          >
                            <div className="risk-bar-stack">
                              <span
                                className="risk-bar-flagged"
                                style={{
                                  height: `${
                                    (dayFlagged / chartMax) * 100
                                  }%`,
                                }}
                              />

                              <span
                                className="risk-bar-normal"
                                style={{
                                  height: `${
                                    (dayNotFlagged / chartMax) * 100
                                  }%`,
                                }}
                              />
                            </div>
                          </div>

                          <span className="risk-day-label">
                            {String(day.day).slice(5)}
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              </div>
            </div>

            <p className="risk-chart-note">
              Hover over or focus on a date for its exact count.
              Flagged totals include payments already reviewed.
            </p>
          </div>

          <div className="risk-reasons-panel">
            <h3>Flag reasons</h3>

            <p className="insights-hint">
              Original reasons, including reviewed payments.
            </p>

            {reasons.length ? (
              <ul className="insights-reasons">
                {reasons.map((item) => (
                  <li key={item.reason}>
                    <span>{item.reason}</span>
                    <strong>{item.total}</strong>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="insights-message">
                No flagged payments in this period.
              </p>
            )}
          </div>
        </div>
      )}

      <p className="insights-footnote">
        Based on demo activity and synthetic fraud scoring;
        counts are not validated fraud outcomes.
      </p>
    </section>
  );
}