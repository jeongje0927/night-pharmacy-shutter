#!/usr/bin/env python3
import json, os, sys, time
from datetime import datetime, timezone, timedelta
import requests
BASE="https://www.genrank.com/api/v2"
KST=timezone(timedelta(hours=9))
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEEK="2026-12-27"
OUT=os.path.join(ROOT,"data","raw",WEEK)
key=(os.environ.get("GENRANK_API_KEY") or "").strip()
s=requests.Session(); s.headers.update({"Accept":"application/json","User-Agent":"night-pharmacy-shutter/0.1 (GenRank API v2 probe)"})
def g(path, params=None):
    for a in range(4):
        r=s.get(f"{BASE}/{path}", params=params, timeout=40, headers={"Authorization":f"Bearer {key}"})
        if r.status_code==200:
            time.sleep(2.2); return r.json()
        print(" ", r.status_code, path, r.text[:200]); time.sleep(8)
    return None
def dump(p,o):
    os.makedirs(os.path.dirname(p),exist_ok=True); json.dump(o,open(p,"w",encoding="utf-8"),ensure_ascii=False)

# 1) rankings + matrix for key categories
for cat in ["products-health-otc","products-health-vitamins","products-health-hangover","services-retail-convenience","services-retail-drugstores","products-health","services-health-primary-care","services-health-pediatrics","software-health-telemedicine"]:
    rk=g(f"/categories/{cat}/rankings",{"language":"ko","limit":30})
    if rk: dump(os.path.join(OUT,"rankings",f"{cat}.json"),rk)
    mx=g(f"/categories/{cat}/matrix",{"language":"ko","limit":10})
    if mx: dump(os.path.join(OUT,"matrix",f"{cat}.json"),mx)

# 2) active slugs from saved questions
slugs=[]
for fn in os.listdir(os.path.join(OUT,"questions")):
    d=json.load(open(os.path.join(OUT,"questions",fn),encoding="utf-8"))
    for q in d.get("questions") or []:
        if q.get("status")=="active":
            slugs.append(q["slug"])
slugs=sorted(set(slugs))
print("active slugs", len(slugs))
allres=[]
for i in range(0,len(slugs),40):
    chunk=slugs[i:i+40]
    res=g("/questions/results",{"slugs":",".join(chunk),"language":"ko"})
    dump(os.path.join(OUT,f"results_bulk_{i//40+1}.json"),res)
    allres.extend(res.get("results") or [])
print("results fetched", len(allres))
dump(os.path.join(OUT,"results_all.json"),{"meta":{"week_start":WEEK,"source":"GET /api/v2/questions/results?slugs=..."},"results":allres})
