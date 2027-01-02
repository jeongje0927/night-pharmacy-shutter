#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""밤약국 셔터 — 안정성 테스트 (빈 결과·지연·API 오류·권한 거부·새 주·정적 폴백).

    python3 tools/test_stability.py            # API/정적 테스트
    LD_LIBRARY_PATH=/workspace/.local/chrome-libs/usr/lib/x86_64-linux-gnu python3 tools/test_stability.py --ui
"""
from __future__ import annotations
import json, os, subprocess, sys, threading, time
from werkzeug.serving import make_server

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import app as appmod  # noqa: E402

results = []


def chk(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + ((" — " + detail) if detail else ""))


def main():
    snap = json.load(open(os.path.join(ROOT, "data", "snapshot.json"), encoding="utf-8"))
    chk("스냅샷 존재·측정 주", snap["week"]["start"] == "2026-12-27", snap["week"]["label"])
    chk("스냅샷 심야약국 259곳", snap["public"]["stats"]["n_pharmacies"] == 259)
    chk("스냅샷 gap 48답변", snap["genrank"]["gap"]["n_answers"] == 48)

    client = appmod.app.test_client()

    # 1) 상태별 /api/refresh (테스트용 강제 상태)
    for state in ["ok", "new_week", "slow", "empty", "denied", "error"]:
        os.environ["NP_FORCE_STATE"] = state
        r = client.post("/api/refresh")
        j = r.get_json()
        chk(f"강제 상태 {state} → state={j.get('state')}", r.status_code == 200 and j.get("state") == state and j.get("snapshot_week") == "2026-12-27")
    os.environ.pop("NP_FORCE_STATE", None)

    # 2) 키 없음 → denied
    old_key = os.environ.pop("GENRANK_API_KEY", None)
    r = client.post("/api/refresh"); j = r.get_json()
    chk("키 없음 → denied + 안내", j.get("state") == "denied" and "GENRANK_API_KEY" in j.get("message", ""), j.get("message", "")[:60])

    # 3) 연결 불가 → error (저장 스냅샷은 그대로)
    os.environ["GENRANK_API_KEY"] = "test-not-a-real-key"
    old_base = os.environ.get("GENRANK_API_BASE")
    os.environ["GENRANK_API_BASE"] = "http://127.0.0.1:9/api/v2"
    import importlib
    importlib.reload(appmod)
    client = appmod.app.test_client()
    r = client.post("/api/refresh"); j = r.get_json()
    chk("연결 불가 → error 안내", j.get("state") == "error" and "연결" in j.get("message", ""), j.get("message", "")[:60])
    chk("오류에도 스냅샷 주 유지", j.get("snapshot_week") == "2026-12-27")
    if old_base is None: os.environ.pop("GENRANK_API_BASE", None)
    else: os.environ["GENRANK_API_BASE"] = old_base
    if old_key is None: os.environ.pop("GENRANK_API_KEY", None)
    else: os.environ["GENRANK_API_KEY"] = old_key
    importlib.reload(appmod)
    client = appmod.app.test_client()

    # 4) /api/status · 404 · 정적
    r = client.get("/api/status"); chk("/api/status ok", r.status_code == 200 and r.get_json()["snapshot_week"] == "2026-12-27")
    r = client.get("/no-such-page"); chk("없는 페이지 404 + 안내 HTML", r.status_code == 404 and "찾는 페이지가 없습니다" in r.get_data(as_text=True))
    r = client.get("/"); chk("홈 200", r.status_code == 200)
    r = client.get("/ics/measure.ics"); chk("ics 200", r.status_code == 200)
    r = client.get("/og/home.png"); chk("og 200", r.status_code == 200)

    # 5) 스크립트 키 없음 처리 (상태 파일은 임시 경로로 기록해 저장소의 data/refresh_status.json 을 덮어쓰지 않는다)
    import tempfile
    _tmpdir = tempfile.mkdtemp(prefix="np_stab_")
    _status_tmp = os.path.join(_tmpdir, "refresh_status.json")
    env = dict(os.environ); env.pop("GENRANK_API_KEY", None); env["NP_STATUS_PATH"] = _status_tmp
    p = subprocess.run([sys.executable, os.path.join("tools", "weekly_refresh.py")], cwd=ROOT, env=env, capture_output=True, text=True)
    chk("weekly_refresh 키 없음 → exit 2", p.returncode == 2, (p.stderr or p.stdout).strip()[:60])
    p = subprocess.run([sys.executable, os.path.join("tools", "fetch_snapshot.py")], cwd=ROOT, env=env, capture_output=True, text=True)
    chk("fetch_snapshot 키 없음 → 안내 종료", p.returncode != 0 and "GENRANK_API_KEY" in (p.stdout + p.stderr))
    st = json.load(open(_status_tmp, encoding="utf-8"))
    chk("refresh_status 기록(denied)", st.get("state") == "denied")
    repo_st = json.load(open(os.path.join(ROOT, "data", "refresh_status.json"), encoding="utf-8"))
    chk("저장소 refresh_status.json 보존", repo_st.get("state") != "denied")

    # 6) UI 갱신 막대 (있으면)
    if "--ui" in sys.argv or os.environ.get("NP_UI_TEST") == "1":
        try:
            ui_test()
        except Exception as exc:
            chk("UI 갱신 막대 테스트", False, repr(exc))

    fails = sum(1 for _, ok, _ in results if not ok)
    print(f"\ntest_stability: {len(results)} cases · FAIL {fails}")
    return 1 if fails else 0


def ui_test():
    import asyncio
    from playwright.async_api import async_playwright
    srv = make_server("127.0.0.1", 8129, appmod.app)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    expect = {"ok": "최신 측정", "new_week": "새 측정 주", "slow": "응답 지연", "empty": "빈 결과", "denied": "권한 거부", "error": "API 오류"}

    async def run():
        async with async_playwright() as p:
            b = await p.chromium.launch()
            page = await (await b.new_context(viewport={"width": 390, "height": 844})).new_page()
            await page.goto("http://127.0.0.1:8129/how/", wait_until="networkidle")
            for state, needle in expect.items():
                os.environ["NP_FORCE_STATE"] = state
                await page.click("#refreshBtn")
                await page.wait_for_timeout(350)
                txt = await page.inner_text("#refreshMsg")
                chk(f"UI 갱신 막대 {state} → '{needle}'", needle in txt, txt[:70])
            os.environ.pop("NP_FORCE_STATE", None)
            # 재시도 버튼이 다시 활성화되는지
            disabled = await page.get_attribute("#refreshBtn", "disabled")
            chk("UI 재시도 버튼 재활성화", disabled is None)
            # 정적 상태 화면 데모 (?demo=) — 같은 안내 컴포넌트
            for demo, needle in (("empty", "빈 결과"), ("slow", "응답 지연"), ("error", "API 오류"), ("denied", "권한 거부")):
                await page.goto("http://127.0.0.1:8129/how/?demo=" + demo, wait_until="networkidle")
                txt = await page.inner_text("#refreshMsg")
                chk(f"UI 상태 데모 {demo} → '{needle}'", needle in txt and "상태 예시" in txt, txt[:60])
            # 빈 결과(0곳) 화면 — 문 연 약국이 없는 동네·시간
            await page.goto("http://127.0.0.1:8129/?r=%EA%B2%BD%EB%82%A8-%EC%A7%84%EC%A3%BC%EC%8B%9C&d=4&t=23:00&s=headache", wait_until="networkidle")
            etxt = await page.inner_text("#streetEmpty")
            chk("UI 빈 결과 0곳 안내", "0곳" in etxt and "문을 엽니다" in etxt, etxt[:60])
            await b.close()

    asyncio.run(run())
    srv.shutdown()


if __name__ == "__main__":
    sys.exit(main())
