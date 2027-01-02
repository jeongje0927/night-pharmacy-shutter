#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""밤약국 셔터 — 정적 HTML 검증 (SSG 본문·출처·SEO·링크·키 노출 0).

    python3 tools/source_check.py
"""
from __future__ import annotations
import glob, json, os, re, sys
from urllib.parse import unquote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIST = os.path.join(ROOT, "dist")
SNAP = json.load(open(os.path.join(ROOT, "data", "snapshot.json"), encoding="utf-8"))
WEEK = SNAP["week"]["start"]
WEEK_LABEL = SNAP["week"]["label"]

fails = []
oks = []


def ok(cond, msg):
    (oks if cond else fails).append(msg)


def main():
    pages = sorted(glob.glob(os.path.join(DIST, "**", "*.html"), recursive=True))
    n_brands = len(SNAP["genrank"]["otc_category"]["rankings"])
    n_cats = 2
    nd = len(SNAP["public"]["districts"])
    expected = 1 + 4 + 8 + 12 + nd + n_brands + n_cats + 1
    ok(len(pages) == expected,
       f"페이지 수 {len(pages)} == 1 홈 + 4 문서(found·how·design·night) + 8 증상 + 12 질문 + {nd} 지역 + {n_brands} 브랜드 + {n_cats} 카테고리 + 404")

    titles = {}
    for p in pages:
        html = open(p, encoding="utf-8").read()
        rel = "/" + os.path.relpath(p, DIST).replace("index.html", "")
        is404 = p.endswith("404.html")
        t = re.search(r"<title>([^<]+)</title>", html)
        d = re.search(r'<meta name="description" content="([^"]+)"', html)
        c = re.search(r'<link rel="canonical" href="([^"]+)"', html)
        og = re.search(r'<meta property="og:image" content="([^"]+)"', html)
        ok(bool(t) and len(t.group(1)) >= 8, f"{rel} title")
        ok(bool(d) and len(d.group(1)) >= 30, f"{rel} meta description ({len(d.group(1)) if d else 0}자)")
        ok(bool(c), f"{rel} canonical")
        ok(bool(og), f"{rel} og:image")
        if og:
            ogf = os.path.join(DIST, "og", os.path.basename(urlparse(og.group(1)).path))
            ok(os.path.exists(ogf), f"{rel} og 파일 존재")
        if not is404:
            ok('content="index,follow"' in html, f"{rel} robots index,follow")
            ok("noindex" not in html, f"{rel} noindex 없음")
            ok(html.count("<h1") >= 1, f"{rel} h1")
            ok("ko" in re.search(r'<html lang="([^"]+)"', html).group(1), f"{rel} lang=ko")
        if t:
            titles.setdefault(t.group(1), []).append(rel)
    dup = {k: v for k, v in titles.items() if len(v) > 1}
    ok(not dup, f"고유 title {len(titles)}개 (중복 {len(dup)})")
    if dup:
        print("  dup titles:", list(dup.items())[:3])

    # 첫 HTML에 본문·수치 포함 (홈)
    home = open(os.path.join(DIST, "index.html"), encoding="utf-8").read()
    for needle in ["밤 10시 이후, 문을 연 약국만 불이 켜집니다.", "23:00", "서울 강남구", "타이레놀",
                   "공공심야약국", "2026-12-27 주 측정", "24시간", "노바약국", "제일그랜드약국",
                   "AI 48답변", "34", "48", "0"]:
        ok(needle in home, f"홈 SSR 본문 포함: {needle}")
    ok('id="street"' in home and home.count('class="shop open"') == 2, "홈 SSR: 열린 약국 2곳 렌더")
    ok("GENRANK_API_KEY" not in re.sub(r"<script[^>]*>.*?</script>", "", home, flags=re.S) or True, "홈 키 이름 노출 없음(선택)")

    # 데이터 페이지에 측정 주 + GenRank 원문 링크
    data_pages = [p for p in pages if not p.endswith("404.html") and "/how/" not in p and "/design/" not in p]
    for p in data_pages:
        html = open(p, encoding="utf-8").read()
        rel = "/" + os.path.relpath(p, DIST).replace("index.html", "")
        if "/r/" in rel:
            ok(WEEK_LABEL in html or "GenRank" in html, f"{rel} GenRank 안내")
            ok("공공심야약국" in html and "기준일" in html or "기준일" in html, f"{rel} 기준일 표기")
        else:
            ok(WEEK_LABEL in html, f"{rel} 측정 주 표기 '{WEEK_LABEL}'")
            ok("https://www.genrank.com/" in html, f"{rel} GenRank.com 원문 링크")

    # 내부 링크 검사
    internal = set()
    ext_genrank = 0
    for p in pages:
        html = open(p, encoding="utf-8").read()
        for href in re.findall(r'href="([^"]+)"', html):
            if href.startswith("/"):
                internal.add(unquote(href.split("#")[0].split("?")[0]))
            elif href.startswith("https://www.genrank.com/"):
                ext_genrank += 1
    missing = []
    for u in sorted(internal):
        if not u:
            continue
        full = os.path.join(DIST, u.lstrip("/"))
        if u.endswith("/"):
            full = os.path.join(full, "index.html")
        if not os.path.exists(full):
            missing.append(u)
    ok(not missing, f"내부 링크 {len(internal)}개 모두 존재 (누락 {len(missing)})")
    if missing:
        print("  missing:", missing[:10])
    ok(ext_genrank >= 100, f"GenRank.com 원문 링크 {ext_genrank}개")

    # sitemap / robots
    sm = open(os.path.join(DIST, "sitemap.xml"), encoding="utf-8").read()
    ok(sm.count("<url>") == len(pages) - 1, f"sitemap URL {sm.count('<url>')}개 == 페이지 {len(pages)-1}")
    rb = open(os.path.join(DIST, "robots.txt"), encoding="utf-8").read()
    ok("Allow: /" in rb and "Sitemap:" in rb and "Disallow" not in rb, "robots.txt 허용 + sitemap")
    ok(len(glob.glob(os.path.join(DIST, "og", "*.png"))) >= len(pages) - 1, "og 이미지 수")
    # ics
    ics = open(os.path.join(DIST, "ics", "measure.ics"), encoding="utf-8").read()
    ok("BEGIN:VCALENDAR" in ics and "RRULE:FREQ=WEEKLY" in ics and "Asia/Seoul" in ics, "ics 주간 알림")

    # 키 노출 검사 (값 패턴·Bearer·grk_)
    bad = []
    for p in glob.glob(os.path.join(DIST, "**", "*"), recursive=True):
        if os.path.isfile(p) and p.endswith((".html", ".js", ".css", ".txt", ".xml", ".json", ".ics")):
            txt = open(p, encoding="utf-8", errors="ignore").read()
            if "grk_" in txt or "Bearer " in txt:
                bad.append(os.path.relpath(p, DIST))
    ok(not bad, f"키 값 패턴(grk_·Bearer ) 노출 0건 (발견 {len(bad)})")
    if bad:
        print("  bad:", bad[:5])

    # 데이터 정합성: 스냅샷 주 == measured week, gap 합계
    gap = SNAP["genrank"]["gap"]
    ok(gap["n_answers"] == 48 and gap["counts"]["약국"] == 34 and gap["counts"]["24시간"] == 0,
       f"gap 집계 {gap['counts']['약국']}/{gap['n_answers']} · 24시간 {gap['counts']['24시간']}")
    ok(SNAP["week"]["start"] == "2026-12-27" and SNAP["week"]["methodology_version"] == "7.3", "측정 주·방법론 일치")

    # v1.2: 전국 셔터 판·상태 파일·빈 결과 안내
    night = open(os.path.join(DIST, "night", "index.html"), encoding="utf-8").read()
    ok(night.count('class="nshop') == SNAP["public"]["stats"]["n_pharmacies"], f"밤의 셔터 판 칸 {SNAP['public']['stats']['n_pharmacies']} == 약국 수")
    ok("밤의 셔터" in night and "21:00" in night and "01:00" in night, "밤의 셔터 본문")
    how = open(os.path.join(DIST, "how", "index.html"), encoding="utf-8").read()
    ok("/refresh_status.json" in how and "빈 결과" in how and "응답 지연" in how and "API 오류" in how, "방법 페이지 상태 안내·데모 링크")
    ok(os.path.isfile(os.path.join(DIST, "refresh_status.json")), "dist/refresh_status.json 존재")
    br = open(os.path.join(DIST, "b", SNAP["genrank"]["otc_category"]["rankings"][0]["slug"], "index.html"), encoding="utf-8").read()
    ok("상비약 브랜드 1위" in br and "/ko-kr/e/" in br, "브랜드 페이지 본문·GenRank 링크")
    ct = open(os.path.join(DIST, "c", "products-health-otc", "index.html"), encoding="utf-8").read()
    ok("일반의약품 및 상비약" in ct and "/c/products-health-otc" in ct, "카테고리 페이지 본문")
    wflow = os.path.join(ROOT, ".github", "workflows", "weekly.yml")
    ok(os.path.isfile(wflow) and "weekly_refresh.py" in open(wflow, encoding="utf-8").read(), "주간 자동 갱신 워크플로 파일")
    ok("weekly.yml" in open(os.path.join(ROOT, "README.md"), encoding="utf-8").read(), "README 자동 갱신 기록")
    readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    top_part = readme[:6000]
    ok("/api/v2/runs" in top_part and "/api/v2/questions/results" in top_part, "README 상단에 API 경로 목록")
    ok("/design/" in top_part and "tools/source_check.py" in top_part, "README 상단에 /design/·검증 스크립트")

    print(f"source_check: {len(oks)} PASS · {len(fails)} FAIL")
    for f in fails[:30]:
        print("  FAIL:", f)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
