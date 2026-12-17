#!/usr/bin/env python3
"""Exercise detailed CSV export against the running demo."""
import csv
import io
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
    req = urllib.request.Request(BASE + '/api' + path,
        None if data is None else json.dumps(data).encode(), headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            body = response.read().decode('utf-8')
            return response.status, body if path.endswith('.csv') else json.loads(body)
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode(errors='replace')


def require(condition, message):
    if not condition: raise RuntimeError(message)


def user():
    credentials = {'email':f'csv-{uuid.uuid4()}@example.com', 'password':'test-password-123'}
    status, account = api('POST','/register',credentials); require(status==200, f'register: {account}')
    status, session = api('POST','/login',credentials); require(status==200, f'login: {session}')
    return session['token'], account['accountId']


def main():
    status, session = api('POST','/login',{'email':ADMIN_EMAIL,'password':ADMIN_PASSWORD})
    require(status==200 and session.get('role')=='ADMIN', 'Admin login failed; set ADMIN_EMAIL and ADMIN_PASSWORD if customized')
    admin = session['token']; sender, sender_id = user(); _, recipient_id = user()
    status, _ = api('GET','/admin/report-detailed.csv'); require(status==401, f'Expected unauthenticated 401, got {status}')
    status, _ = api('GET','/admin/report-detailed.csv',token=sender); require(status==403, f'Expected user 403, got {status}')
    status, payment = api('POST','/payments',{'recipientAccountId':recipient_id,'amountCents':500000},sender,str(uuid.uuid4()))
    require(status==200, f'payment request: {payment}'); pid = payment['id']
    deadline = time.monotonic()+60
    while time.monotonic()<deadline:
        status, rows = api('GET','/payments',token=sender); require(status==200, 'Could not load payment history')
        payment = next((row for row in rows if row['id']==pid),None)
        if payment and payment['status']!='PENDING': break
        time.sleep(1)
    else: raise RuntimeError('Payment did not finish in 60 seconds')
    require(payment['status']=='FLAGGED' and payment['reason']=='Amount rule', f'Unexpected payment: {payment}')
    note = '=1+1, "review"'
    status, review = api('POST',f'/admin/payments/{pid}/review',{'decision':'REJECT','note':note},admin)
    require(status==200 and review['status']=='REJECTED', f'Review failed: {review}')
    status, text = api('GET','/admin/report-detailed.csv',token=admin); require(status==200, f'Export failed: {text}')
    entries = list(csv.DictReader(io.StringIO(text, newline='')))
    item = next((row for row in entries if row['payment_id']==pid), None)
    require(item is not None, 'Reviewed payment not found in CSV')
    expected = {'sender_account_id':sender_id, 'recipient_account_id':recipient_id, 'amount_paise':'500000',
                'status':'REJECTED', 'original_fraud_reason':'Amount rule', 'current_reason':'Rejected by admin',
                'review_decision':'REJECT', 'review_outcome':'REJECTED', 'review_note':"'"+note}
    for key, value in expected.items(): require(item.get(key)==value, f'{key}: expected {value!r}, got {item.get(key)!r}')
    require(item.get('reviewer_email')==ADMIN_EMAIL.lower(), 'Reviewer email missing or incorrect')
    require(item.get('created_at') and item.get('reviewed_at'), 'Missing timestamps')
    print('PASS: report access restricted to administrators.')
    print('PASS: CSV preserves review details, quotes and spreadsheet-safe note.')
    print('Test accounts, payment and review remain in the demo database.')


if __name__ == '__main__':
    main()
