"""Record real street-fitting evidence via the running map API; never fake results."""
import argparse
import json
import math
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url',default='http://127.0.0.1:8002')
    parser.add_argument('--output',type=Path,default=Path('evaluation/map/live-results.json'))
    args=parser.parse_args()
    try:
        with urllib.request.urlopen(args.url+'/config',timeout=5) as response:
            if not json.load(response)['routing_ready']:
                parser.error('ORS_API_KEY is not configured on the map server. No live tests were run.')
    except (urllib.error.URLError,TimeoutError):
        parser.error('Cannot reach the local map API. Start it on port 8002 first.')
    cases=[('grid', 'Barcelona Eixample', [2.1624,41.3912]),
           ('irregular','Edinburgh Old Town',[-3.191,55.951]),
           ('barrier','London Thames',[-.116,51.506])]
    star=[[math.cos((90+i*36)*math.pi/180)*(1 if i%2==0 else .42),math.sin((90+i*36)*math.pi/180)*(1 if i%2==0 else .42)] for i in range(10)]
    records=[]
    for kind,name,center in cases:
        for mode in ('walking','bicycle'):
            payload={'points':star,'center':center,'size_m':1500,'rotation_deg':0,'mode':mode,'tolerance_m':150}
            request=urllib.request.Request(args.url+'/fit-route',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
            started=time.monotonic()
            try:
                with urllib.request.urlopen(request,timeout=90) as response:
                    result=json.load(response)
                record={'case':kind,'location':name,'request':payload,'status':'success','result':result}
                print(kind,mode,result['fit'],flush=True)
            except urllib.error.HTTPError as exc:
                record={'case':kind,'location':name,'request':payload,'status':'error','http_status':exc.code,'error':json.loads(exc.read())}
                print(kind,mode,'ERROR',exc.code,flush=True)
            except (urllib.error.URLError,TimeoutError) as exc:
                record={'case':kind,'location':name,'request':payload,'status':'error','error':type(exc).__name__}
            record['elapsed_s']=round(time.monotonic()-started,3)
            records.append(record)
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(json.dumps({'measured':'local map API + hosted ORS; no cloud performance claims','results':records},indent=2))
    return 0 if all(r['status']=='success' for r in records) else 1


if __name__=='__main__':
    sys.exit(main())
