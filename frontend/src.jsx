import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import FraudInsights from './FraudInsights';
import PaymentTiming from './PaymentTiming';

// In this demo, one stored unit is interpreted as one paisa.
const money = (n) =>
  new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(n || 0) / 100);

function rupeesToPaise(value) {
  const match = /^(\d{1,8})(?:\.(\d{1,2}))?$/.exec(value.trim());

  if (!match) return null;

  const paise =
    Number(match[1]) * 100 +
    Number((match[2] || '').padEnd(2, '0'));

  return paise > 0 && paise <= 1000000000 ? paise : null;
}

const date = (value) => {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? String(value) : d.toLocaleString();
};

const paymentDate = (value) => {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString();
};

const paymentTime = (value) => {
  const d = new Date(value);

  return Number.isNaN(d.getTime())
    ? '—'
    : d.toLocaleTimeString([], {
        hour: '2-digit',
        minute: '2-digit',
      });
};

const shortId = (id) =>
  id ? `${id.slice(0, 8)}…${id.slice(-4)}` : '—';

const statusLabel = (value) => {
  const text = String(value || 'Unknown').toLowerCase();
  return text.charAt(0).toUpperCase() + text.slice(1);
};

function App() {
  const [token, setToken] = useState('');
  const [role, setRole] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [recipient, setRecipient] = useState('');
  const [amount, setAmount] = useState('');
  const [key, setKey] = useState(() => crypto.randomUUID());

  const [account, setAccount] = useState(null);
  const [rows, setRows] = useState([]);
  const [stats, setStats] = useState([]);

  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState('ALL');
  const [paymentSearch, setPaymentSearch] = useState('');
  const [loaded, setLoaded] = useState(false);
  const [lastUpdated, setLastUpdated] = useState('');
  const [mode, setMode] = useState('login');
  const [reviewHistory, setReviewHistory] = useState(null);

  async function api(path, options = {}) {
    const response = await fetch('/api' + path, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: 'Bearer ' + token } : {}),
        ...options.headers,
      },
    });

    if (!response.ok) {
      let detail = `Request failed (${response.status}).`;

      try {
        const body = await response.json();
        detail = body.message || detail;
      } catch (_) {
        // Keep the default error message.
      }

      throw new Error(detail);
    }

    return response.json();
  }

  async function run(fn) {
    setBusy(true);
    setNotice(null);

    try {
      await fn();
    } catch (error) {
      setNotice({
        type: 'error',
        text: error.message || 'Something went wrong. Please try again.',
      });
    } finally {
      setBusy(false);
    }
  }

  async function refresh() {
    if (role === 'ADMIN') {
      const [payments, analytics] = await Promise.all([
        api('/admin/payments'),
        api('/admin/analytics'),
      ]);

      setRows(payments);
      setStats(analytics);
    } else {
      const [myAccount, payments] = await Promise.all([
        api('/account'),
        api('/payments'),
      ]);

      setAccount(myAccount);
      setRows(payments);
    }

    setLoaded(true);
    setLastUpdated(new Date().toLocaleTimeString());
  }

  useEffect(() => {
    if (token && role) {
      run(refresh);
    }
  }, [token, role]);

  async function authenticate(event) {
    event.preventDefault();

    await run(async () => {
      if (mode === 'register') {
        await api('/register', {
          method: 'POST',
          body: JSON.stringify({ email, password }),
        });

        setMode('login');
        setPassword('');
        setNotice({
          type: 'success',
          text: 'Account created. Sign in to continue.',
        });
      } else {
        const result = await api('/login', {
          method: 'POST',
          body: JSON.stringify({ email, password }),
        });

        setToken(result.token);
        setRole(result.role);
        setPassword('');
      }
    });
  }

  async function transfer(event) {
    event.preventDefault();

    const amountPaise = rupeesToPaise(amount);

    if (!recipient.trim() || amountPaise === null) {
      setNotice({
        type: 'error',
        text:
          'Enter a recipient email and an amount from ₹0.01 to ' +
          '₹1,00,00,000.00, with at most two decimal places.',
      });
      return;
    }

    await run(async () => {
      const result = await api('/payments', {
        method: 'POST',
        headers: {
          'Idempotency-Key': key,
        },
        body: JSON.stringify({
          recipientEmail: recipient.trim(),
          amountCents: amountPaise,
        }),
      });

      // Keep the same key if the request fails.
      setKey(crypto.randomUUID());
      setRecipient('');
      setAmount('');

      setNotice({
        type: 'success',
        text:
          `Payment accepted · ${shortId(result.id)} · ` +
          `${result.status}. Refresh to check progress.`,
      });

      try {
        await refresh();
      } catch (_) {
        // The payment was accepted even if refreshing fails.
      }
    });
  }

  async function report() {
    const response = await fetch('/api/admin/report-detailed.csv', {
      headers: {
        Authorization: 'Bearer ' + token,
      },
    });

    if (!response.ok) {
      throw new Error('Could not download the report.');
    }

    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');

    link.href = url;
    link.download = 'payments.csv';
    link.click();

    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function decide(row, decision) {
    const note = window.prompt(
      `${decision === 'APPROVE' ? 'Approve' : 'Reject'} ${money(
        row.amount_cents
      )}? Add an optional review note:`,
      ''
    );

    if (note === null) return;

    if (
      decision === 'APPROVE' &&
      !window.confirm(
        'Approving will attempt to transfer the funds now. Continue?'
      )
    ) {
      return;
    }

    await run(async () => {
      const result = await api(`/admin/payments/${row.id}/review`, {
        method: 'POST',
        body: JSON.stringify({ decision, note }),
      });

      setNotice({
        type: 'success',
        text: `Review recorded. Payment status: ${result.status}.`,
      });

      try {
        await refresh();
      } catch (_) {
        // The review was recorded even if refreshing fails.
      }
    });
  }

  async function showReviews(row) {
    await run(async () => {
      const history = await api(`/admin/payments/${row.id}/reviews`);

      setReviewHistory({
        id: row.id,
        items: history,
      });
    });
  }

  async function signOut() {
    setBusy(true);
    setNotice(null);

    try {
      const response = await fetch('/api/logout', {
        method: 'POST',
        headers: {
          Authorization: 'Bearer ' + token,
        },
      });

      if (!response.ok && response.status !== 401) {
        throw new Error('Sign-out failed.');
      }

      setReviewHistory(null);
      setToken('');
      setRole('');
      setAccount(null);
      setRows([]);
      setStats([]);
      setLoaded(false);
      setFilter('ALL');
      setPaymentSearch('');
      setNotice(null);
      setKey(crypto.randomUUID());
    } catch (error) {
      setNotice({
        type: 'error',
        text:
          'Could not sign out on the server. ' +
          'Check the connection and try again.',
      });
    } finally {
      setBusy(false);
    }
  }

  const admin = role === 'ADMIN';
  const searchText = paymentSearch.trim().toLowerCase();

  const filtered = rows.filter((row) => {
    const matchesStatus =
      filter === 'ALL' || row.status === filter;

    const matchesPaymentId = String(row.id || '')
      .toLowerCase()
      .includes(searchText);

    return matchesStatus && matchesPaymentId;
  });

  const counts = Object.fromEntries(
    stats.map((item) => [item.status, Number(item.count)])
  );

  const total = stats.reduce(
    (sum, item) => sum + Number(item.count),
    0
  );

  const completed = counts.COMPLETED || 0;
  const initials = (email[0] || 'U').toUpperCase();

  if (!token) {
    return (
      <div className="auth-layout">
        <div className="auth-story">
          <div className="brand">
            <span className="brand-mark">↗</span>
            <span>
              payment<span className="brand-light">lab</span>
            </span>
          </div>

          <div className="story-content">
            <div className="eyebrow light">PAYMENTS, SIMPLIFIED</div>

            <h1>
              Move money.
              <br />
              <em>Understand every move.</em>
            </h1>

            <p>
              A closer look at how payments flow, from the first
              request to the final transaction.
            </p>

            <div className="story-line">
              <span className="story-dot" /> BUILT FOR EXPLORATION
            </div>
          </div>

          <div className="story-footer">
            A payment infrastructure demo <span>01 / 03</span>
          </div>
        </div>

        <div className="auth-side">
          <div className="auth-card">
            <div className="mobile-brand brand">
              <span className="brand-mark">↗</span>
              paymentlab
            </div>

            <div className="eyebrow">WELCOME TO PAYMENT LAB</div>

            <h2>
              {mode === 'login'
                ? 'Good to see you.'
                : 'Create an account.'}
            </h2>

            <p className="muted">
              {mode === 'login'
                ? 'Sign in to access your payment workspace.'
                : 'Start exploring with your own demo account.'}
            </p>

            {notice && (
              <div role="alert" className={'notice ' + notice.type}>
                {notice.text}
              </div>
            )}

            <form onSubmit={authenticate}>
              <label>
                Email address
                <input
                  type="email"
                  autoComplete="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="you@example.com"
                  required
                />
              </label>

              <label>
                Password
                <input
                  type="password"
                  autoComplete={
                    mode === 'login'
                      ? 'current-password'
                      : 'new-password'
                  }
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="At least 8 characters"
                  required
                />
              </label>

              <button className="primary auth-submit" disabled={busy}>
                {busy
                  ? 'Please wait…'
                  : mode === 'login'
                    ? 'Sign in'
                    : 'Create account'}

                <span>→</span>
              </button>
            </form>

            <p className="auth-switch">
              {mode === 'login'
                ? 'New to Payment Lab?'
                : 'Already have an account?'}{' '}

              <button
                className="link"
                onClick={() => {
                  setMode(mode === 'login' ? 'register' : 'login');
                  setNotice(null);
                }}
              >
                {mode === 'login'
                  ? 'Create an account'
                  : 'Sign in'}
              </button>
            </p>

            <div className="demo-note">
              <span>✳</span>

              <div>
                <strong>Demo environment</strong>
                <p>
                  Simulated balances and synthetic fraud checks.
                  No real money moves.
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">↗</span>

          <span>
            payment<span className="brand-light">lab</span>
          </span>

          <span className="demo-badge">DEMO</span>
        </div>

        <div className="top-right">
          <div className="profile">
            <span className="avatar">{initials}</span>

            <div>
              <strong>{email}</strong>
              <small>
                {admin ? 'Administrator' : 'Personal account'}
              </small>
            </div>
          </div>

          <button className="signout" onClick={signOut}>
            Sign out ↗
          </button>
        </div>
      </header>

      <main className="container">
        <div className="breadcrumb">
          WORKSPACE <span>/</span> {admin ? 'OVERVIEW' : 'ACCOUNT'}
        </div>

        <div className="page-heading">
          <div>
            <h1>
              {admin
                ? 'Operations overview'
                : 'Your money, in motion.'}
            </h1>

            <p>
              {admin
                ? 'Monitor activity and review transaction outcomes.'
                : 'A clear view of your balance and recent activity.'}
            </p>
          </div>

          <div className="heading-actions">
            <span className="updated">
              {lastUpdated
                ? `Updated ${lastUpdated}`
                : 'Ready when you are'}
            </span>

            <button
              className="button secondary"
              disabled={busy}
              onClick={() => run(refresh)}
            >
              <span className="refresh-icon">↻</span> Refresh
            </button>
          </div>
        </div>

        {notice && (
          <div role="status" className={'notice ' + notice.type}>
            {notice.text}

            <button
              aria-label="Dismiss message"
              onClick={() => setNotice(null)}
            >
              ×
            </button>
          </div>
        )}

        {admin ? (
          <>
            <div className="admin-metrics">
              <div className="metric">
                <div className="metric-label">Total transactions</div>
                <div className="metric-value">
                  {total.toLocaleString()}
                </div>
                <p>Across all statuses</p>
              </div>

              <div className="metric">
                <div className="metric-label">Completed</div>
                <div className="metric-value">
                  {completed.toLocaleString()}
                </div>
                <p>Payments processed</p>
              </div>

              <button
                type="button"
                className="metric metric-flagged"
                aria-pressed={filter === 'FLAGGED'}
                onClick={() => {
                  setFilter('FLAGGED');
                  document
                    .getElementById('transactions')
                    ?.scrollIntoView({
                      behavior: 'smooth',
                      block: 'start',
                    });
                }}
              >
                <span className="metric-label">Flagged</span>
                <span className="metric-value">
                  {(counts.FLAGGED || 0).toLocaleString()}
                </span>
                <span className="metric-help">
                  View flagged payments
                </span>
              </button>

              <div className="metric">
                <div className="metric-label">Pending</div>
                <div className="metric-value">
                  {(counts.PENDING || 0).toLocaleString()}
                </div>
                <p>Awaiting processing</p>
              </div>
            </div>

            <div className="status-breakdown">
              <strong>Status breakdown:</strong>{' '}
              {stats.length === 0
                ? 'No payment totals yet.'
                : stats
                    .map(
                      (item) =>
                        `${statusLabel(item.status)}: ` +
                        Number(item.count).toLocaleString()
                    )
                    .join(' · ')}
            </div>

            <PaymentTiming
              token={token}
              refreshKey={lastUpdated}
            />

            <FraudInsights
              token={token}
              refreshKey={lastUpdated}
            />
          </>
        ) : (
          <div className="overview-grid">
            <section className="balance-card">
              <div className="balance-top">
                <span>YOUR BALANCE</span>
                <span className="balance-icon">↗</span>
              </div>

              <div className="balance-amount">
                {account ? money(account.balance_cents) : '—'}
              </div>

              <p>Available in your demo account</p>

              <div className="balance-bottom">
                <span>ACCOUNT ID</span>

                <code title={account?.id}>
                  {account ? shortId(account.id) : 'Loading…'}
                </code>

                <button
                  className="copy"
                  disabled={!account}
                  onClick={() =>
                    run(async () => {
                      await navigator.clipboard.writeText(account.id);

                      setNotice({
                        type: 'success',
                        text: 'Account ID copied.',
                      });
                    })
                  }
                >
                  Copy
                </button>
              </div>

              <div className="balance-decoration" />
            </section>

            <section className="transfer-card">
              <div className="section-heading">
                <div>
                  <div className="eyebrow">MAKE A PAYMENT</div>
                  <h2>Send money</h2>
                  <p>Transfer securely to another demo account.</p>
                </div>

                <div className="section-icon">↗</div>
              </div>

              <form onSubmit={transfer}>
                <div className="form-grid">
                  <label>
                    Recipient email
                    <input
                      type="email"
                      value={recipient}
                      onChange={(event) =>
                        setRecipient(event.target.value)
                      }
                      placeholder="name@example.com"
                      required
                    />
                  </label>

                  <label>
                    Amount{' '}
                    <span className="label-unit">IN RUPEES</span>

                    <input
                      type="number"
                      min="0.01"
                      max="10000000"
                      step="0.01"
                      value={amount}
                      onChange={(event) =>
                        setAmount(event.target.value)
                      }
                      placeholder="e.g. 250.00"
                      required
                    />
                  </label>
                </div>

                <div className="transfer-bottom">
                  <p>
                    Payments are processed asynchronously.
                    <br />
                    <span>
                      Keep the details unchanged if you retry a
                      failed request.
                    </span>
                  </p>

                  <button className="primary" disabled={busy}>
                    {busy ? 'Please wait…' : 'Send payment'}
                    <span>→</span>
                  </button>
                </div>
              </form>
            </section>
          </div>
        )}

        <section className="activity" id="transactions">
          <div className="activity-head">
            <div>
              <div className="eyebrow">
                {admin ? 'TRANSACTION MONITOR' : 'YOUR ACTIVITY'}
              </div>

              <h2>
                {admin
                  ? 'Recent transactions'
                  : 'Transaction history'}
              </h2>

              <p>
                {admin
                  ? 'Showing up to 200 recent transactions.'
                  : 'Showing up to 100 recent transactions.'}
              </p>
            </div>

            {admin && (
              <button
                type="button"
                className="button secondary export-button"
                disabled={busy}
                onClick={() => run(report)}
                title={
                  'Export up to 10,000 transactions; ' +
                  'amounts are in paise'
                }
              >
                ↓ &nbsp;Export CSV
              </button>
            )}

            <label className="filter-label">
              Payment ID

              <input
                type="search"
                value={paymentSearch}
                onChange={(event) =>
                  setPaymentSearch(event.target.value)
                }
                placeholder="Search payment ID"
              />
            </label>

            <label className="filter-label">
              Status

              <select
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
              >
                <option value="ALL">All statuses</option>
                <option value="COMPLETED">Completed</option>
                <option value="PENDING">Pending</option>
                <option value="FLAGGED">Flagged</option>
                <option value="DECLINED">Declined</option>
                <option value="REJECTED">Rejected</option>
              </select>
            </label>
          </div>

          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Transaction</th>
                  {!admin && <th>Type</th>}
                  <th className="amount-heading">Amount</th>
                  <th>Status</th>
                  <th>Risk score</th>
                  <th>Reason</th>
                  <th>Date</th>
                  <th>Time</th>
                  {admin && <th>Review</th>}
                </tr>
              </thead>

              <tbody>
                {filtered.map((row) => (
                  <tr
                    key={row.id}
                    className={
                      row.status === 'FLAGGED' ? 'flagged-row' : ''
                    }
                  >
                    <td>
                      <div className="transaction-cell">
                        <strong title={row.id}>
                          {shortId(row.id)}
                        </strong>

                        <button
                          type="button"
                          className="button secondary copy-id"
                          aria-label={`Copy payment ID ${row.id}`}
                          onClick={() =>
                            run(async () => {
                              await navigator.clipboard.writeText(
                                row.id
                              );

                              setNotice({
                                type: 'success',
                                text: 'Payment ID copied.',
                              });
                            })
                          }
                        >
                          Copy
                        </button>
                      </div>
                    </td>

                    {!admin && (
                      <td>
                        {account && row.sender_id === account.id
                          ? 'Sent'
                          : account &&
                              row.recipient_id === account.id
                            ? 'Received'
                            : '—'}
                      </td>
                    )}

                    <td className="amount-cell">
                      {money(row.amount_cents)}
                    </td>

                    <td>
                      <span
                        className={
                          'status ' +
                          String(row.status).toLowerCase()
                        }
                      >
                        <i /> {row.status}
                      </span>
                    </td>

                    <td>
                      {row.fraud_score == null ||
                      !Number.isFinite(Number(row.fraud_score))
                        ? '—'
                        : Number(row.fraud_score).toFixed(2)}
                    </td>

                    <td>{row.reason || '—'}</td>
                    <td>{paymentDate(row.created_at)}</td>
                    <td>{paymentTime(row.created_at)}</td>

                    {admin && (
                      <td>
                        <div className="actions">
                          {row.status === 'FLAGGED' && (
                            <>
                              <button
                                className="button secondary"
                                disabled={busy}
                                onClick={() =>
                                  decide(row, 'APPROVE')
                                }
                              >
                                Approve
                              </button>

                              <button
                                className="button secondary"
                                disabled={busy}
                                onClick={() =>
                                  decide(row, 'REJECT')
                                }
                              >
                                Reject
                              </button>
                            </>
                          )}

                          <button
                            className="button secondary"
                            disabled={busy}
                            onClick={() => showReviews(row)}
                          >
                            History
                          </button>
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>

            {filtered.length === 0 && (
              <div className="empty">
                {!loaded
                  ? 'Loading transactions…'
                  : rows.length
                    ? 'No transactions match your search and status filter.'
                    : 'No transactions yet. Your activity will appear here.'}
              </div>
            )}
          </div>

          <div className="activity-footer">
            <span>
              {filtered.length}{' '}
              {filtered.length === 1
                ? 'transaction'
                : 'transactions'}{' '}
              shown
            </span>

            <span>Data updates when you refresh</span>
          </div>
        </section>

        {admin && reviewHistory && (
          <section className="activity" aria-live="polite">
            <div className="activity-head">
              <div>
                <div className="eyebrow">REVIEW HISTORY</div>
                <h2>Payment {shortId(reviewHistory.id)}</h2>
              </div>

              <button
                className="button secondary"
                onClick={() => setReviewHistory(null)}
              >
                Close
              </button>
            </div>

            <div className="empty">
              {reviewHistory.items.length === 0 ? (
                'No reviews recorded.'
              ) : (
                reviewHistory.items.map((item, index) => (
                  <p key={index}>
                    {item.decision} → {item.outcome} ·{' '}
                    {item.reviewer_email} ·{' '}
                    {date(item.created_at)} · Original reason:{' '}
                    {item.original_reason || '—'} · Note:{' '}
                    {item.note || '—'}
                  </p>
                ))
              )}
            </div>
          </section>
        )}

        <footer>
          <span>
            <span className="footer-dot" /> DEMO ENVIRONMENT
          </span>

          <span>Simulated funds · Synthetic fraud scoring</span>
        </footer>
      </main>
    </div>
  );
}

createRoot(document.getElementById('root')).render(<App />);