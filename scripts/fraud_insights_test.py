#!/usr/bin/env python3
"""Check access and historical flagged counts on the local demo stack."""
import json
import os
import time
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get('URL', 'http://localhost:8080').rstrip('/')
ADMIN_EMAIL = os.environ.get('ADMIN_EMAIL', 'admin@example.com')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'change-me-now')


def api(method, path, data=None, token=None, key=None):
    headers = {'Content-Type': 'application/json'}
    if token: headers['Authorization'] = 'Bearer ' + token
    if key: headers['Idempotency-Key'] = key
    request = urllib.request.Request(BASE+'/api'+path,
        data=None if data is None else json.dumps(data).encode(), headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        try: body = json.loads(error.read())
        except ValueError: body = {}
        return error.code, body


def check(condition, text):
    if not condition: raise RuntimeError(text)


def make_user():
    credentials = {'email': f'insights-{uuid.uuid4()}@example.com', 'password': 'test-password-123'}
    code, account = api('POST', '/register', credentials); check(code == 200, f'register failed: {account}')
    code, session = api('POST', '/login', credentials); check(code == 200, f'login failed: {session}')
    return session['token'], account['accountId']


def insight(admin):
    code, result = api('GET', '/admin/fraud-insights', token=admin)
    check(code == 200, f'insights request failed: {code}, {result}')
    check(result.get('timezone') == 'UTC' and len(result.get('daily', [])) == 7, 'Expected seven UTC days')
    return result


def reason_count(data, reason):
    return next((int(row['total']) for row in data['reasons'] if row['reason'] == reason), 0)


def main():
    code, session = api('POST', '/login', {'email':ADMIN_EMAIL, 'password':ADMIN_PASSWORD})
    check(code == 200 and session.get('role') == 'ADMIN', 'Admin login failed; set ADMIN_EMAIL and ADMIN_PASSWORD if needed')
    admin = session['token']
    sender, _ = make_user()
    _, recipient = make_user()
    code, _ = api('GET', '/admin/fraud-insights', token=sender)
    check(code == 403, f'Expected non-admin 403, got {code}')
    code, _ = api('GET', '/admin/fraud-insights')
    check(code == 401, f'Expected unauthenticated 401, got {code}')
    before = insight(admin)
    code, payment = api('POST', '/payments', {'recipientAccountId':recipient, 'amountCents':500000}, sender, str(uuid.uuid4()))
    check(code == 200, f'payment submission failed: {payment}')
    pid = payment['id']
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        code, history = api('GET', '/payments', token=sender); check(code == 200, 'history request failed')
        row = next((row for row in history if row['id'] == pid), None)
        if row and row['status'] != 'PENDING': break
        time.sleep(1)
    else: raise RuntimeError('Payment did not finish in 60 seconds')
    check(row['status'] == 'FLAGGED' and row.get('reason') == 'Amount rule', f'Expected amount rule: {row}')
    flagged = insight(admin)
    check(flagged['daily'][-1]['day'] == before['daily'][-1]['day'], 'Test crossed UTC midnight; run again')
    check(int(flagged['daily'][-1]['flagged']) >= int(before['daily'][-1]['flagged'])+1, 'Flagged count did not increase')
    check(reason_count(flagged, 'Amount rule') >= reason_count(before, 'Amount rule')+1, 'Amount rule count did not increase')
    code, review = api('POST', f'/admin/payments/{pid}/review', {'decision':'REJECT','note':'analytics test'}, admin)
    check(code == 200 and review.get('status') == 'REJECTED', f'review failed: {review}')
    after = insight(admin)
    check(reason_count(after, 'Amount rule') >= reason_count(flagged, 'Amount rule'), 'Reviewed reason disappeared')
    check(int(after['daily'][-1]['flagged']) >= int(flagged['daily'][-1]['flagged']), 'Reviewed payment disappeared from flagged count')
    print('PASS: insights require admin access and show seven UTC days.')
    print('PASS: a rejected payment remains in historical flagged counts with its original reason.')
    print('Test accounts, payment and review remain in the demo database.')


if __name__ == '__main__':
    main()
