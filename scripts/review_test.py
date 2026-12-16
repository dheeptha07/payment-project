#!/usr/bin/env python3
"""Exercise admin reviews against the running local demo; creates demo accounts."""
import concurrent.futures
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
    req = urllib.request.Request(BASE+'/api'+path, None if data is None else json.dumps(data).encode(), headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            return res.status, json.load(res)
    except urllib.error.HTTPError as exc:
        try: body = json.loads(exc.read())
        except ValueError: body = {}
        return exc.code, body


def expect(condition, message):
    if not condition: raise RuntimeError(message)


def new_user():
    credentials = {'email': f'review-{uuid.uuid4()}@example.com', 'password':'review-test-password'}
    status, acct = api('POST', '/register', credentials); expect(status == 200, f'register: {acct}')
    status, session = api('POST', '/login', credentials); expect(status == 200, f'login: {session}')
    return session['token'], acct['accountId']


def balance(token):
    status, a = api('GET','/account',token=token); expect(status == 200, f'account: {a}'); return a['balance_cents']


def transfer(token, to, amount):
    status, obj = api('POST','/payments',{'recipientAccountId':to,'amountCents':amount}, token, str(uuid.uuid4()))
    expect(status == 200, f'create: {obj}'); pid = obj['id']; deadline = time.monotonic()+60
    while time.monotonic() < deadline:
        status, rows = api('GET','/payments',token=token); expect(status == 200, 'Could not load history')
        row = next((row for row in rows if row['id'] == pid), None)
        if row and row['status'] != 'PENDING': return row
        time.sleep(1)
    raise RuntimeError(f'Payment {pid} did not finish')


def main():
    status, session = api('POST','/login',{'email':ADMIN_EMAIL,'password':ADMIN_PASSWORD})
    expect(status == 200 and session['role'] == 'ADMIN', 'Admin login failed; set ADMIN_EMAIL and ADMIN_PASSWORD if customized')
    admin = session['token']; sender, _ = new_user(); recipient, rid = new_user()
    start_s, start_r = balance(sender), balance(recipient)
    expect(start_s >= 11 and start_s < 500000, 'Use default demo balance (must be 11..499999 paise)')
    for n in range(10):
        p=transfer(sender,rid,1); expect(p['status']=='COMPLETED', f'payment {n+1}: {p}')
    flagged=transfer(sender,rid,1); expect(flagged['status']=='FLAGGED',f'not flagged: {flagged}')
    pid=flagged['id']; endpoint=f'/admin/payments/{pid}/review'
    status, _ = api('POST',endpoint,{'decision':'APPROVE','note':'unauthorized'},sender)
    expect(status==403,f'expected user review to be forbidden, got {status}')
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _: api('POST',endpoint,{'decision':'APPROVE','note':'concurrent test'},admin),range(2)))
    expect(sorted(s for s,_ in results)==[200,409],f'expected one approval and one conflict: {results}')
    success=next(body for status,body in results if status==200)
    expect(success['status']=='COMPLETED',f'expected completed: {success}')
    expect(balance(sender)==start_s-11 and balance(recipient)==start_r+11,'approval moved unexpected funds')
    status, history=api('GET',f'/admin/payments/{pid}/reviews',token=admin)
    expect(status==200 and len(history)==1 and history[0]['decision']=='APPROVE' and history[0]['outcome']=='COMPLETED',f'audit: {history}')
    print('PASS: user forbidden; competing approvals settle once and create one review.')
    rejected=transfer(sender,rid,1); expect(rejected['status']=='FLAGGED',f'not flagged: {rejected}')
    status, result=api('POST',f"/admin/payments/{rejected['id']}/review",{'decision':'REJECT','note':'test rejection'},admin)
    expect(status==200 and result['status']=='REJECTED',f'rejection: {result}')
    expect(balance(sender)==start_s-11 and balance(recipient)==start_r+11,'rejection moved funds')
    print('PASS: rejection records outcome without moving money.')
    too_large=transfer(sender,rid,500000); expect(too_large['status']=='FLAGGED',f'not flagged: {too_large}')
    status, result=api('POST',f"/admin/payments/{too_large['id']}/review",{'decision':'APPROVE','note':'insufficient test'},admin)
    expect(status==200 and result['status']=='DECLINED',f'insufficient balance: {result}')
    expect(balance(sender)==start_s-11 and balance(recipient)==start_r+11,'insufficient-funds review moved money')
    print('PASS: approval rechecks funds and declines an unaffordable payment.')
    print('Test accounts, payments, and review records remain in the demo database.')

if __name__ == '__main__':
    main()
