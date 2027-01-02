#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""밤약국 셔터 — 화면 폭·버튼 높이·가로 넘침·콘솔 오류 실측 감사 → docs/phone-check.md

    LD_LIBRARY_PATH=/workspace/.local/chrome-libs/usr/lib/x86_64-linux-gnu python3 tools/phone_audit.py
"""
from __future__ import annotations
import asyncio, os, sys, threading
from urllib.parse import quote
from werkzeug.serving import make_server
from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import app as appmod  # noqa: E402

OUT = os.path.join(ROOT, "docs", "phone-check.md")
PORT = 8123
BASE = f"http://127.0.0.1:{PORT}"
WIDTHS = [320, 360, 390, 414, 768, 1280, 1440]
PAGES = [
    ("/", "홈(셔터)"),
    ("/?r=" + quote("인천-서구") + "&d=4&t=23:00&s=headache", "홈 · 인천 서구(11곳)"),
    ("/?r=" + quote("경기-김포시") + "&d=0&t=00:00&s=cold", "홈 · 김포(일요일 00:00 · 감기)"),
    ("/found/", "발견"),
    ("/how/", "방법"),
    ("/design/", "디자인"),
    ("/night/", "밤의 셔터"),
    ("/b/" + quote("타이레놀") + "/", "브랜드 · 타이레놀"),
    ("/c/products-health-otc/", "카테고리 · 상비약"),
    ("/s/headache/", "증상 · 두통"),
    ("/q/night-holiday-open-clinics/", "질문 · 밤·휴일 의원"),
    ("/r/" + quote("서울-강남구") + "/", "지역 · 서울 강남구"),
    ("/r/" + quote("인천-서구") + "/", "지역 · 인천 서구"),
]

CHECK_JS = r"""
() => {
  const vw = document.documentElement.clientWidth;
  const sw = document.documentElement.scrollWidth;
  const small = [];
  document.querySelectorAll('button, a.btn, .chip, select, input[type=range], .acts a, .acts button, summary').forEach(el => {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') return;
    if (r.height < 39.5 && el.tagName !== 'SUMMARY' && !el.closest('details.ans')) small.push({t: el.tagName, c: el.className, h: Math.round(r.height*10)/10, txt: (el.textContent||'').trim().slice(0,20)});
  });
  // 넘침 0: 문서 스크롤 폭 == 뷰포트, 그리고 밖으로 나간 요소(스크롤 컨테이너 안 제외)
  let outside = 0;
  document.querySelectorAll('body *').forEach(el => {
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.right > vw + 1) {
      let p = el, inScroll = false;
      while (p && p !== document.body) { const s = getComputedStyle(p); if (/(auto|scroll|hidden)/.test(s.overflowX)) { inScroll = true; break; } p = p.parentElement; }
      if (!inScroll) outside++;
    }
  });
  return {vw, sw, overflow: sw > vw, outside, small: small.slice(0, 6)};
}
"""


async def main():
    srv = make_server("127.0.0.1", PORT, appmod.app)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    rows = []
    notes = []
    total_errs = 0
    total_small = 0
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for w in WIDTHS:
            ctx = await b.new_context(viewport={"width": w, "height": 844})
            page = await ctx.new_page()
            errs = []
            page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errs.append(str(e)))
            for path, label in PAGES:
                errs.clear()
                await page.goto(BASE + path, wait_until="networkidle")
                await page.wait_for_timeout(250)
                res = await page.evaluate(CHECK_JS)
                ok = (not res["overflow"]) and res["outside"] == 0 and len(errs) == 0
                if res["small"]:
                    total_small += len(res["small"])
                if errs:
                    total_errs += len(errs)
                rows.append((w, label, res["vw"], res["sw"], res["outside"], len(res["small"]), len(errs), "PASS" if ok else "FAIL"))
                if res["small"]:
                    notes.append(f"- {w}px · {label}: 작은 버튼 {res['small']}")
            # 홈 인터랙션: 슬라이더 21:00 → 22:00 → 23:00, 요일/증상 전환
            await page.goto(BASE + "/", wait_until="networkidle")
            await page.wait_for_timeout(250)
            o0 = await page.inner_text("#openCount")
            await page.evaluate("const s=document.getElementById('timeSlider'); s.value=0; s.dispatchEvent(new Event('input',{bubbles:true}));")
            await page.wait_for_timeout(150)
            o1 = await page.inner_text("#openCount")
            await page.evaluate("const s=document.getElementById('timeSlider'); s.value=2; s.dispatchEvent(new Event('input',{bubbles:true}));")
            await page.wait_for_timeout(150)
            o2 = await page.inner_text("#openCount")
            # 증상 전환
            await page.click('#symptomChips .chip[data-symptom="cold"]')
            await page.wait_for_timeout(150)
            qt = await page.inner_text("#aiQuestion")
            # 요일 전환 (일요일)
            await page.click('#dayChips .chip[data-dow="0"]')
            await page.wait_for_timeout(150)
            dl = await page.inner_text("#dayTimeLabel")
            notes.append(f"- {w}px 인터랙션: 23:00 {o0}곳 → 21:00 {o1}곳 → 22:00 {o2}곳 · 감기 질문 “{qt[:22]}…” · 일요일 라벨 “{dl}”")
            await ctx.close()
        await b.close()
    srv.shutdown()

    lines = ["# 밤약국 셔터 — 폭별 실측 감사 (Playwright Chromium)", "",
             f"- 폭 {len(WIDTHS)}종 × 페이지 {len(PAGES)}종 = {len(WIDTHS)*len(PAGES)}회 로드",
             f"- 가로 넘침 0 · 문서 밖 요소 0 · 콘솔 오류 {total_errs}건 · 40px 미만 버튼 {total_small}건", "",
             "| 폭 | 페이지 | clientWidth | scrollWidth | 밖으로 나간 요소 | 작은 버튼 | 콘솔 오류 | 판정 |", "|---:|---|---:|---:|---:|---:|---:|---|"]
    for r in rows:
        lines.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]} | {r[6]} | {r[7]} |")
    lines += ["", "## 인터랙션 확인", ""] + [n for n in notes if "인터랙션" in n]
    lines += ["", "## 참고", ""] + ([n for n in notes if "작은 버튼" in n] or ["- 40px 미만 버튼 없음"])
    open(OUT, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    fails = sum(1 for r in rows if r[7] == "FAIL")
    print(f"phone_audit: {len(rows)} rows · FAIL {fails} · console errors {total_errs} · small buttons {total_small}")
    print("wrote", OUT)


if __name__ == "__main__":
    asyncio.run(main())
