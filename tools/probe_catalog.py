#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""밤약국 셔터 — 1단계 실측: GenRank API v2 카탈로그에서 약국·상비약·건강·편의점 관련 카테고리/질문 실측.
키는 환경변수 GENRANK_API_KEY 로만 읽는다(출력·저장 금지).
"""
from __future__ import annotations
import json, os, sys, time
from datetime import datetime, timezone, timedelta
import requests

BASE = os.environ.get("GENRANK_API_BASE", "https://www.genrank.com/api/v2").rstrip("/")
KST = timezone(timedelta(hours=9))
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "raw")
PACE = 2.2

class Fx:
    def __init__(self):
        self.key = (os.environ.get("GENRANK_API_KEY") or "").strip()
        if not self.key:
            raise SystemExit("GENRANK_API_KEY 환경변수가 없습니다")
        self.s = requests.Session()
        self.s.headers.update({"Accept": "application/json", "User-Agent": "night-pharmacy-shutter/0.1 (GenRank API v2 probe)"})
        self.calls = 0
    def get(self, path, params=None):
        url = f"{BASE}/{path.lstrip('/')}"
        for attempt in range(4):
            r = self.s.get(url, params=params, timeout=40, headers={"Authorization": f"Bearer {self.key}"})
            self.calls += 1
            if r.status_code == 200:
                data = r.json()
                q = {k.lower(): v for k, v in r.headers.items() if k.lower().startswith(("x-quota", "x-ratelimit"))}
                time.sleep(PACE)
                return data, q
            if r.status_code == 429 or r.status_code >= 500:
                ra = r.headers.get("Retry-After")
                wait = float(ra) if ra and ra.isdigit() else 8
                print(f"  {r.status_code} {path} wait {wait}s", flush=True)
                time.sleep(wait); continue
            raise RuntimeError(f"HTTP {r.status_code} @ {path}: {r.text[:300]}")
        raise RuntimeError("retries exhausted")

def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(obj, open(path, "w", encoding="utf-8"), ensure_ascii=False)

def main():
    fx = Fx()
    runs, q = fx.get("/runs", {"language": "ko", "weeks": 8})
    print("runs quota", q)
    best = None
    for r in runs.get("runs") or []:
        if r.get("scope") == "national" and r.get("language") == "ko" and r.get("status") == "completed" and r.get("week_start"):
            k = (r["week_start"], r.get("completed_at") or "")
            if best is None or k > best[0]: best = (k, r)
    week = best[1]["week_start"] if best else "unknown"
    ver = (runs.get("meta") or {}).get("methodology_version")
    print("latest week", week, "ver", ver)
    out = os.path.join(OUT, week)
    dump(os.path.join(out, "runs.json"), runs)
    methodology, _ = fx.get("/methodology", {"language": "ko"}); dump(os.path.join(out, "methodology.json"), methodology)
    models, _ = fx.get("/models", {"language": "ko"}); dump(os.path.join(out, "models.json"), models)
    categories, _ = fx.get("/categories", {"language": "ko"}); dump(os.path.join(out, "categories.json"), categories)
    print("categories total", categories.get("total"), "len", len(categories.get("categories") or []))
    # regions?
    try:
        regions, _ = fx.get("/regions", {"language": "ko"}); dump(os.path.join(out, "regions.json"), regions)
        print("regions ok:", list(regions.keys())[:5], "n=", len(regions.get("regions") or []))
    except Exception as e:
        print("regions failed:", e)
    dump(os.path.join(out, "_probe_meta.json"), {"week": week, "ver": ver, "calls": fx.calls, "at": datetime.now(KST).isoformat(timespec="seconds")})
    # keyword scan
    kws = ["약국","약","감기","해열","진통","소화","영양","건강","편의점","응급","병원","의료","질병","증상","두통","비타민","유산균","마스크","체온","상처","소독","붕대","연고","숙취","진료"]
    print("\n=== keyword-matched categories ===")
    for c in categories.get("categories") or []:
        s = " ".join(str(c.get(k) or "") for k in ("name_ko","name_en","key"))
        if any(k in s for k in kws):
            print(f"L{c.get('level')} {c.get('key'):<46} {str(c.get('name_ko')):<22} q={c.get('questions'):>4} brands={c.get('brands'):>5} parent={c.get('parent_key')}")
    print("\n=== pharmacy-named check ===")
    for c in categories.get("categories") or []:
        s = " ".join(str(c.get(k) or "") for k in ("name_ko","name_en","key")).lower()
        if any(k in s for k in ("pharm","약국","drug store","drugstore","chemist")):
            print("  ", c.get("level"), c.get("key"), c.get("name_ko"), c.get("questions"))

if __name__ == "__main__":
    main()
