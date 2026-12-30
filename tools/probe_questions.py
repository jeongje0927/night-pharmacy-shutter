#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""관련 카테고리 질문 원문 실측 (실제 활성 질문만)."""
from __future__ import annotations
import json, os, sys, time
from datetime import datetime, timezone, timedelta
import requests

BASE = os.environ.get("GENRANK_API_BASE", "https://www.genrank.com/api/v2").rstrip("/")
KST = timezone(timedelta(hours=9))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACE = 2.2
WEEK = sys.argv[1] if len(sys.argv) > 1 else "2026-12-27"
OUT = os.path.join(ROOT, "data", "raw", WEEK)

CATS = [
    ("products-health-otc", 100),
    ("products-health-vitamins", 100),
    ("products-health-hangover", 100),
    ("products-health-monitors", 100),
    ("products-health", 200),
    ("services-retail-convenience", 100),
    ("services-retail-drugstores", 100),
    ("services-retail", 200),
    ("services-health-primary-care", 100),
    ("services-health-urgent-care", 100),
    ("services-health-ent", 100),
    ("services-health-pediatrics", 100),
    ("software-health-telemedicine", 100),
    ("places-healthcare", 100),
    ("services-health", 300),
]

class Fx:
    def __init__(self):
        self.key = (os.environ.get("GENRANK_API_KEY") or "").strip()
        self.s = requests.Session()
        self.s.headers.update({"Accept": "application/json", "User-Agent": "night-pharmacy-shutter/0.1 (GenRank API v2 probe)"})
        self.calls = 0
    def get(self, path, params=None):
        url = f"{BASE}/{path.lstrip('/')}"
        for attempt in range(4):
            r = self.s.get(url, params=params, timeout=40, headers={"Authorization": f"Bearer {self.key}"})
            self.calls += 1
            if r.status_code == 200:
                time.sleep(PACE); return r.json()
            if r.status_code == 429 or r.status_code >= 500:
                ra = r.headers.get("Retry-After")
                time.sleep(float(ra) if ra and ra.isdigit() else 8); continue
            print("ERR", r.status_code, path, r.text[:200]); return None
        return None

def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(obj, open(path, "w", encoding="utf-8"), ensure_ascii=False)

fx = Fx()
total_active = 0
for key, lim in CATS:
    data = fx.get(f"/categories/{key}/questions", {"language": "ko", "limit": lim})
    if data is None: continue
    dump(os.path.join(OUT, "questions", f"{key}.json"), data)
    qs = data.get("questions") or []
    active = [q for q in qs if q.get("status") == "active"]
    total_active += len(active)
    print(f"\n### {key} — questions {len(qs)}, active {len(active)} (meta keys {list(data.keys())})")
    for q in qs:
        flag = q.get("status")
        print(f"  [{flag}] {q.get('slug')} :: {q.get('text') or q.get('question') or q.get('prompt') or ''}")
print("\nTOTAL active (incl. overlaps):", total_active, "calls:", fx.calls)
