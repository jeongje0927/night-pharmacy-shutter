#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""밤약국 셔터 — GenRank.com API v2 주간 스냅샷 수집기.

키는 환경변수 GENRANK_API_KEY 로만 읽는다(출력·저장·로그 금지).
호출:
  /runs, /methodology, /models, /categories                        4회
  /categories/{key}/questions (14개 카테고리)                       14회
  /categories/{key}/rankings?limit=30 (9개 카테고리)                 9회
  /questions/results?slugs=… (활성 질문 40개씩 bulk, 질문당 1건)      3회 + 질문 수만큼 차감
분당 30회 한도를 지키려 호출 사이 2.2초 쉰다. 429면 Retry-After 만큼 기다려 최대 4번.

사용법:
    GENRANK_API_KEY="$GENRANK_API_KEY" python3 tools/fetch_snapshot.py
    python3 tools/fetch_snapshot.py --week 2026-12-27   # 특정 주(--force 로 다시 받기)
"""
from __future__ import annotations
import argparse, json, os, sys, time
from datetime import datetime, timezone, timedelta
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RAW_ROOT = os.path.join(ROOT, "data", "raw")
BASE = os.environ.get("GENRANK_API_BASE", "https://www.genrank.com/api/v2").rstrip("/")
PACE = float(os.environ.get("GENRANK_PACE", "2.2"))
KST = timezone(timedelta(hours=9))

QUESTION_CATS = [
    ("products-health-otc", 100),
    ("products-health-vitamins", 100),
    ("products-health-hangover", 100),
    ("products-health-monitors", 100),
    ("products-health", 200),
    ("services-retail-convenience", 100),
    ("services-retail-drugstores", 100),
    ("services-retail", 200),
    ("services-health-primary-care", 100),
    ("services-health-ent", 100),
    ("services-health-pediatrics", 100),
    ("software-health-telemedicine", 100),
    ("places-healthcare", 100),
    ("services-health", 200),
]
RANKING_CATS = [
    "products-health-otc", "products-health-vitamins", "products-health-hangover",
    "services-retail-convenience", "services-retail-drugstores", "services-health-primary-care",
    "services-health-pediatrics", "software-health-telemedicine", "products-health",
]


class Fetcher:
    def __init__(self):
        self.key = (os.environ.get("GENRANK_API_KEY") or "").strip()
        if not self.key:
            raise SystemExit("GENRANK_API_KEY 환경변수가 없습니다 (환경변수로만 전달하세요).")
        self.s = requests.Session()
        self.s.headers.update({"Accept": "application/json",
                               "User-Agent": "night-pharmacy-shutter/1.0 (GenRank API v2 snapshot)"})
        self.calls = 0
        self.quota = []

    def get(self, path, params=None):
        url = f"{BASE}/{path.lstrip('/')}"
        last = None
        for attempt in range(4):
            r = self.s.get(url, params=params, timeout=40, headers={"Authorization": f"Bearer {self.key}"})
            self.calls += 1
            q = {k.lower(): v for k, v in r.headers.items() if k.lower().startswith(("x-quota", "x-ratelimit", "retry-after"))}
            self.quota.append({"t": datetime.now(KST).isoformat(timespec="seconds"), "path": path, "status": r.status_code, **q})
            if r.status_code == 200:
                if PACE:
                    time.sleep(PACE)
                return r.json()
            last = r
            if r.status_code == 429 or r.status_code >= 500:
                ra = r.headers.get("Retry-After")
                wait = float(ra) if ra and ra.isdigit() else min(65, 5 * (attempt + 1) + 2)
                print(f"  {r.status_code} {path} — {wait:.0f}s 대기 후 재시도", flush=True)
                time.sleep(wait)
                continue
            break
        raise RuntimeError(f"API 오류 HTTP {getattr(last, 'status_code', '?')} @ {path}: {(last.text if last is not None else '')[:200]}")

    def quota_last(self):
        q = self.quota[-1] if self.quota else {}
        return {k.lower(): v for k, v in q.items() if k.lower().startswith("x-quota")}


def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(obj, open(path, "w", encoding="utf-8"), ensure_ascii=False)


def latest_completed_week(runs_doc):
    best = None
    for r in runs_doc.get("runs") or []:
        if r.get("scope") != "national" or r.get("language") != "ko":
            continue
        if r.get("status") != "completed" or not r.get("week_start"):
            continue
        k = (r["week_start"], r.get("completed_at") or "")
        if best is None or k > best[0]:
            best = (k, r)
    if not best:
        raise RuntimeError("/runs 에서 완료된 한국 national 측정 주를 찾지 못했습니다.")
    run = best[1]
    ver = run.get("methodology_version") or runs_doc.get("meta", {}).get("methodology_version") or ""
    return run["week_start"], ver


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", help="대상 측정 주(기본: /runs 최신 완료 주)")
    ap.add_argument("--force", action="store_true", help="같은 주 폴더가 있어도 다시 받기")
    args = ap.parse_args()

    fx = Fetcher()
    runs = fx.get("/runs", {"language": "ko", "weeks": 8})
    week, ver = latest_completed_week(runs)
    if args.week:
        week = args.week
    out = os.path.join(RAW_ROOT, week)
    if os.path.exists(os.path.join(out, "_complete.json")) and not args.force:
        print(f"이미 수집 완료: {out} (--force 로 다시 받기)")
        return
    print(f"1) 측정 주 {week} · 방법론 v{ver} — /methodology /models /categories", flush=True)
    methodology = fx.get("/methodology", {"language": "ko"})
    models = fx.get("/models", {"language": "ko"})
    categories = fx.get("/categories", {"language": "ko"})
    dump(os.path.join(out, "runs.json"), runs)
    dump(os.path.join(out, "methodology.json"), methodology)
    dump(os.path.join(out, "models.json"), models)
    dump(os.path.join(out, "categories.json"), categories)

    print(f"2) 질문 목록 {len(QUESTION_CATS)}개 카테고리", flush=True)
    active_slugs = []
    for key, lim in QUESTION_CATS:
        qs = fx.get(f"/categories/{key}/questions", {"language": "ko", "limit": lim})
        dump(os.path.join(out, "questions", f"{key}.json"), qs)
        n = sum(1 for q in (qs.get("questions") or []) if q.get("status") == "active")
        active_slugs += [q["slug"] for q in (qs.get("questions") or []) if q.get("status") == "active"]
        print(f"   {key}: 활성 {n}", flush=True)
    active_slugs = sorted(set(active_slugs))

    print(f"3) 카테고리 순위 {len(RANKING_CATS)}개 (limit=30)", flush=True)
    for key in RANKING_CATS:
        rk = fx.get(f"/categories/{key}/rankings", {"language": "ko", "limit": 30})
        dump(os.path.join(out, "rankings", f"{key}.json"), rk)

    print(f"4) 활성 질문 결과 {len(active_slugs)}개 (bulk 40개씩)", flush=True)
    allres = []
    for i in range(0, len(active_slugs), 40):
        chunk = active_slugs[i:i + 40]
        res = fx.get("/questions/results", {"slugs": ",".join(chunk), "language": "ko"})
        dump(os.path.join(out, f"results_bulk_{i // 40 + 1}.json"), res)
        allres.extend(res.get("results") or [])
    dump(os.path.join(out, "results_all.json"), {"meta": {"week_start": week, "source": "GET /api/v2/questions/results?slugs=... (활성 질문 일괄)"}, "results": allres})

    dump(os.path.join(out, "_complete.json"), {
        "week_start": week, "methodology_version": ver,
        "fetched_at": datetime.now(KST).isoformat(timespec="seconds"),
        "calls": fx.calls, "quota_last": fx.quota_last(),
        "questions_active": len(active_slugs), "results": len(allres),
    })
    dump(os.path.join(out, "_quota_log.json"), fx.quota)
    print(f"완료: {out} · 호출 {fx.calls}회 · 활성 질문 {len(active_slugs)} · 결과 {len(allres)} · 잔여 {fx.quota_last().get('x-quota-remaining', '?')}", flush=True)


if __name__ == "__main__":
    main()
