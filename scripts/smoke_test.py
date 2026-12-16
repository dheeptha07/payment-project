#!/usr/bin/env python3
"""Run against an isolated demo instance. Creates users and moves demo balances."""
import concurrent.futures, json, os, time, urllib.request, urllib.error, uuid
base = os.environ.get('URL', 'http://localhost:8080')
def call(method, path, payload=None, token=None, key=None):
    headers = {'Content-Type': 'application/json'}
    if token: headers['Authorization'] = 'Bearer ' + token
    if key: headers['Idempotency-Key'] = key
    req = urllib.request.Request(base+'/api'+path, None if payload is None else json.dumps(payload).encode(), headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as response: return response.status, json.load(response)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
def user():
    email = str(uuid.uuid4())+'@example.com'; password='test-password-123'
    status, result=call('POST','/register',{'email':email,'password':password}); assert status == 200, result
    account=result['accountId']
    status, result=call('POST','/login',{'email':email,'password':password}); assert status == 200, result
    return result['token'], account
def payment(token, recipient, amount, key):
    return call('POST','/payments',{'recipientAccountId':recipient,'amountCents':amount}, token, key)
def wait_final(token, ids):
    for _ in range(60):
        status, history=call('GET','/payments',token=token); assert status==200, history
        found={r['id']:r for r in history if r['id'] in ids}
        if len(found)==len(ids) and all(r['status']!='PENDING' for r in found.values()): return found
        time.sleep(1)
    raise AssertionError('Payments did not reach a final state in 60 seconds; inspect services and DLT')
sender,_=user(); recipient1, account1=user(); recipient2, account2=user()
status, before=call('GET','/account',token=sender); assert status==200
balance=before['balance_cents']; assert balance>=2, 'Set demo starting balance >= 2'
amount=balance//2+1
# These values must remain below the demo fraud threshold.
assert amount<500000, 'Use a demo starting balance below 999998 cents'
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    futures=[pool.submit(payment,sender,account,amount,str(uuid.uuid4())) for account in [account1,account2]]
    results=[f.result() for f in futures]
assert all(s==200 for s,_ in results), results
ids=[x['id'] for _,x in results]; final=wait_final(sender,ids)
assert sorted(r['status'] for r in final.values())==['COMPLETED','DECLINED'], final
_,after=call('GET','/account',token=sender); assert after['balance_cents']==balance-amount, after
print('PASS: simultaneous withdrawals cannot overspend')
key=str(uuid.uuid4()); first=payment(sender,account1,1,key); second=payment(sender,account1,1,key)
assert first[0]==second[0]==200 and first[1]['id']==second[1]['id'], (first,second)
assert payment(sender,account2,1,key)[0]==409
result=wait_final(sender,[first[1]['id']]); assert result[first[1]['id']]['status']=='COMPLETED',result
_,after_retry=call('GET','/account',token=sender); assert after_retry['balance_cents']==balance-amount-1,after_retry
print('PASS: duplicate request debits once; changed payload conflicts')
print('Created test accounts are retained in the demo database.')
