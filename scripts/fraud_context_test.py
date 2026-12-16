#!/usr/bin/env python3
"""Integration test for payment-frequency detection on a running demo stack."""
import json
import os
import time
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get('URL', 'http://localhost:8080').rstrip('/')


def api(method, path, data=None, token=None, key=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if key:
        headers['Idempotency-Key'] = key
    req = urllib.request.Request(BASE + '/api' + path,
        data=None if data is None else json.dumps(data).encode(), headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f'{method} {path}: HTTP {error.code}: {error.read().decode(errors="replace")}') from error


def user():
    credentials = {'email': f'fraud-context-{uuid.uuid4()}@example.com', 'password': 'fraud-test-123'}
    account = api('POST', '/register', credentials)
    login = api('POST', '/login', credentials)
    return login['token'], account['accountId']


def wait_final(token, payment_id):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        rows = api('GET', '/payments', token=token)
        row = next((item for item in rows if item['id'] == payment_id), None)
        if row and row['status'] != 'PENDING':
            return row
        time.sleep(1)
    raise RuntimeError(f'Payment {payment_id} did not finish in 60 seconds')


def main():
    sender, _ = user()
    recipient, recipient_id = user()
    sender_before = api('GET', '/account', token=sender)['balance_cents']
    recipient_before = api('GET', '/account', token=recipient)['balance_cents']
    if sender_before < 10:
        raise RuntimeError('Demo starting balance must be at least 10 paise')
    for i in range(11):
        payment = api('POST', '/payments', {'recipientAccountId': recipient_id, 'amountCents': 1},
                      token=sender, key=str(uuid.uuid4()))
        result = wait_final(sender, payment['id'])
        expected = 'COMPLETED' if i < 10 else 'FLAGGED'
        if result['status'] != expected:
            raise RuntimeError(f'Payment {i+1}: expected {expected}, got {result}')
        if i == 10 and result.get('reason') != 'High payment frequency':
            raise RuntimeError(f'Expected frequency rule, got {result}')
        print(f"Payment {i+1}: {result['status']}", flush=True)
    sender_after = api('GET', '/account', token=sender)['balance_cents']
    recipient_after = api('GET', '/account', token=recipient)['balance_cents']
    if sender_after != sender_before - 10 or recipient_after != recipient_before + 10:
        raise RuntimeError(f'Unexpected balances: sender={sender_after}, recipient={recipient_after}')
    print('PASS: frequency rule flagged payment 11 without moving its funds.')
    print('Test accounts and payments remain in the demo database.')


if __name__ == '__main__':
    main()
