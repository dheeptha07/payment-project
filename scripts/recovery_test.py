#!/usr/bin/env python3
"""Failure recovery check for an isolated Payment Lab Docker Compose demo.

This temporarily stops Kafka and the fraud service. Run only when no one else is
using the local demo. It creates two test accounts and retains their data.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get('URL', 'http://localhost:8080').rstrip('/')
TIMEOUT = int(os.environ.get('RECOVERY_TIMEOUT', '120'))
AMOUNT = 100  # Paise in the UI; API field remains named amountCents.
stopped = set()


def compose(*args, check=True, timeout=40):
    result = subprocess.run(['docker', 'compose', *args], text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=timeout)
    if check and result.returncode:
        raise RuntimeError(f"docker compose {' '.join(args)} failed:\n{result.stderr.strip()}")
    return result


def request(method, path, data=None, token=None, key=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if key:
        headers['Idempotency-Key'] = key
    body = None if data is None else json.dumps(data).encode('utf-8')
    req = urllib.request.Request(BASE + '/api' + path, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f'API {method} {path}: HTTP {exc.code}: {exc.read().decode(errors="replace")}') from exc


def new_user():
    creds = {'email': f'recovery-{uuid.uuid4()}@example.com', 'password': 'recovery-test-123'}
    account = request('POST', '/register', creds)
    session = request('POST', '/login', creds)
    return session['token'], account['accountId']


def account(token):
    return request('GET', '/account', token=token)['balance_cents']


def payment(token, recipient, key):
    return request('POST', '/payments', {'recipientAccountId': recipient, 'amountCents': AMOUNT}, token, key)


def get_status(token, payment_id):
    rows = request('GET', '/payments', token=token)
    return next((row['status'] for row in rows if row['id'] == payment_id), None)


def wait_for(description, fn, timeout=TIMEOUT, interval=2):
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            if fn():
                return
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            last_error = str(exc)
        time.sleep(interval)
    raise RuntimeError(f'Timed out waiting for {description}' + (f': {last_error}' if last_error else ''))


def stop(service):
    # Record before stopping so cleanup attempts a restart even if stop times out.
    stopped.add(service)
    compose('stop', service, timeout=60)


def start(service):
    compose('start', service, timeout=60)
    stopped.discard(service)


def assert_completed(token, pid):
    status = get_status(token, pid)
    if status in ('DECLINED', 'FLAGGED'):
        raise RuntimeError(f'Payment {pid} ended as {status}, not COMPLETED')
    return status == 'COMPLETED'


def dlt_contains(pid):
    # A timeout after reading current messages is expected from this Kafka tool.
    result = compose('exec', '-T', 'kafka', '/opt/kafka/bin/kafka-console-consumer.sh',
        '--bootstrap-server', 'localhost:9092', '--topic', 'payment-requests.DLT',
        '--from-beginning', '--timeout-ms', '5000', check=False, timeout=20)
    return pid in result.stdout.splitlines()


def replay(pid):
    # Strict UUID parsing prevents SQL injection in the operator command.
    pid = str(uuid.UUID(pid))
    sql = ("UPDATE outbox SET published_at=NULL WHERE payment_id='" + pid + "' "
           "AND EXISTS (SELECT 1 FROM payments WHERE id=outbox.payment_id AND status='PENDING') RETURNING payment_id;")
    result = compose('exec', '-T', 'db', 'psql', '-U', 'payments', '-d', 'payments', '-At', '-c', sql)
    if pid not in result.stdout.splitlines():
        raise RuntimeError(f'{pid} was not replayed: it may no longer be pending')


def ledger(pid):
    pid = str(uuid.UUID(pid))
    sql = f"SELECT count(*),coalesce(sum(amount_cents),0) FROM ledger_entries WHERE payment_id='{pid}';"
    out = compose('exec', '-T', 'db', 'psql', '-U', 'payments', '-d', 'payments', '-At', '-c', sql).stdout.strip()
    if out != '2|0':
        raise RuntimeError(f'Expected 2 balanced ledger entries for {pid}, got {out!r}')


def balances(sender, recipient, sender_before, recipient_before, transfers):
    s, r = account(sender), account(recipient)
    if s != sender_before - transfers * AMOUNT or r != recipient_before + transfers * AMOUNT:
        raise RuntimeError(f'Unexpected balances: sender={s}, recipient={r}')


def main():
    running = set(compose('ps', '--services', '--filter', 'status=running').stdout.splitlines())
    missing = {'db', 'kafka', 'api', 'fraud'} - running
    if missing:
        raise RuntimeError('Start the stack first. Services not running: ' + ', '.join(sorted(missing)))
    sender, _ = new_user()
    recipient, recipient_id = new_user()
    s0, r0 = account(sender), account(recipient)
    if s0 < 2 * AMOUNT:
        raise RuntimeError('Test sender has insufficient demo funds')
    print('Test accounts created; stopping Kafka for the first check.', flush=True)
    stop('kafka')
    key = str(uuid.uuid4())
    p1 = payment(sender, recipient_id, key)['id']
    if get_status(sender, p1) != 'PENDING':
        raise RuntimeError('Expected payment to stay pending while Kafka is stopped')
    balances(sender, recipient, s0, r0, 0)
    start('kafka')
    wait_for('Kafka payment to complete', lambda: assert_completed(sender, p1))
    if payment(sender, recipient_id, key)['id'] != p1:
        raise RuntimeError('Retry did not return the same payment')
    balances(sender, recipient, s0, r0, 1)
    ledger(p1)
    print('PASS: Kafka outage recovered; retry reused payment and ledger balances.', flush=True)

    print('Stopping fraud service to test dead-letter recovery.', flush=True)
    stop('fraud')
    p2 = payment(sender, recipient_id, str(uuid.uuid4()))['id']
    wait_for('payment to appear in the dead-letter topic', lambda: dlt_contains(p2), interval=1)
    if get_status(sender, p2) != 'PENDING':
        raise RuntimeError('Expected dead-lettered payment to remain pending')
    balances(sender, recipient, s0, r0, 1)
    start('fraud')
    wait_for('fraud service readiness', lambda: compose('exec', '-T', 'fraud', 'python', '-c',
        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=2).read()",
        check=False).returncode == 0)
    replay(p2)
    wait_for('replayed payment to complete', lambda: assert_completed(sender, p2))
    balances(sender, recipient, s0, r0, 2)
    ledger(p2)
    print('PASS: dead-lettered payment replayed and settled once.', flush=True)
    print('Test accounts and historical dead-letter messages remain in the demo.', flush=True)


if __name__ == '__main__':
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        sys.exit(1)
    finally:
        for service in list(stopped):
            try:
                print(f'Attempting to restart {service}...', flush=True)
                start(service)
            except Exception as exc:
                print(f'Could not restart {service}: {exc}. Run: docker compose start {service}', file=sys.stderr)
