#!/usr/bin/env python3
"""Generate unique async payment requests. Set TOKEN and RECIPIENT in the environment."""
import concurrent.futures, json, os, statistics, time, urllib.request, urllib.error, uuid
url=os.environ.get('URL','http://localhost:8080')
token=os.environ['TOKEN']; recipient=os.environ['RECIPIENT']
n=int(os.environ.get('N','100')); workers=int(os.environ.get('WORKERS','10'))
def one(_):
    payload=json.dumps({'recipientAccountId':recipient,'amountCents':1}).encode()
    req=urllib.request.Request(url+'/api/payments',payload,{'Content-Type':'application/json','Authorization':'Bearer '+token,'Idempotency-Key':str(uuid.uuid4())})
    start=time.perf_counter()
    try:
        with urllib.request.urlopen(req,timeout=30) as r: code=r.status
    except urllib.error.HTTPError as e: code=e.code
    except Exception: code=0
    return (time.perf_counter()-start)*1000,code
start=time.perf_counter()
with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool: results=list(pool.map(one,range(n)))
elapsed=time.perf_counter()-start
latencies=sorted(x[0] for x in results)
print(json.dumps({'requests':n,'seconds':round(elapsed,3),'requests_per_second':round(n/elapsed,2),'p50_ms':round(statistics.median(latencies),2),'p95_ms':round(latencies[min(n-1,int(n*.95))],2),'responses':{str(code):sum(1 for _,c in results if c==code) for code in set(c for _,c in results)}},indent=2))
print('Measures request acceptance, not completed settlement; inspect payment statuses separately.')
