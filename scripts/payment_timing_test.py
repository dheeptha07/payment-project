#!/usr/bin/env python3
"""Check admin timing access and completed-payment metrics on the demo stack."""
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
    headers = {'Content-Type':'application/json'}
    if token: headers['Authorization'] = 'Bearer '+token
    if key: headers['Idempotency-Key'] = key
    request = urllib.request.Request(BASE+'/api'+path,
        data=None if data is None else json.dumps(data).encode(), headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode(errors='replace')


def require(condition, message):
    if not condition: raise RuntimeError(message)


def user():
    credentials = {'email':f'timing-{uuid.uuid4()}@example.com', 'password':'test-password-123'}
    status, account = api('POST','/register',credentials); require(status==200, f'register: {account}')
    status, session = api('POST','/login',credentials); require(status==200, f'login: {session}')
    return session['token'], account['accountId']


def pay(sender, recipient, amount):
    status, result = api('POST','/payments',{'recipientAccountId':recipient,'amountCents':amount}, sender, str(uuid.uuid4()))
    require(status==200, f'create: {result}'); pid=result['id']; deadline=time.monotonic()+60
    while time.monotonic()<deadline:
        status, rows=api('GET','/payments',token=sender); require(status==200, 'History unavailable')
        match=next((p for p in rows if p['id']==pid),None)
        if match and match['status']!='PENDING': return match
        time.sleep(1)
    raise RuntimeError(f'Payment {pid} did not finish in 60 seconds')


def metrics(admin):
    status, data=api('GET','/admin/payment-timing',token=admin)
    require(status==200, f'Timing request failed ({status}): {data}')
    require('sample_count' in data and all(k in data for k in ('mean_ms','p50_ms','p95_ms')), f'Unexpected response: {data}')
    return data


def main():
    status, session=api('POST','/login',{'email':ADMIN_EMAIL,'password':ADMIN_PASSWORD})
    require(status==200 and session.get('role')=='ADMIN','Admin login failed; set ADMIN_EMAIL/ADMIN_PASSWORD if customized')
    admin=session['token']; sender,_=user(); _,recipient=user()
    status,_=api('GET','/admin/payment-timing'); require(status==401, f'Expected unauthenticated 401, got {status}')
    status,_=api('GET','/admin/payment-timing',token=sender); require(status==403, f'Expected user 403, got {status}')
    before=metrics(admin)
    payment=pay(sender,recipient,100)
    require(payment['status']=='COMPLETED',f'Expected a completed payment: {payment}')
    after=metrics(admin)
    require(int(after['sample_count'])>=int(before['sample_count'])+1, f'Completed payment not included: {before}, {after}')
    p50=float(after['p50_ms']); p95=float(after['p95_ms']); mean=float(after['mean_ms'])
    require(0 <= p50 <= p95 and mean >= 0, f'Unexpected timing values: {after}')
    flagged=pay(sender,recipient,500000)
    require(flagged['status']=='FLAGGED',f'Expected amount rule: {flagged}')
    after_flag=metrics(admin)
    require(int(after_flag['sample_count'])==int(after['sample_count']), f'Flagged payment unexpectedly counted (or other payments changed): {after}, {after_flag}')
    print('PASS: timing metrics require admin access.')
    print('PASS: completed payment included; flagged payment excluded.')
    print(f"Sample count: {after_flag['sample_count']} | p50: {p50:.0f} ms | p95: {p95:.0f} ms")
    print('Test accounts and payments remain in the demo database.')

if __name__ == '__main__':
    main()
