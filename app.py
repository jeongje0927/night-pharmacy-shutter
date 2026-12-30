#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""밤약국 셔터 — 로컬 서버(정적 dist/ + /api/refresh).

    python3 app.py            # http://127.0.0.1:8000

화면은 dist/ 정적 파일만 읽는다(키 없이 열림). /api/refresh 는 GenRank.com /runs 를
3초 안에 확인해 최신 측정 주를 알려 주고, 상태별 안내 문구를 돌려준다.
환경변수:
  GENRANK_API_KEY   (선택) 없으면 state=denied 안내
  GENRANK_API_BASE  (기본 https://www.genrank.com/api/v2)
  NP_FORCE_STATE    (테스트용) ok|slow|empty|denied|error|new_week
"""
from __future__ import annotations
import json
import os
import time
from datetime import datetime, timezone, timedelta

from flask import Flask, jsonify, request, send_from_directory

ROOT = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(ROOT, "dist")
SNAP = os.path.join(ROOT, "data", "snapshot.json")
KST = timezone(timedelta(hours=9))
BASE = os.environ.get("GENRANK_API_BASE", "https://www.genrank.com/api/v2").rstrip("/")

app = Flask(__name__, static_folder=None)


def snapshot_week():
    try:
        with open(SNAP, encoding="utf-8") as f:
            return json.load(f).get("week", {})
    except Exception:
        return {}


def _latest_completed(runs_doc):
    best = None
    for r in runs_doc.get("runs") or []:
        if r.get("scope") == "national" and r.get("language") == "ko" and r.get("status") == "completed" and r.get("week_start"):
            k = (r["week_start"], r.get("completed_at") or "")
            if best is None or k > best[0]:
                best = (k, r)
    return best[1]["week_start"] if best else None


def _json(state, message, **extra):
    body = {"state": state, "message": message, "snapshot_week": snapshot_week().get("start"), "checked_at": datetime.now(KST).isoformat(timespec="seconds")}
    body.update(extra)
    return jsonify(body)


@app.post("/api/refresh")
def api_refresh():
    forced = (os.environ.get("NP_FORCE_STATE") or "").strip()
    if forced:
        msgs = {
            "ok": "최신 완료 주가 화면 스냅샷과 같습니다.",
            "new_week": "새 측정 주가 완료되었습니다.",
            "slow": "GenRank.com 응답이 3초를 넘었습니다.",
            "empty": "최신 주에 완료된 질문 결과가 없습니다.",
            "denied": "GenRank.com이 API 키를 거부했습니다(HTTP 401).",
            "error": "GenRank.com API 오류가 났습니다.",
        }
        return _json(forced, msgs.get(forced, "상태 확인"), forced=True)

    key = (os.environ.get("GENRANK_API_KEY") or "").strip()
    if not key:
        return _json("denied", "서버에 GENRANK_API_KEY 환경변수가 없습니다. 서버 환경변수에 키를 넣고 다시 시작하세요.")
    import requests
    t0 = time.time()
    try:
        r = requests.get(f"{BASE}/runs", params={"language": "ko", "weeks": 8}, timeout=3.0,
                         headers={"Accept": "application/json", "Authorization": f"Bearer {key}",
                                  "User-Agent": "night-pharmacy-shutter/1.0 (refresh check)"})
    except requests.exceptions.Timeout:
        return _json("slow", "GenRank.com 응답이 3초를 넘었습니다. 화면은 저장된 스냅샷을 그대로 보여 줍니다.")
    except requests.RequestException as exc:
        return _json("error", f"GenRank.com에 연결하지 못했습니다 ({type(exc).__name__}). 화면은 저장된 스냅샷으로 열립니다.")
    elapsed = round(time.time() - t0, 2)
    if r.status_code in (401, 403):
        return _json("denied", f"GenRank.com이 API 키를 거부했습니다(HTTP {r.status_code}). 서버 환경변수 GENRANK_API_KEY를 확인하세요.", elapsed=elapsed)
    if r.status_code == 429:
        return _json("error", "GenRank.com 호출 한도(HTTP 429)에 걸렸습니다. 잠시 뒤 재시도하세요.", elapsed=elapsed)
    if r.status_code != 200:
        return _json("error", f"GenRank.com API 오류(HTTP {r.status_code}). 화면은 저장된 스냅샷으로 열립니다.", elapsed=elapsed)
    try:
        doc = r.json()
    except ValueError:
        return _json("error", "GenRank.com 응답을 해석하지 못했습니다.", elapsed=elapsed)
    week = _latest_completed(doc)
    if not week:
        return _json("empty", "/runs 응답에 완료된 한국 측정 주가 없습니다.", elapsed=elapsed)
    snap_week = snapshot_week().get("start")
    if snap_week and week > snap_week:
        return _json("new_week", f"새 측정 주 {week}가 완료되었습니다. 주간 갱신(tools/weekly_refresh.py)을 돌리세요.", week=week, elapsed=elapsed)
    if elapsed >= 3.0:
        return _json("slow", "응답이 3초를 넘었습니다. 화면은 저장된 스냅샷을 그대로 보여 줍니다.", week=week, elapsed=elapsed)
    return _json("ok", f"최신 완료 주 {week} — 화면 스냅샷({snap_week})과 같습니다.", week=week, elapsed=elapsed)


@app.get("/api/status")
def api_status():
    wk = snapshot_week()
    return jsonify({"ok": True, "snapshot_week": wk.get("start"), "week": wk})


@app.get("/")
def index():
    return send_from_directory(DIST, "index.html")


@app.get("/<path:path>")
def static_files(path):
    safe = os.path.normpath(path).replace("\\", "/")
    if safe.startswith("..") or safe.startswith("/"):
        return _not_found()
    full = os.path.join(DIST, safe)
    if os.path.isdir(full):
        if not path.endswith("/"):
            from flask import redirect
            return redirect("/" + path + "/")
        safe = os.path.join(safe, "index.html")
        full = os.path.join(DIST, safe)
    if os.path.isfile(full):
        return send_from_directory(DIST, safe)
    return _not_found()


def _not_found():
    p = os.path.join(DIST, "404.html")
    if os.path.exists(p):
        return open(p, encoding="utf-8").read(), 404
    return "404", 404


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    app.run(host="127.0.0.1", port=port, debug=False)
