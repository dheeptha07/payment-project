#!/usr/bin/env python3
"""Test simultaneous idempotency-key requests against the local demo.

Requires a running Docker Compose stack. Creates demo users and payments;
these remain in the local database. No real money is involved.
"""
import concurrent.futures
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get('URL', 'http://localhost:8080').rstrip('/')
WORKERS = 12


def request(method, path, body=None, token=None, key=None):
    headers = {'Content-Type': 'application/json'}
    if token: headers['Authorization'] = 'Bearer ' + token
    if key: headers['Idempotency-Key'] = key
    req = urllib.request.Request(BASE + '/api' + path,
        data=None if body is None else json.dumps(body).encode(), headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return res.status, json.load(res)
    except urllib.error.HTTPError as exc:
        data = exc.read().decode('utf-8', errors='replace')
        try: data = json.loads(data)
        except ValueError: pass
        return exc.code, data


def require(condition, message):
    if not condition: raise RuntimeError(message)


def user():
    creds = {'email': f'idempotency-{uuid.uuid4()}@example.com', 'password': 'race-test-123'}
    code, account = request('POST', '/register', creds)
    require(code == 200, f'Registration failed: {account}')
    code, session = request('POST', '/login', creds)
    require(code == 200, f'Login failed: {session}')
    return session['token'], account['accountId']


def balance(token):
    code, account = request('GET', '/account', token=token)
    require(code == 200, f'Account lookup failed: {account}')
    return int(account['balance_cents'])


def submit(token, recipient, amount, key):
    return request('POST', '/payments', {'recipientAccountId': recipient, 'amountCents': amount}, token, key)


def parallel_calls(token, recipient, amounts, key):
    gate = threading.Barrier(len(amounts))
    def send(amount):
        gate.wait(timeout=20)
        return amount, submit(token, recipient, amount, key)
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(amounts)) as executor:
        return list(executor.map(send, amounts))


def wait_completed(token, pid):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        code, rows = request('GET', '/payments', token=token)
        require(code == 200, f'Could not load history: {rows}')
        matching = [row for row in rows if row['id'] == pid]
        if matching and matching[0]['status'] != 'PENDING':
            require(matching[0]['status'] == 'COMPLETED', f'Unexpected payment status: {matching[0]}')
            require(len(matching) == 1, f'Duplicate history entries: {matching}')
            return
        time.sleep(1)
    raise RuntimeError(f'Payment {pid} did not complete within 90 seconds')


def check_ledger(pid, sender_id, recipient_id, amount):
    pid, sender_id, recipient_id = map(lambda value: str(uuid.UUID(value)), [pid, sender_id, recipient_id])
    query = f"SELECT account_id,amount_cents FROM ledger_entries WHERE payment_id='{pid}' ORDER BY account_id;"
    result = subprocess.run(['docker', 'compose', 'exec', '-T', 'db', 'psql', '-U', 'payments', '-d', 'payments', '-At', '-c', query],
                            text=True, capture_output=True, timeout=30)
    require(result.returncode == 0, f'Ledger query failed: {result.stderr.strip()}')
    entries = {}
    lines = result.stdout.strip().splitlines()
    for line in lines:
        account_id, value = line.split('|', 1)
        entries[account_id] = int(value)
    require(len(lines) == 2 and entries == {sender_id: -amount, recipient_id: amount},
            f'Unexpected ledger entries: {result.stdout!r}')


def main():
    sender, sender_id = user()
    recipient, recipient_id = user()
    sender_before, recipient_before = balance(sender), balance(recipient)
    require(sender_before >= 400, 'Test needs a starting balance of at least 400 paise')

    print(f'Sending {WORKERS} matching requests simultaneously...', flush=True)
    key = str(uuid.uuid4()); amount = 101
    results = parallel_calls(sender, recipient_id, [amount] * WORKERS, key)
    failures = [(code, body) for _, (code, body) in results if code != 200]
    require(not failures, f'Expected all matching requests accepted; failures: {failures}')
    ids = {body['id'] for _, (_, body) in results}
    require(len(ids) == 1, f'Identical requests created multiple payment IDs: {ids}')
    first_id = ids.pop(); wait_completed(sender, first_id)
    require(balance(sender) == sender_before-amount, 'Sender balance was not debited once')
    require(balance(recipient) == recipient_before+amount, 'Recipient balance was not credited once')
    check_ledger(first_id, sender_id, recipient_id, amount)
    print('PASS: concurrent matching requests returned one payment and one balanced transfer.', flush=True)

    print('Sending concurrent requests with the same key and different amounts...', flush=True)
    key = str(uuid.uuid4())
    results = parallel_calls(sender, recipient_id, [37, 73], key)
    codes = sorted(result[0] for _, result in results)
    require(codes == [200, 409], f'Expected one HTTP 200 and one HTTP 409: {results}')
    winning_amount, (_, winning_body) = next(item for item in results if item[1][0] == 200)
    second_id = winning_body['id']; wait_completed(sender, second_id)
    require(balance(sender) == sender_before-amount-winning_amount, 'Sender balance does not match winning request')
    require(balance(recipient) == recipient_before+amount+winning_amount, 'Recipient balance does not match winning request')
    check_ledger(second_id, sender_id, recipient_id, winning_amount)
    print('PASS: conflicting requests produced one payment and one conflict.', flush=True)
    print('Test accounts and payments remain in the local demo database.')


if __name__ == '__main__':
    try: main()
    except (Exception, KeyboardInterrupt) as error:
        print(f'FAIL: {error}', flush=True)
        raise SystemExit(1)
