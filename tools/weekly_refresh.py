#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""밤약국 셔터 — 주간 자동 갱신 스크립트.

    GENRANK_API_KEY="$GENRANK_API_KEY" python3 tools/weekly_refresh.py
    python3 tools/weekly_refresh.py --check-only      # 확인만 (API 호출 1회)

하는 일:
 1) GET /api/v2/runs?language=ko&weeks=8 로 최신 완료 측정 주를 확인
 2) data/snapshot.json 의 주와 같으면 아무것도 바꾸지 않고 끝냄
 3) 새 주면 tools/fetch_snapshot.py → tools/build_snapshot.py → site_build.py → tools/make_og.py
 4) 결과/상태를 data/refresh_status.json 에 기록 (키 값은 절대 기록하지 않음)

종료 코드: 0 최신/갱신 완료 · 2 권한 거부 · 3 지연 · 4 호출 한도 · 5 빈 결과 · 1 기타 오류
"""
from __future__ import annotations
import argparse, json, os, subprocess, sys, time
from datetime import datetime, timezone, timedelta

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SNAP = os.path.join(ROOT, "data", "snapshot.json")
STATUS = os.environ.get("NP_STATUS_PATH") or os.path.join(ROOT, "data", "refresh_status.json")
BASE = os.environ.get("GENRANK_API_BASE", "https://www.genrank.com/api/v2").rstrip("/")
KST = timezone(timedelta(hours=9))
TIMEOUT = float(os.environ.get("GENRANK_TIMEOUT", "15"))


def write_status(state, message, **extra):
    doc = {"state": state, "message": message, "checked_at": datetime.now(KST).isoformat(timespec="seconds")}
    doc.update(extra)
    os.makedirs(os.path.dirname(STATUS), exist_ok=True)
    json.dump(doc, open(STATUS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return doc


def snapshot_week():
    try:
        return json.load(open(SNAP, encoding="utf-8"))["week"]["start"]
    except Exception:
        return None


def latest_completed(runs_doc):
    best = None
    for r in runs_doc.get("runs") or []:
        if r.get("scope") == "national" and r.get("language") == "ko" and r.get("status") == "completed" and r.get("week_start"):
            k = (r["week_start"], r.get("completed_at") or "")
            if best is None or k > best[0]:
                best = (k, r)
    return best[1]["week_start"] if best else None


def run_step(args, label):
    print(f"→ {label}: {' '.join(args[1:])}", flush=True)
    r = subprocess.run(args, cwd=ROOT)
    if r.returncode != 0:
        raise RuntimeError(f"{label} 실패 (exit {r.returncode})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--force", action="store_true", help="같은 주여도 정적 페이지 재생성")
    args = ap.parse_args()

    key = (os.environ.get("GENRANK_API_KEY") or "").strip()
    if not key:
        msg = "GENRANK_API_KEY 환경변수가 없습니다. 서버/로컬 환경변수에 키를 넣어 주세요."
        write_status("denied", msg); print(msg, file=sys.stderr); return 2
    t0 = time.time()
    try:
        r = requests.get(f"{BASE}/runs", params={"language": "ko", "weeks": 8}, timeout=TIMEOUT,
                         headers={"Accept": "application/json", "Authorization": f"Bearer {key}",
                                  "User-Agent": "night-pharmacy-shutter/1.0 (weekly refresh)"})
    except requests.exceptions.Timeout:
        msg = f"GenRank.com 응답이 {TIMEOUT:.0f}초를 넘었습니다. 저장된 스냅샷은 그대로입니다."
        write_status("slow", msg); print(msg, file=sys.stderr); return 3
    except requests.RequestException as exc:
        msg = f"GenRank.com에 연결하지 못했습니다 ({type(exc).__name__}). 저장된 스냅샷은 그대로입니다."
        write_status("error", msg); print(msg, file=sys.stderr); return 1
    elapsed = round(time.time() - t0, 2)
    if r.status_code in (401, 403):
        msg = f"GenRank.com이 API 키를 거부했습니다(HTTP {r.status_code}). GENRANK_API_KEY를 확인하세요."
        write_status("denied", msg); print(msg, file=sys.stderr); return 2
    if r.status_code == 429:
        msg = "GenRank.com 호출 한도(HTTP 429)에 걸렸습니다. 잠시 뒤 다시 실행하세요."
        write_status("error", msg); print(msg, file=sys.stderr); return 4
    if r.status_code != 200:
        msg = f"GenRank.com API 오류(HTTP {r.status_code}). 저장된 스냅샷은 그대로입니다."
        write_status("error", msg); print(msg, file=sys.stderr); return 1
    week = latest_completed(r.json())
    if not week:
        msg = "/runs 응답에 완료된 한국 측정 주가 없습니다(빈 결과)."
        write_status("empty", msg); print(msg, file=sys.stderr); return 5
    snap_week = snapshot_week()
    print(f"최신 완료 주 {week} · 스냅샷 주 {snap_week} · {elapsed}s")

    if week <= (snap_week or "") and not args.force:
        msg = f"최신 완료 주 {week} — 스냅샷과 같아 변경 없음."
        write_status("ok", msg, week=week, snapshot_week=snap_week, elapsed=elapsed)
        print(msg); return 0
    if args.check_only:
        msg = f"새 측정 주 {week}가 완료되었습니다(스냅샷 {snap_week})."
        write_status("new_week", msg, week=week, snapshot_week=snap_week, elapsed=elapsed)
        print(msg); return 0

    try:
        run_step([sys.executable, os.path.join("tools", "fetch_snapshot.py"), "--week", week], "GenRank 원자료 수집")
        run_step([sys.executable, os.path.join("tools", "build_snapshot.py")], "스냅샷 정규화")
        run_step([sys.executable, os.path.join("site_build.py")], "정적 페이지 생성")
        run_step([sys.executable, os.path.join("tools", "make_og.py")], "OG 이미지 생성")
    except Exception as exc:
        msg = f"갱신 중 오류: {exc}"
        write_status("error", msg); print(msg, file=sys.stderr); return 1
    msg = f"측정 주 {week}로 갱신 완료."
    write_status("ok", msg, week=week, snapshot_week=snap_week, elapsed=elapsed)
    print(msg); return 0


if __name__ == "__main__":
    sys.exit(main())
