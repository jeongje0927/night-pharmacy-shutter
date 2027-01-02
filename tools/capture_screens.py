#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""밤약국 셔터 — 화면 자료(실측 스크린샷) + 390×844 실측 배치 → docs/screens/ · docs/design_measure.json

    LD_LIBRARY_PATH=/workspace/.local/chrome-libs/usr/lib/x86_64-linux-gnu python3 tools/capture_screens.py

- dist/ 가 아니라 docs/screens/ 에 저장한다(site_build.py 가 dist/screens/ 로 복사).
- 모든 수치는 Playwright Chromium 이 실제로 렌더한 값을 읽는다(추정 없음).
"""
from __future__ import annotations
import asyncio, json, os, sys, threading
from urllib.parse import quote
from werkzeug.serving import make_server
from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import app as appmod  # noqa: E402

PORT = 8126
BASE = f"http://127.0.0.1:{PORT}"
OUT = os.path.join(ROOT, "docs", "screens")
MEASURE = os.path.join(ROOT, "docs", "design_measure.json")

MEASURE_JS = r"""
() => {
  const cs = (el, p) => el ? getComputedStyle(el).getPropertyValue(p).trim() : null;
  const box = (sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {x: Math.round(r.x + scrollX), y: Math.round(r.y + scrollY), w: Math.round(r.width), h: Math.round(r.height)};
  };
  const q = (sel) => document.querySelector(sel);
  return {
    viewport: {w: innerWidth, h: innerHeight},
    doc: {clientWidth: document.documentElement.clientWidth, scrollWidth: document.documentElement.scrollWidth, scrollHeight: document.documentElement.scrollHeight},
    body: {fontSize: cs(document.body, "font-size"), lineHeight: cs(document.body, "line-height"), color: cs(document.body, "color"), bg: cs(document.body, "background-color"), fontFamily: cs(document.body, "font-family")},
    top: Object.assign({}, box("header.top")),
    purpose: {box: box(".purpose"), fontSize: cs(q(".purpose"), "font-size")},
    h1: {box: box("#heroTitle"), fontSize: cs(q("#heroTitle"), "font-size"), lineHeight: cs(q("#heroTitle"), "line-height"), letterSpacing: cs(q("#heroTitle"), "letter-spacing"), fontWeight: cs(q("#heroTitle"), "font-weight")},
    sub: {box: box(".hero .sub"), fontSize: cs(q(".hero .sub"), "font-size"), lineHeight: cs(q(".hero .sub"), "line-height"), maxWidth: cs(q(".hero .sub"), "max-width")},
    panel: {box: box(".panel"), paddingTop: cs(q(".panel"), "padding-top")},
    chip: {box: box("#dayChips .chip"), h: box("#dayChips .chip") ? box("#dayChips .chip").h : null, fontSize: cs(q("#dayChips .chip"), "font-size"), radius: cs(q("#dayChips .chip"), "border-radius")},
    clock: {box: box(".clock .time"), fontSize: cs(q(".clock .time"), "font-size"), lineHeight: cs(q(".clock .time"), "line-height")},
    slotLabel: {text: q("#timeLabel") ? q("#timeLabel").textContent : null, box: box("#timeLabel")},
    range: {box: box("#timeSlider"), height: cs(q("#timeSlider"), "height")},
    streetWrap: box(".street-wrap"),
    streetHead: {text: q(".street-head") ? q(".street-head").innerText.replace(/\s+/g, " ").trim() : null},
    shop: {box: box(".shop"), nameBox: box(".shop-name"), nameFontSize: cs(q(".shop-name"), "font-size"), front: box(".shop-open .shop-front") || box(".shop .shop-front"), shutterTransition: cs(q(".shutter"), "transition")},
    shopCount: document.querySelectorAll(".shop").length,
    openCount: document.querySelectorAll(".shop.open").length,
    actBtn: {box: box(".acts a"), minHeight: cs(q(".acts a"), "min-height")},
    bands: ["#ai", "#gap", "#conv", "#night", "#revisit"].map(s => { const el = q(s); if (!el) return null; const r = el.getBoundingClientRect(); return {sel: s, y: Math.round(r.y + scrollY), h: Math.round(r.height)}; }),
    ai: {firsts: document.querySelectorAll("#aiFirsts .first").length, mentions: document.querySelectorAll("#aiMentions .mn").length},
    inlineStyleBlocks: document.querySelectorAll("style").length,
    externalStylesheets: document.querySelectorAll('link[rel="stylesheet"]').length,
    fontFaces: (() => { try { return [...document.styleSheets].flatMap(s => { try { return [...s.cssRules].filter(r => r.type === 5).map(r => r.style.fontFamily + " " + r.style.fontWeight + " " + r.style.src); } catch(e) { return []; } }); } catch(e) { return []; } })(),
    backdropFilterUsed: (() => { let n = 0; for (const el of document.querySelectorAll("*")) { const v = getComputedStyle(el).backdropFilter; if (v && v !== "none") n++; } return n; })(),
  };
}
"""


NIGHT_JS = r"""
() => {
  const tiles = document.querySelectorAll('#nightWall .nshop');
  const open = document.querySelectorAll('#nightWall .nshop.open');
  return {
    tiles: tiles.length, open: open.length,
    openCount: document.getElementById('nOpenCount') ? document.getElementById('nOpenCount').textContent : null,
    doc: {clientWidth: document.documentElement.clientWidth, scrollWidth: document.documentElement.scrollWidth, scrollHeight: document.documentElement.scrollHeight},
  };
}
"""


async def main():
    os.makedirs(OUT, exist_ok=True)
    srv = make_server("127.0.0.1", PORT, appmod.app)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    errs = []
    measure = {}
    async with async_playwright() as p:
        b = await p.chromium.launch()

        # ---------- 390×844 (1x) ----------
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1)
        page = await ctx.new_page()
        page.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))

        await page.goto(BASE + "/", wait_until="networkidle"); await page.wait_for_timeout(500)
        measure = await page.evaluate(MEASURE_JS)
        await page.screenshot(path=os.path.join(OUT, "home-390.png"))

        await page.locator(".street-wrap").scroll_into_view_if_needed(); await page.wait_for_timeout(500)
        await page.screenshot(path=os.path.join(OUT, "street-open-390.png"))

        await page.goto(BASE + "/?r=%EC%84%9C%EC%9A%B8-%EA%B0%95%EB%82%A8%EA%B5%AC&d=4&t=21:00&s=headache", wait_until="networkidle"); await page.wait_for_timeout(500)
        await page.locator(".street-wrap").scroll_into_view_if_needed(); await page.wait_for_timeout(500)
        await page.screenshot(path=os.path.join(OUT, "street-closed-390.png"))

        await page.goto(BASE + "/?r=%EA%B2%BD%EA%B8%B0-%EA%B9%80%ED%8F%AC%EC%8B%9C&d=4&t=23:00&s=cold", wait_until="networkidle"); await page.wait_for_timeout(500)
        await page.locator(".street-wrap").scroll_into_view_if_needed(); await page.wait_for_timeout(500)
        await page.screenshot(path=os.path.join(OUT, "gimpo-390.png"))

        await page.goto(BASE + "/found/", wait_until="networkidle"); await page.wait_for_timeout(400)
        await page.screenshot(path=os.path.join(OUT, "found-390.png"))

        await page.goto(BASE + "/design/", wait_until="networkidle"); await page.wait_for_timeout(400)
        await page.screenshot(path=os.path.join(OUT, "design-390.png"))

        # v1.2: 밤의 셔터 · 빈 결과(0곳) · 상태 화면 · 브랜드·카테고리
        await page.goto(BASE + "/night/", wait_until="networkidle"); await page.wait_for_timeout(500)
        await page.screenshot(path=os.path.join(OUT, "night-390.png"))
        measure["night"] = await page.evaluate(NIGHT_JS)

        await page.goto(BASE + "/?r=" + quote("경남-진주시") + "&d=4&t=23:00&s=headache", wait_until="networkidle"); await page.wait_for_timeout(500)
        await page.locator(".street-wrap").scroll_into_view_if_needed(); await page.wait_for_timeout(500)
        await page.screenshot(path=os.path.join(OUT, "empty-390.png"))

        for demo in ("empty", "slow", "error"):
            await page.goto(BASE + "/how/?demo=" + demo, wait_until="networkidle"); await page.wait_for_timeout(400)
            await page.evaluate("document.documentElement.style.scrollBehavior='auto'; document.getElementById('refreshBar').scrollIntoView({block:'center', behavior:'instant'})"); await page.wait_for_timeout(500)
            await page.screenshot(path=os.path.join(OUT, "state-" + demo + "-390.png"))

        await page.goto(BASE + "/b/" + quote("타이레놀") + "/", wait_until="networkidle"); await page.wait_for_timeout(400)
        await page.screenshot(path=os.path.join(OUT, "brand-390.png"))
        await page.goto(BASE + "/c/products-health-otc/", wait_until="networkidle"); await page.wait_for_timeout(400)
        await page.screenshot(path=os.path.join(OUT, "category-390.png"))

        # ---------- 1440×900 ----------
        ctx2 = await b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        p2 = await ctx2.new_page()
        p2.on("console", lambda m: errs.append("console1440:" + m.text) if m.type == "error" else None)
        p2.on("pageerror", lambda e: errs.append("pageerror1440:" + str(e)))
        await p2.goto(BASE + "/", wait_until="networkidle"); await p2.wait_for_timeout(500)
        await p2.screenshot(path=os.path.join(OUT, "home-1440.png"))
        await p2.locator(".street-wrap").scroll_into_view_if_needed(); await p2.wait_for_timeout(500)
        await p2.screenshot(path=os.path.join(OUT, "street-1440.png"))
        measure["desktop"] = await p2.evaluate(MEASURE_JS)
        await p2.goto(BASE + "/night/", wait_until="networkidle"); await p2.wait_for_timeout(500)
        await p2.screenshot(path=os.path.join(OUT, "night-1440.png"))
        measure["nightDesktop"] = await p2.evaluate(NIGHT_JS)

        await b.close()
    srv.shutdown()
    measure["shots"] = sorted(f for f in os.listdir(OUT) if f.endswith(".png"))
    measure["shot_bytes"] = {f: os.path.getsize(os.path.join(OUT, f)) for f in measure["shots"]}
    measure["console_errors"] = errs
    with open(MEASURE, "w", encoding="utf-8") as f:
        json.dump(measure, f, ensure_ascii=False, indent=1)
    print("screens:", len(measure["shots"]), "| console errors:", len(errs))
    print("measure keys:", list(measure.keys()))
    for e in errs[:10]:
        print("  ERR", e)


if __name__ == "__main__":
    asyncio.run(main())
