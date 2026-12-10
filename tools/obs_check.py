import sys,os,json,urllib.request,gzip,base64
sys.path.insert(0,os.path.join('src','7.3.92'))
from running.client import RunningClient
from running.config import URL_OBS_TEMPORARY_URL, OBS_BUCKET_NAME
s=json.load(open('.session.json',encoding='utf-8-sig'))
c=RunningClient(uid=s['uid'],token=s['token'],unid=s['unid'])
import sys as _s
key = _s.argv[1] if len(_s.argv) > 1 else 'run_data/2026112118/00000000-0000-4000-8000-000000000002.json'
r=c.execute_request('POST',URL_OBS_TEMPORARY_URL,body_plain={'bucketName':OBS_BUCKET_NAME,'objectKey':key,'method':'Get','contentType':'text/plain'})
d=r.get('data'); d=json.loads(d) if isinstance(d,str) else d
req=urllib.request.Request(d['signedUrl'],headers=d.get('actualSignedRequestHeaders') or {})
with urllib.request.urlopen(req,timeout=25) as resp: raw=resp.read()
rd = json.loads(gzip.decompress(base64.b64decode(json.loads(raw)['run_data'])))
if isinstance(rd, dict):
    loc = json.loads(rd.get('allLocJson') or '[]')
    print('外层键:', sorted(rd.keys()), '| 点数:', len(loc))
else:
    loc = rd
p0, p1 = loc[0], loc[-1]
print('起点 %.6f,%.6f (%s)' % (p0.get('gLat', p0.get('lat')), p0.get('gLng', p0.get('lng')), p0.get('gainTime')))
print('终点 %.6f,%.6f (%s)' % (p1.get('gLat', p1.get('lat')), p1.get('gLng', p1.get('lng')), p1.get('gainTime')))
print('累计距离 %.1f m / 累计时间 %s s' % (p1.get('totalDis', 0), p1.get('totalTime')))
print('type 分布:', {t: sum(1 for q in loc if q.get('type') == t) for t in sorted({q.get('type') for q in loc})})
print('OBS 外层键:', sorted(json.loads(raw).keys()))
