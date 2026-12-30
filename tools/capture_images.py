#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""밤약국 셔터 — 실측 스크린샷 캡처 (390×844 모바일 · 1440×900 데스크톱).

    LD_LIBRARY_PATH=/workspace/.local/chrome-libs/usr/lib/x86_64-linux-gnu python3 tools/capture_images.py

- docs/images/ 에 저장 (README 용)
- CAPTURE_OUT_DIR 를 지정하면 그 폴더에도 주요 컷을 복사
"""
from __future__ import annotations
import asyncio, os, shutil, sys, threading
from werkzeug.serving import make_server
from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import app as appmod  # noqa: E402

PORT = 8124
BASE = f"http://127.0.0.1:{PORT}"
IMG = os.path.join(ROOT, "docs", "images")
DL = os.environ.get("CAPTURE_OUT_DIR", "").strip()


async def shot(page, path):
    await page.screenshot(path=path)


async def scroll_to(page, sel):
    await page.locator(sel).scroll_into_view_if_needed()
    await page.wait_for_timeout(450)


async def main():
    os.makedirs(IMG, exist_ok=True)
    if DL:
        os.makedirs(DL, exist_ok=True)
    srv = make_server("127.0.0.1", PORT, appmod.app)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    errs = []
    copies = []
    async with async_playwright() as p:
        b = await p.chromium.launch()

        # ---------- 390×844 ----------
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        page = await ctx.new_page()
        page.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))

        await page.goto(BASE + "/", wait_until="networkidle"); await page.wait_for_timeout(500)
        await shot(page, os.path.join(IMG, "home-390.png"))
        copies.append(("home-390.png", "night_pharmacy_v1_home_390.png"))

        await scroll_to(page, ".street-wrap")
        await shot(page, os.path.join(IMG, "street-390-open.png"))
        copies.append(("street-390-open.png", "night_pharmacy_v1_street_open_390.png"))

        # 21:00 — 셔터 내려간 상태
        await page.goto(BASE + "/?r=%EC%84%9C%EC%9A%B8-%EA%B0%95%EB%82%A8%EA%B5%AC&d=4&t=21:00&s=headache", wait_until="networkidle"); await page.wait_for_timeout(400)
        await scroll_to(page, ".street-wrap")
        await shot(page, os.path.join(IMG, "street-390-closed.png"))
        copies.append(("street-390-closed.png", "night_pharmacy_v1_street_closed_390.png"))

        # 22:00 — 두 곳이 올라가는 순간
        await page.goto(BASE + "/?r=%EC%84%9C%EC%9A%B8-%EA%B0%95%EB%82%A8%EA%B5%AC&d=4&t=22:00&s=headache", wait_until="networkidle"); await page.wait_for_timeout(900)
        await scroll_to(page, ".street-wrap")
        await shot(page, os.path.join(IMG, "street-390-2200.png"))

        # 경기 김포시 · 감기
        await page.goto(BASE + "/?r=%EA%B2%BD%EA%B8%B0-%EA%B9%80%ED%8F%AC%EC%8B%9C&d=4&t=23:00&s=cold", wait_until="networkidle"); await page.wait_for_timeout(400)
        await scroll_to(page, ".street-wrap")
        await shot(page, os.path.join(IMG, "gimpo-390.png"))
        copies.append(("gimpo-390.png", "night_pharmacy_v1_gimpo_390.png"))
        await scroll_to(page, "#ai")
        await shot(page, os.path.join(IMG, "ai-390-cold.png"))

        # 인천 서구 — 11곳 중 몇 곳이 여는지
        await page.goto(BASE + "/?r=%EC%9D%B8%EC%B2%9C-%EC%84%9C%EA%B5%AC&d=4&t=23:00&s=headache", wait_until="networkidle"); await page.wait_for_timeout(400)
        await scroll_to(page, ".street-wrap")
        await shot(page, os.path.join(IMG, "incheon-seo-390.png"))

        # 현실의 구멍 발견 페이지
        await page.goto(BASE + "/found/", wait_until="networkidle"); await page.wait_for_timeout(300)
        await shot(page, os.path.join(IMG, "found-390.png"))
        copies.append(("found-390.png", "night_pharmacy_v1_found_390.png"))

        # 증상 페이지
        await page.goto(BASE + "/s/headache/", wait_until="networkidle"); await page.wait_for_timeout(300)
        await shot(page, os.path.join(IMG, "symptom-390.png"))
        # 질문 페이지 (야간 질문)
        await page.goto(BASE + "/q/night-holiday-open-clinics/", wait_until="networkidle"); await page.wait_for_timeout(300)
        await shot(page, os.path.join(IMG, "question-390.png"))
        # 지역 페이지
        await page.goto(BASE + "/r/%EC%84%9C%EC%9A%B8-%EA%B0%95%EB%82%A8%EA%B5%AC/", wait_until="networkidle"); await page.wait_for_timeout(300)
        await shot(page, os.path.join(IMG, "region-390.png"))
        copies.append(("region-390.png", "night_pharmacy_v1_region_390.png"))
        # 방법 · 디자인
        await page.goto(BASE + "/how/", wait_until="networkidle"); await page.wait_for_timeout(300)
        await shot(page, os.path.join(IMG, "how-390.png"))
        await page.goto(BASE + "/design/", wait_until="networkidle"); await page.wait_for_timeout(300)
        await shot(page, os.path.join(IMG, "design-390.png"))

        # ---------- 1440×900 ----------
        ctx2 = await b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        p2 = await ctx2.new_page()
        p2.on("console", lambda m: errs.append("console1440:" + m.text) if m.type == "error" else None)
        p2.on("pageerror", lambda e: errs.append("pageerror1440:" + str(e)))
        await p2.goto(BASE + "/", wait_until="networkidle"); await p2.wait_for_timeout(500)
        await shot(p2, os.path.join(IMG, "home-1440.png"))
        copies.append(("home-1440.png", "night_pharmacy_v1_home_1440.png"))
        await scroll_to(p2, ".street-wrap")
        await shot(p2, os.path.join(IMG, "street-1440.png"))
        copies.append(("street-1440.png", "night_pharmacy_v1_street_1440.png"))
        await p2.goto(BASE + "/found/", wait_until="networkidle"); await p2.wait_for_timeout(300)
        await shot(p2, os.path.join(IMG, "found-1440.png"))
        await p2.goto(BASE + "/r/%EC%84%9C%EC%9A%B8-%EA%B0%95%EB%82%A8%EA%B5%AC/", wait_until="networkidle"); await p2.wait_for_timeout(300)
        await shot(p2, os.path.join(IMG, "region-1440.png"))

        await b.close()
    srv.shutdown()
    if DL:
        for src, dst in copies:
            shutil.copyfile(os.path.join(IMG, src), os.path.join(DL, dst))
    print("shots:", len([f for f in os.listdir(IMG) if f.endswith(".png")]), "| console errors:", len(errs))
    for e in errs[:10]:
        print("  ERR", e)


if __name__ == "__main__":
    asyncio.run(main())
