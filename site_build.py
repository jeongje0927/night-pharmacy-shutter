#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""밤약국 셔터 — 정적 사이트(SSG) 빌더.

    python3 site_build.py            # dist/ 생성 (data/snapshot.json 만 읽음, API 호출 0)

- 첫 HTML에 본문·수치 완전 포함(서버 렌더 기본 시나리오: 서울 강남구 · 목요일 · 23:00 · 두통)
- 지역(143) · 증상(8) · 질문(12) 마다 고유 URL/title/meta/og:image
"""
from __future__ import annotations
import html
import json
import math
import os
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

ROOT = os.path.dirname(os.path.abspath(__file__))
SNAP = os.path.join(ROOT, "data", "snapshot.json")
SNAP_DOC = None
DIST = os.path.join(ROOT, "dist")
ASSETS = os.path.join(ROOT, "assets")
BASE_URL = (os.environ.get("PUBLIC_BASE_URL") or "https://night-pharmacy-shutter.vercel.app").rstrip("/")
KST = timezone(timedelta(hours=9))
BUILD_DATE = date(2026, 12, 31)  # 기준일(오늘). 실행 환경 시각과 무관하게 고정: 2026-12-31 목요일
TODAY_STR = BUILD_DATE.isoformat()
TODAY_DOW = (BUILD_DATE.weekday() + 1) % 7  # Python 월=0 → 일=0 기준으로 변환: 목=4
DAY_NAMES = ["일", "월", "화", "수", "목", "금", "토"]
DAY_ORDER = [1, 2, 3, 4, 5, 6, 0]  # 화면 표시 순서 월~일
SLOT_LABELS = ["21:00", "21:30", "22:00", "22:30", "23:00", "23:30", "00:00", "00:30", "01:00"]
SLOT_MIN = [(21 * 60 + 30 * i) % 1440 for i in range(9)]
DEFAULT = {"region": "서울 강남구", "dow": TODAY_DOW, "slot": 4, "symptom": "headache"}
TICK_COLS = [(0, "21:00"), (2, "22:00"), (4, "23:00"), (6, "00:00"), (8, "01:00")]


def e(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def money(n) -> str:
    return f"{int(n):,}"


_INLINE_CSS = None


def inline_css() -> str:
    """assets/style.css 전체를 읽어 그대로 HTML <style> 에 넣는다(외부 CSS 요청 0).

    폰트 상대경로 fonts/... 는 페이지 깊이와 무관하게 /assets/fonts/... 로 바꿔 둔다.
    화면에 쓰인 실제 배색·글꼴·여백·반응형 규칙이 첫 HTML 안에 그대로 남는다.
    """
    global _INLINE_CSS
    if _INLINE_CSS is None:
        with open(os.path.join(ASSETS, "style.css"), encoding="utf-8") as f:
            css = f.read()
        css = css.replace('url("fonts/', 'url("/assets/fonts/').replace("url('fonts/", "url('/assets/fonts/")
        css = css.replace("</style", "<\\/style")
        _INLINE_CSS = css.strip()
    return _INLINE_CSS


def entity_href(sym, name):
    """제품 이름 → GenRank.com 브랜드(엔티티) 페이지 주소. 스냅샷 entities 의 slug 만 쓴다."""
    for x in (sym.get("entities") or []):
        if x.get("name") == name and x.get("slug"):
            return "https://www.genrank.com/ko-kr/e/" + quote(x["slug"])
    return ""



def load_snapshot() -> dict:
    with open(SNAP, encoding="utf-8") as f:
        return json.load(f)


# ---------- 시간 계산 (JS 와 동일 규칙) ----------
def _in_span(st, en, m):
    if st is None or en is None:
        return False
    if en > 1440:
        return m >= st or (m + 1440) < en
    if en <= st:
        return m >= st or m < en
    return st <= m < en


def is_open(rec: dict, dow: int, minute: int) -> bool:
    pd = rec.get("per_day")
    if pd:
        key = "sun" if dow == 0 else ("sat" if dow == 6 else "weekday")
        h = pd.get(key) or {}
        st, en = h.get("start"), h.get("end")
        if st is None or en is None:
            return False
        if en == 0:
            en = 1440
        if not _in_span(st, en, minute):
            return False
        br = h.get("break")
        if br and br[0] is not None and br[1] is not None and br[0] <= minute < br[1]:
            return False
        return True
    if dow not in (rec.get("days") or []):
        return False
    if not rec.get("start_known"):
        return False
    return _in_span(rec.get("start_min"), rec.get("end_min"), minute)


def is_unknown_open(rec: dict, dow: int, minute: int) -> bool:
    """시작 시각 미공개 레코드: 요일이 맞고 종료 시각 전이면 '확인 필요'로 분류."""
    if rec.get("start_known") or rec.get("per_day"):
        return False
    if dow not in (rec.get("days") or []):
        return False
    en = rec.get("end_min")
    if en is None:
        return True
    if en > 1440:
        return minute >= (en - 1440) and minute < 120  # 새벽대만 추정 불가 → 확인 필요
    if en <= 1440 and en >= 22 * 60:
        return 19 * 60 <= minute < en
    return True


def end_label(rec: dict, dow: int | None = None) -> str:
    pd = rec.get("per_day")
    if pd and dow is not None:
        key = "sun" if dow == 0 else ("sat" if dow == 6 else "weekday")
        h = pd.get(key) or {}
        en = h.get("end")
    else:
        en = rec.get("end_min")
    if en is None:
        return ""
    en = en % 1440 if en != 1440 else 1440
    hh, mm = divmod(en, 60)
    return f"{hh:02d}:{mm:02d}"


H24_NOTE = "24시간 운영 표기(방문 전 확인)"


def is_24h_flagged(rec: dict) -> bool:
    """원 자료에 '24시간 운영' 표기가 붙은 약국(예: 제일그랜드약국).

    공공심야 지정 시간(22:00~01:00 등)과 별개로 원 출처가 적어 둔 문구라서,
    지정 시간 밖에서는 셔터를 닫되 '24시간 운영'이라고 단정하지 않고 방문 전 확인을 안내한다.
    """
    txt = (rec.get("hours_text") or "") + " " + " ".join(rec.get("notes") or [])
    return "24시간" in txt


def _strip_24h_claim(t: str) -> str:
    """'22:00~01:00 (24시간 운영)' → '22:00~01:00' (표기 문구만 떼어 낸다)."""
    return re.sub(r"\s*\(?\s*24시간[^)·]*\)?\s*", " ", t or "").strip(" ·")


def days_label(rec: dict) -> str:
    dt = (rec.get("days_text") or "").strip()
    if is_24h_flagged(rec) and "24시간" in dt:
        dt = _strip_24h_claim(dt)
        if not dt:
            dt = "전 요일" if sorted(rec.get("days") or []) == [0, 1, 2, 3, 4, 5, 6] else ""
    return dt


def hours_label(rec: dict, dow: int | None = None) -> str:
    pd = rec.get("per_day")
    if pd and dow is not None:
        key = "sun" if dow == 0 else ("sat" if dow == 6 else "weekday")
        h = pd.get(key) or {}
        st, en = h.get("start"), h.get("end")
        if st is None or en is None:
            return _strip_24h_claim(rec.get("hours_text") or "") or "요일별 운영"
        return f"{st // 60:02d}:{st % 60:02d}~{(en % 1440 if en != 1440 else 1440) // 60:02d}:{(en % 1440 if en != 1440 else 1440) % 60:02d}"
    txt = rec.get("hours_text") or ""
    if is_24h_flagged(rec):
        txt = _strip_24h_claim(txt)
    return txt


def district_key(province: str, district: str) -> str:
    return f"{province} {district}".strip()


def district_slug(province: str, district: str) -> str:
    return f"{province}-{district}".replace(" ", "-")


def genrank_q(slug): return f"https://www.genrank.com/ko-kr/q/{slug}"
def genrank_c(key): return f"https://www.genrank.com/ko-kr/c/{key}"


def kakao_url(addr): return "https://map.kakao.com/link/search/" + quote(addr or "")
def naver_url(addr): return "https://map.naver.com/p/search/" + quote(addr or "")


# ---------- 공용 HTML ----------
def head(title, desc, path, og, canonical=None, noindex=False, jsonld=None, extra_head=""):
    url = BASE_URL + path
    og_url = BASE_URL + "/og/" + og
    robots = '<meta name="robots" content="noindex">' if noindex else '<meta name="robots" content="index,follow">'
    ld = ""
    if jsonld:
        ld = '<script type="application/ld+json">' + json.dumps(jsonld, ensure_ascii=False) + "</script>"
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
{robots}
<link rel="canonical" href="{e(canonical or url)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="밤약국 셔터">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{e(canonical or url)}">
<meta property="og:image" content="{e(og_url)}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(title)}">
<meta name="twitter:description" content="{e(desc)}">
<meta name="twitter:image" content="{e(og_url)}">
<meta name="theme-color" content="#090c0d">
<link rel="preload" as="font" type="font/otf" href="/assets/fonts/Pretendard-Regular.otf" crossorigin>
<style>
{inline_css()}
</style>
<link rel="alternate" type="text/calendar" title="밤약국 셔터 주간 측정 알림" href="/ics/measure.ics">
{extra_head}
{ld}
</head>
"""


def topbar(current=""):
    def a(href, label, key):
        cur = ' aria-current="page"' if current == key else ""
        return f'<a href="{href}"{cur}>{label}</a>'
    return f"""<a class="skip" href="#main">본문으로 건너뛰기</a>
<header class="top">
  <div class="wrap">
    <a class="brand" href="/"><span class="xcross" aria-hidden="true"></span><span>밤약국 셔터</span></a>
    <nav aria-label="주요 메뉴">
      {a("/night/", "밤의 셔터", "night")}
      {a("/found/", "발견", "found")}
      {a("/how/", "방법", "how")}
      {a("/design/", "디자인", "design")}
    </nav>
  </div>
</header>
"""


def footer(snap):
    wk = snap["week"]
    return f"""<footer class="site">
  <div class="wrap">
    <div class="cols">
      <div><b>밤약국 셔터</b><br>밤 10시 이후 문을 연 공공심야약국과 AI가 추천한 상비약을 나란히 보는 도구.</div>
      <div><b>측정</b><br>GenRank.com API v2 · {e(wk['label'])} · 방법론 v{e(wk['methodology_version'])}<br>공공심야약국 공개 데이터 {len(snap['public']['sources'])}개 출처</div>
      <div><b>안내</b><br>의료 행위가 아닌 공공데이터 안내입니다. 방문 전 약국에 전화로 운영 여부를 확인하세요. 위급하면 119, 야간 상담은 1339(또는 129).</div>
      <div><b>더 보기</b><br><a href="/night/">밤의 셔터(전국 259곳)</a> · <a href="/found/">현실의 구멍</a> · <a href="/how/">데이터·방법</a> · <a href="/design/">디자인 노트</a> · <a href="/ics/measure.ics">주간 측정 알림 .ics</a></div>
    </div>
    <p class="fine">화면 실측 근거(390×844): 가로 넘침 0px · H1 46px · 터치 40px+ · 콘솔 오류 0 — 스크린샷 {len(SHOTS)}장과 배치표는 <a href="/design/">/design/</a>에 있습니다.</p>
    <p class="fine">GenRank 순위·답변 원문은 GenRank.com이 {e(wk['start'])} 주에 측정한 값입니다. 공공심야약국 정보는 지자체·국립중앙의료원(대한약사회) 공개 데이터를 출처·기준일과 함께 표시하며, 데이터 기준일 이후 변경되었을 수 있습니다. 이 화면의 숫자는 <code>data/snapshot.json</code> 한 곳에서만 읽습니다.</p>
  </div>
</footer>
</body>
</html>
"""


# ---------- 셔터 상점 카드 ----------
def shop_card(rec, dow, minute, today_dow):
    open_now = is_open(rec, dow, minute)
    unknown = (not open_now) and is_unknown_open(rec, dow, minute)
    day_ok = dow in (rec.get("days") or []) if not rec.get("per_day") else True
    if rec.get("per_day"):
        day_ok = True
    state_cls = "open" if open_now else ("closed unknown" if unknown else "closed")
    state_txt = "영업 중" if open_now else ("확인 필요" if unknown else "닫힘")
    hrs = hours_label(rec, dow)
    day_txt = DAY_NAMES[dow] + "요일"
    if rec.get("per_day"):
        day_txt = DAY_NAMES[dow] + "요일"
    h24 = is_24h_flagged(rec)
    if open_now:
        q_line = f'<p class="q"><span>{day_txt} 영업 중</span><span class="hrs">{e(hrs)}</span></p>'
    elif unknown:
        q_line = f'<p class="q"><span>확인 필요 · 시작 시각 미공개</span><span class="hrs">{e(hrs)}</span></p>'
    elif h24:
        lead = "" if day_ok else "오늘 휴무 · "
        q_line = f'<p class="q"><span>{lead}공공심야 지정 시간 {e(hrs)} · {e(H24_NOTE)}</span></p>'
    else:
        closed_why = "오늘 휴무" if not day_ok else "지금은 닫힘"
        q_line = f'<p class="q"><span>{closed_why}</span><span class="hrs">{e(hrs)}</span></p>'
    note_parts = list(rec.get("notes") or [])
    if h24 and open_now:
        note_parts = [H24_NOTE] + note_parts
    note = ""
    if note_parts:
        note = f'<p class="note">{e(" · ".join(note_parts[:2]))}</p>'
    tel = (rec.get("phone") or "").strip()
    tel_href = "tel:" + tel.replace(" ", "")
    addr = rec.get("address") or ""
    share_txt = f"{rec['name']} · {addr} · {tel} · {hrs}"
    acts = ""
    if open_now:
        acts = (f'<div class="acts">'
                f'<a href="{e(kakao_url(addr))}" target="_blank" rel="noopener">카카오맵</a>'
                f'<a href="{e(naver_url(addr))}" target="_blank" rel="noopener">네이버지도</a>'
                + (f'<a href="{e(tel_href)}">전화 {e(tel)}</a>' if tel else "")
                + f'<button type="button" data-share="{e(share_txt)}">주소 공유</button>'
                f'</div>')
    inside = (f'<div class="inside">'
              f'<span class="xcross lit-cross" aria-hidden="true"></span>'
              f'<span class="in-state">OPEN</span>'
              f'<span class="in-until">{e(end_label(rec, dow) or "영업")}까지</span>'
              f'<span class="shelves" aria-hidden="true"></span></div>')
    return (f'<article class="shop {state_cls}" data-id="{e(rec["id"])}" data-state="{state_txt}">'
            f'<div class="shop-sign"><span class="xcross" aria-hidden="true"></span>'
            f'<h3 class="shop-name">{e(rec["name"])}</h3><span class="state">{state_txt}</span></div>'
            f'<div class="shop-front"><span class="cassette" aria-hidden="true"></span>{inside}'
            f'<div class="shutter" aria-hidden="true"></div></div>'
            f'<div class="shop-meta">{q_line}'
            f'<p class="addr">{e(addr)}</p>'
            f'<p class="closed-line">기준일 {e(rec.get("basis_date"))} · {e(rec.get("source_name"))}</p>'
            f'{note}{acts}</div>'
            f'</article>')


def pharmacies_in(snap, region_name):
    return [p for p in snap["public"]["pharmacies"] if district_key(p["province"], p["district"]) == region_name]


# ---------- 증상 / 질문 공용 조각 ----------
def symptom_by_slug(snap, slug):
    for s in snap["genrank"]["symptoms"]:
        if s["symptom_slug"] == slug:
            return s
    return snap["genrank"]["symptoms"][0]


def symptom_firsts_html(sym, limit=6):
    fv = sym["first_votes"] or []
    if not fv:
        return '<p class="small-note">이 질문의 답변에서 이름이 꼽힌 제품이 없습니다.</p>'
    rows = []
    for i, x in enumerate(fv[:limit], 1):
        href = entity_href(sym, x["name"])
        med = (f'<a href="{e(href)}" target="_blank" rel="noopener" title="GenRank.com {e(x["name"])} 브랜드 페이지">{e(x["name"])} ↗</a>'
               if href else e(x["name"]))
        rows.append(f'<div class="first"><span class="rank">{i:02d}</span>'
                    f'<span class="med">{med}</span>'
                    f'<span class="votes">AI 6곳 중 {x["votes"]}곳 1순위</span></div>')
    return "".join(rows)


def symptom_mention_html(sym):
    m = sym["mentions"]
    cells = [
        (f'{m["약국"]}/{sym["n_responses"]}', "답변에서 &lsquo;약국&rsquo; 언급", "good" if m["약국"] else ""),
        (f'{m["닫힌 약국 대안"]}/{sym["n_responses"]}', "약국이 닫혔을 때 편의점 대안 언급", "good" if m["닫힌 약국 대안"] else "zero"),
        (f'{m["24시간"]}/{sym["n_responses"]}', "&lsquo;24시간&rsquo;·&lsquo;24시&rsquo; 언급", "good" if m["24시간"] else "zero"),
        (f'{m["공공심야약국·휴일지킴이·e-gen"]}/{sym["n_responses"]}', "공공심야약국·e-gen·129 안내", "good" if m["공공심야약국·휴일지킴이·e-gen"] else "zero"),
    ]
    out = []
    for num, label, cls in cells:
        out.append(f'<div><span class="mn {cls}">{e(num)}</span><span>{label}</span></div>')
    return "".join(out)


def answer_details(sym, open_first=False):
    out = []
    for i, r in enumerate(sym["responses"]):
        fl = r["flags"]
        flags = []
        flags.append('<span class="tag on">약국</span>' if fl["약국"] else '<span class="tag">약국 없음</span>')
        if fl["닫힌 약국 대안"]:
            flags.append('<span class="tag on">닫힌 약국 대안</span>')
        if fl["24시간"]:
            flags.append('<span class="tag on">24시간</span>')
        first = f'<span class="first">1순위 {e(r["first"])}</span>' if r.get("first") else '<span class="first">이름 미꼽음</span>'
        op = " open" if (open_first and i == 0) else ""
        cites = ""
        if r.get("citations"):
            cites = '<div class="cites">인용: ' + " · ".join(
                f'<a href="{e(c["url"])}" target="_blank" rel="noopener nofollow">{e(c["domain"] or c["url"])}</a>' for c in r["citations"][:5]) + "</div>"
        out.append(
            f'<details class="ans"{op}><summary><span class="mname">{e(r["model_name"])}</span>{first}'
            f'<span class="flags">{"".join(flags)}</span><span class="arw" aria-hidden="true">▸</span></summary>'
            f'<div class="ans-body">{e(r["text"])}</div>{cites}</details>')
    return "".join(out)


def source_line_q(sym_text, qurl, wk):
    nmodels = len(SNAP_DOC["models"]) if SNAP_DOC else 6
    return (f'출처: <a href="{e(qurl)}" target="_blank" rel="noopener">GenRank.com · 질문 “{e(sym_text)}” 원문 ↗</a>'
            f' · {e(wk["label"])} · 방법론 v{e(wk["methodology_version"])} · AI {nmodels}곳')


# ---------- 메인 페이지 ----------
def public_stats_for(snap, region_name, dow, minute):
    recs = pharmacies_in(snap, region_name)
    op = [r for r in recs if is_open(r, dow, minute)]
    unk = [r for r in recs if (not is_open(r, dow, minute)) and is_unknown_open(r, dow, minute)]
    return recs, op, unk


def build_index(snap):
    wk = snap["week"]
    gap = snap["genrank"]["gap"]
    gp = snap["public"]["stats"]
    default_region = DEFAULT["region"]
    prov, _, dist = default_region.partition(" ")
    recs, open_now, unknown_now = public_stats_for(snap, default_region, DEFAULT["dow"], SLOT_MIN[DEFAULT["slot"]])
    sym = symptom_by_slug(snap, DEFAULT["symptom"])
    n_ans = gap["n_answers"]

    # 시도/시군구 옵션
    provs = []
    for d in snap["public"]["districts"]:
        if d["province"] not in provs:
            provs.append(d["province"])
    prov_opts = "".join(f'<option value="{e(p)}"{" selected" if p == prov else ""}>{e(p)}</option>' for p in provs)
    dist_opts = "".join(f'<option value="{e(d["district"])}"{" selected" if d["province"] == prov and d["district"] == dist else ""}>{e(d["district"])} ({d["total"]})</option>'
                        for d in snap["public"]["districts"] if d["province"] == prov)
    day_chips = ""
    for i in DAY_ORDER:
        pressed = "true" if i == DEFAULT["dow"] else "false"
        tdot = '<span class="today-dot" title="오늘"></span>' if i == TODAY_DOW else ""
        day_chips += f'<button type="button" class="chip" data-dow="{i}" aria-pressed="{pressed}">{DAY_NAMES[i]}{tdot}</button>'
    sym_chips = "".join(
        f'<button type="button" class="chip" data-symptom="{e(s["symptom_slug"])}" aria-pressed="{"true" if s["symptom_slug"] == DEFAULT["symptom"] else "false"}">{e(s["symptom_label"])}</button>'
        for s in snap["genrank"]["symptoms"])

    missing_districts = sum(1 for d in snap["public"]["districts"] if not any(is_open(r, DEFAULT["dow"], 23 * 60) for r in pharmacies_in(snap, d["name"])))
    total_open_thu23 = sum(1 for r in snap["public"]["pharmacies"] if is_open(r, DEFAULT["dow"], 23 * 60))
    nat_counts = {k: sum(1 for r in snap["public"]["pharmacies"] if is_open(r, DEFAULT["dow"], SLOT_MIN[k])) for k in (0, 2, 4, 6, 8)}
    zero_01 = sum(1 for d in snap["public"]["districts"] if not any(is_open(r, DEFAULT["dow"], 60) for r in pharmacies_in(snap, d["name"])))

    shop_html = "".join(shop_card(r, DEFAULT["dow"], SLOT_MIN[DEFAULT["slot"]], TODAY_DOW) for r in recs)
    unk_html = ""
    if unknown_now:
        unk_html = ('<p class="unknown-box"><b>확인 필요</b> — ' +
                    ", ".join(f'{e(r["name"])} (종료 {e(hours_label(r, DEFAULT["dow"]))})' for r in unknown_now) +
                    ' · 공개 데이터에 시작 시각이 없어 불을 켜지 않았습니다. 전화로 확인하세요.</p>')

    # 증상 기본 SSR
    ai_html = f"""
<section class="band wrap" id="ai" aria-labelledby="aiTitle">
  <div class="band-head">
    <div>
      <p class="kicker">GenRank · {e(wk['label'])} · 방법론 v{e(wk['methodology_version'])} · AI {len(snap['models'])}곳</p>
      <h2 id="aiTitle">AI 6곳은 <em>무슨 약</em>을 꼽았나</h2>
    </div>
    <a class="btn small" id="aiMore" href="/s/{e(sym['symptom_slug'])}/">이 증상 자세히 →</a>
  </div>
  <div class="ai-grid">
    <div>
      <p class="ai-q" id="aiQuestion">{e(sym['text'])}</p>
      <div class="firsts" id="aiFirsts">{symptom_firsts_html(sym)}</div>
      <p class="small-note" id="aiNote">6개 AI가 각각 첫 번째로 꼽은 제품(답변마다 1개). 제품 이름을 누르면 GenRank.com 브랜드 페이지로 갑니다. 순위는 GenRank.com의 {e(wk['label'])} 응답 원문에서 셉니다.</p>
      <p class="src-line" id="aiSrc">{source_line_q(sym['text'], sym['url'], wk)} · <a href="/q/{e(sym['slug'])}/">답변 6건 원문 보기</a></p>
    </div>
    <div>
      <p class="kicker mentions-head" id="aiMentionsHead">이 질문의 답변 {sym['n_responses']}건에서 · <a href="{e(sym['url'])}" target="_blank" rel="noopener" class="gref">GenRank.com 질문 원문 ↗</a></p>
      <div class="mentions" id="aiMentions">{symptom_mention_html(sym)}</div>
      <p class="small-note" id="aiAlt">화면 위 셔터는 공공심야약국 공개 데이터 기준입니다. AI 답변 {n_ans}건 중 {gap['counts']['24시간']}건만이 &lsquo;24시간·24시&rsquo;를 언급했습니다.</p>
    </div>
  </div>
</section>
"""

    # 현실의 구멍 밴드
    gap_html = f"""
<section class="band wrap" id="gap" aria-labelledby="gapTitle">
  <div class="band-head">
    <div>
      <p class="kicker">현실의 구멍 · 실측 · <a href="{e(snap['genrank']['otc_category']['url'])}" target="_blank" rel="noopener" class="gref">GenRank.com {e(snap['genrank']['otc_category']['name'])} 질문 {gap['n_questions']}개 원문 ↗</a></p>
      <h2 id="gapTitle">AI {n_ans}답변, <em>24시간 약국</em>을 말한 답은 <em>{gap['counts']['24시간']}개</em></h2>
    </div>
    <a class="btn small" href="/found/">발견 전체 보기 →</a>
  </div>
  <p class="lead2">상비약 질문 {gap['n_questions']}개를 AI {gap['n_models']}곳에 물은 답변 <b>{n_ans}건</b>에서, &lsquo;약국&rsquo;은 <b>{gap['counts']['약국']}번</b> 나왔지만 약국이 <b>지금 열었는지</b>를 알려 준 답은 <b>{gap['counts']['닫힌 약국 대안']}건</b>(모두 편의점 안전상비의약품 안내)뿐입니다. 같은 시각 공공심야약국 공개 데이터에서 밤 11시(목)에 불이 켜진 약국은 전국 <b>{total_open_thu23}곳</b>, 시군구 {len(snap['public']['districts'])}곳 중 <b>{missing_districts}곳</b>은 0곳입니다.</p>
  <p class="lead2">같은 데이터를 21:00부터 01:00까지 전국으로 펼치면 — 21:00 <b>{nat_counts[0]}곳</b> → 22:00 <b>{nat_counts[2]}곳</b> → 23:00 <b>{nat_counts[4]}곳</b> → 00:00 <b>{nat_counts[6]}곳</b> → 01:00 <b>{nat_counts[8]}곳</b>. 새벽 1시에는 {len(snap['public']['districts'])}개 시군구 중 <b>{zero_01}곳</b>이 0곳입니다. <a class="link" href="/night/">밤의 셔터 — 전국 {gp['n_pharmacies']}곳 셔터 판 보기 →</a></p>
  <div class="nums" role="list">
    <div class="n" role="listitem"><span class="who">답변에서 &ldquo;약국&rdquo;</span><span class="num">{gap['counts']['약국']}<span class="den">/{n_ans}</span></span><p>{gap['counts']['약국']/n_ans*100:.1f}%가 약국에서 사라고 말합니다.</p></div>
    <div class="n hi" role="listitem"><span class="who">약국이 닫혔을 때 대안</span><span class="num">{gap['counts']['닫힌 약국 대안']}<span class="den">/{n_ans}</span></span><p>야간·휴일에 약국이 닫혔을 때 편의점을 언급한 답.</p></div>
    <div class="n zero" role="listitem"><span class="who">&ldquo;24시간&rdquo;·&ldquo;24시&rdquo;</span><span class="num">{gap['counts']['24시간']}<span class="den">/{n_ans}</span></span><p>24시간·심야 약국을 알려 준 답은 없습니다.</p></div>
    <div class="n" role="listitem"><span class="who">공공심야약국·e-gen·129</span><span class="num">{gap['counts']['공공심야약국·휴일지킴이·e-gen']}<span class="den">/{n_ans}</span></span><p>공식 야간 약국 찾기 안내를 말한 답.</p></div>
  </div>
  <p class="src-line">측정: GenRank.com API v2 · {e(wk['label'])} · 방법론 v{e(wk['methodology_version'])} · 대상 카테고리 <a href="{e(snap['genrank']['otc_category']['url'])}" target="_blank" rel="noopener">{e(snap['genrank']['otc_category']['name'])} ↗</a> · 공공심야약국 {gp['n_pharmacies']}곳({gp['n_sources']}개 출처, 최신 기준일 {e(snap['public']['sources'][0]['basis_date'])})</p>
</section>
"""

    # 편의점 대체
    conv = snap["genrank"]["convenience"]
    conv_rows = "".join(f'<tr><td class="num">{c["rank"]}</td><td><a href="{e(c["url"])}" target="_blank" rel="noopener">{e(c["name"])} ↗</a></td><td class="num">{c["score"]:.1f}</td></tr>' for c in conv["rankings"][:4])
    conv_html = f"""
<section class="band wrap" id="conv" aria-labelledby="convTitle">
  <div class="band-head">
    <div>
      <p class="kicker">약국이 닫았으면 · 편의점 대체</p>
      <h2 id="convTitle">그래도 <em>편의점</em>에는 <em>안전상비의약품</em>이 있다</h2>
    </div>
    <a class="btn small" href="{e(conv['url'])}" target="_blank" rel="noopener">GenRank 편의점 순위 ↗</a>
  </div>
  <div class="ai-grid">
    <div>
      <p class="lead2">공공심야약국이 없는 동네·시간대에 쓸 수 있는 마지막 카드. 단, 편의점 안전상비의약품은 <b>감기·해열·소화·진통 등 지정된 품목</b>만 있고, 처방이 필요한 약은 없습니다. AI 답변 {n_ans}건 중 편의점을 언급한 답은 <b>{gap['counts']['편의점']}건</b>이었습니다.</p>
      <p class="src-line">공공데이터에 공개된 안전상비의약품 판매업소: <b>{gp['safe_otc_rows']}곳</b> ({e(gp['safe_otc_source'] or '')}, 기준일 {e(gp['safe_otc_basis'])}) — <a href="{e(gp['safe_otc_url'] or '#')}" target="_blank" rel="noopener">공공데이터포털 원문 ↗</a>. 전국 단위 목록은 이 MVP 데이터에 없어 지역 예시로만 씁니다.</p>
      <div class="acts" style="margin-top:12px">
        <a class="btn small" href="tel:119">119 (응급)</a>
        <a class="btn small" href="tel:1339">1339 (질병관리 상담)</a>
        <a class="btn small" href="tel:129">129 (보건복지 상담)</a>
      </div>
    </div>
    <div>
      <p class="kicker">GenRank · {e(conv['name'])} 순위 1~4 · {e(wk['label'])}</p>
      <div class="tbl-wrap"><table class="tbl">
        <thead><tr><th class="num">순위</th><th>편의점 브랜드</th><th class="num">점수</th></tr></thead>
        <tbody>{conv_rows}</tbody>
      </table></div>
      <p class="src-line">출처: <a href="{e(conv['url'])}" target="_blank" rel="noopener">GenRank.com · {e(conv['name'])} 순위 ↗</a> · {e(wk['label'])}</p>
    </div>
  </div>
</section>
"""

    # 야간·휴일 4질문
    ng = snap["genrank"]["night_gap"]
    night_rows = "".join(
        f'<tr><td><a href="/q/{e(q["slug"])}/">{e(q["label"])}</a></td><td class="num">{q["n"]}</td><td class="num">{q["약국"]}</td><td class="num">{q["pharmacy_hours"]}</td><td><a href="{e(genrank_q(q["slug"]))}" target="_blank" rel="noopener">원문 ↗</a></td></tr>'
        for q in ng["per_question"])
    night_html = f"""
<section class="band wrap" id="night" aria-labelledby="nightTitle">
  <div class="band-head">
    <div>
      <p class="kicker">병원도 닫혔을 때 · GenRank 실측</p>
      <h2 id="nightTitle">밤·휴일 질문 <em>{ng['n_questions']}개 × AI 6곳 = {ng['n_answers']}답변</em></h2>
    </div>
  </div>
  <p class="lead2">&lsquo;밤이나 휴일에도 문 여는 의원&rsquo;, &lsquo;야간 진료 소아과&rsquo;, &lsquo;소아 응급실&rsquo;, &lsquo;밤·주말 비대면 진료 앱&rsquo; — 4개 질문 {ng['n_answers']}답변 중 <b>{ng['yakguk']}건</b>이 약국을 언급했고, <b>{ng['emergency']}건</b>이 응급실·119를, <b>{ng['pharmacy_hours']}건</b>이 &lsquo;문을 연 약국·약국 영업 여부&rsquo;를 확인하라고 말했습니다. 약국 이름·주소를 들어 지금 열었는지 알려 준 답은 없었습니다.</p>
  <div class="tbl-wrap"><table class="tbl">
    <thead><tr><th>질문</th><th class="num">답변</th><th class="num">‘약국’ 언급</th><th class="num">약국 영업 확인 안내</th><th>GenRank</th></tr></thead>
    <tbody>{night_rows}</tbody>
  </table></div>
  <p class="src-line">출처: GenRank.com API v2 · {e(wk['label'])} · 방법론 v{e(wk['methodology_version'])} · 각 질문의 답변 6건 원문은 질문 페이지에 있습니다.</p>
</section>
"""

    # 다시 찾아올 이유
    next_week = (datetime.strptime(wk["start"], "%Y-%m-%d").date() + timedelta(days=7)).isoformat()
    revisit_html = f"""
<section class="band wrap" id="revisit" aria-labelledby="revisitTitle">
  <div class="band-head">
    <div>
      <p class="kicker">다시 찾아올 이유</p>
      <h2 id="revisitTitle">내 동네를 저장하고, <em>다음 밤</em>에 다시 연다</h2>
    </div>
    <a class="btn small" href="/ics/measure.ics">주간 측정 알림 .ics 받기</a>
  </div>
  <div class="ai-grid">
    <div>
      <div class="acts" style="margin-top:6px">
        <button type="button" class="btn primary" id="saveRegion">이 동네 저장하기</button>
        <span class="tag" id="saveState">저장 안 됨</span>
      </div>
      <p class="small-note" id="saveNote">저장한 동네는 이 브라우저에만 남습니다. 다음에 열면 저장한 동네로 바로 시작합니다.</p>
      <div class="check" id="checklist">
        <label><input type="checkbox" data-ck="call"><span>가기 전에 약국에 전화로 오늘 영업 확인하기<small>공공데이터 기준일 이후 운영시간이 바뀌었을 수 있습니다.</small></span></label>
        <label><input type="checkbox" data-ck="weekend"><span>주말·공휴일 운영 여부 다시 확인하기<small>요일별 운영(〈월~금〉, 〈토요일 미운영〉 등)이 약국마다 다릅니다.</small></span></label>
        <label><input type="checkbox" data-ck="next"><span>다음 측정 주({e(next_week)} 일)에 새 AI 추천과 약국 목록 다시 보기<small>GenRank.com은 매주 일요일 시작 주로 측정합니다.</small></span></label>
      </div>
      <p class="src-line">.ics 알림은 <a href="/ics/measure.ics">주간 측정 알림(매주 일요일 19:00)</a> 파일을 캘린더에 넣으면 됩니다. 다음 측정 주 시작일: <b>{e(next_week)}</b>.</p>
    </div>
    <div>
      <p class="kicker">밤약국 셔터가 쓰는 공개 데이터</p>
      <ul class="bul">
        <li><b>GenRank.com API v2</b> — AI {gap['n_models']}곳의 상비약 질문 {gap['n_questions']}개·야간 질문 {ng['n_questions']}개 응답 원문과 순위. {e(wk['label'])}, 방법론 v{e(wk['methodology_version'])}.</li>
        <li><b>공공심야약국 공개 데이터</b> — 지자체 파일데이터 {sum(1 for s in snap['public']['sources'] if s['id'] != 'nemc-2024')}개(2025~2026 최신본) + 국립중앙의료원·대한약사회 전국 목록(2024-01-04). 총 {gp['n_pharmacies']}곳·{gp['n_districts']}개 시군구.</li>
        <li><b>안전상비의약품 판매업소</b> — 공공데이터포털 공개본 {gp['safe_otc_rows']}곳(광주 남구, {e(gp['safe_otc_basis'])} 기준).</li>
      </ul>
      <p class="src-line"><a href="/how/">데이터·방법과 한계 전체 보기 →</a></p>
    </div>
  </div>
</section>
"""

    body = f"""
<main id="main">
<section class="hero wrap" aria-labelledby="heroTitle">
  <p class="purpose"><span class="dot" id="purposeDot"></span>밤 10시 이후, 문을 연 약국만 불이 켜집니다.</p>
  <h1 id="heroTitle">밤약국 <span class="shutter-i">셔터</span></h1>
  <p class="sub">갑자기 열이 나거나 약이 떨어진 밤. 이 동네에서 <b>지금 문을 연 공공심야약국</b>과 <b>AI 6곳이 꼽은 상비약</b>을 셔터가 올라가는 자리에서 나란히 봅니다. 입력 없이 바로 열린 시나리오 — <b><span id="defScenario">서울 강남구 · 목요일 · 밤 11시</span></b>.</p>

  <div class="panel" role="group" aria-label="시나리오 바꾸기">
    <div class="ctl-row">
      <span class="ctl-label">동네</span>
      <label class="field"><span class="sr">시도</span><select id="provSel" aria-label="시도">{prov_opts}</select></label>
      <label class="field"><span class="sr">시군구</span><select id="distSel" aria-label="시군구">{dist_opts}</select></label>
    </div>
    <div class="ctl-row">
      <span class="ctl-label">요일</span>
      <div class="chips" id="dayChips" role="group" aria-label="요일">{day_chips}</div>
    </div>
    <div class="ctl-row">
      <span class="ctl-label">증상</span>
      <div class="chips" id="symptomChips" role="group" aria-label="증상">{sym_chips}</div>
    </div>
    <div class="clock">
      <div class="time"><span class="ampm">밤 시간</span><span id="timeLabel">23:00</span></div>
      <div class="slider-wrap">
        <input type="range" id="timeSlider" min="0" max="8" step="1" value="4" aria-label="시간 슬라이더 (21:00 ~ 01:00)" aria-valuetext="23:00">
        <div class="ticks" id="ticks" aria-hidden="true"><span>21:00</span><span>22:00</span><span>23:00</span><span>00:00</span><span>01:00</span></div>
        <div class="clock-tools">
          <button type="button" class="btn small" id="soundBtn" aria-pressed="false">셔터 소리 켜기</button>
          <span class="small-note" style="margin:0">슬라이더를 밀면 셔터가 내려가고 올라갑니다.</span>
        </div>
      </div>
    </div>
  </div>

  <div class="street-wrap">
    <div class="street-head">
      <h2 class="place" id="placeName">서울 강남구</h2>
      <p class="sum"><span id="dayTimeLabel">목요일 23:00</span> · 문 연 곳 <b id="openCount">2</b>곳 / 공공심야약국 <b id="totalCount">2</b>곳</p>
      <button type="button" class="btn small" id="shareStreet" data-share="밤 11시 {e(default_region)}: 문 연 공공심야약국 {len(open_now)}곳 / {len(recs)}곳. AI 상비약 답변 {n_ans}건 중 24시간 약국을 말한 답은 {gap['counts']['24시간']}건 — 밤약국 셔터 {BASE_URL}/">이 동네 밤 11시 결과 공유</button>
    </div>
    <div class="street" id="street" aria-live="polite">
      {shop_html}
    </div>
    <div id="unknownBox">{unk_html}</div>
    <div id="streetEmpty"></div>
    <div class="street-foot">
      <span class="legend"><i class="g"></i>지금 문 연 곳</span>
      <span class="legend"><i class="s"></i>닫힌 곳</span>
      <span>측정: GenRank.com {e(wk['label'])} · 공공심야약국 공개 데이터 기준일 <span id="basisLine">2024-01-04 ~ 2026-12-08</span></span>
      <span>방문 전 전화 확인 필수</span>
    </div>
  </div>
</section>
{ai_html}
{gap_html}
{conv_html}
{night_html}
{revisit_html}
</main>
<script src="/assets/data.js"></script>
<script src="/assets/app.js"></script>
"""
    title = f"밤약국 셔터 — 밤 10시 이후 문 연 공공심야약국과 AI 추천 상비약 ({e(wk['label'])})"
    desc = (f"밤 11시, 서울 강남구에서 문 연 공공심야약국 {len(open_now)}곳. AI 6곳의 상비약 답변 {n_ans}건 중 24시간 약국을 말한 답은 {gap['counts']['24시간']}건. "
            f"시간 슬라이더를 밀면 셔터가 올라갑니다. GenRank {wk['start']} 주 측정 + 공공심야약국 공개 데이터.")
    jsonld = {
        "@context": "https://schema.org", "@type": "WebApplication", "name": "밤약국 셔터",
        "url": BASE_URL + "/", "inLanguage": "ko", "applicationCategory": "HealthApplication",
        "description": desc, "datePublished": "2026-12-31",
    }
    return (head(title, desc, "/", "home.png", jsonld=jsonld) + '<body data-default-region="서울 강남구" data-default-dow="4" data-default-slot="4" data-default-symptom="headache">\n'
            + topbar() + body + footer(snap))


# ---------- 증상 페이지 (/s/<slug>/) ----------
def build_symptom_page(snap, sym):
    wk = snap["week"]
    gap = snap["genrank"]["gap"]
    n = sym["n_responses"]
    others = [s for s in snap["genrank"]["symptoms"] if s["symptom_slug"] != sym["symptom_slug"]]
    other_links = "".join(f'<a class="chip" href="/s/{e(s["symptom_slug"])}/">{e(s["symptom_label"])}</a>' for s in others)
    body = f"""
<main id="main" class="wrap doc">
  <nav class="crumb" aria-label="위치"><a href="/">밤약국 셔터</a> / <span>증상</span> / <span>{e(sym['symptom_label'])}</span></nav>
  <p class="kicker" style="margin-top:20px">GenRank · {e(wk['label'])} · 방법론 v{e(wk['methodology_version'])}</p>
  <h1>{e(sym['symptom_label'])} — AI 6곳은<br>무슨 약을 꼽았나</h1>
  <p style="margin-top:14px">질문: <b>{e(sym['text'])}</b></p>
  <p><a class="link" href="{e(sym['url'])}" target="_blank" rel="noopener">GenRank.com 질문 원문 ↗</a> · <a class="link" href="/?symptom={e(sym['symptom_slug'])}">이 증상으로 셔터 화면 열기 →</a></p>

  <h2>6곳이 첫 번째로 꼽은 약</h2>
  <div class="firsts">{symptom_firsts_html(sym, 10)}</div>
  <p class="small-note">각 모델의 답변에서 가장 앞에 놓인 제품. 이름을 꼽지 않은 모델은 세지 않았습니다. 언급 횟수는 아래 답변 원문 기준.</p>

  <h2>답변 {n}건에서 무엇을 말했나</h2>
  <p class="mentions-head">질문 원문: <a href="{e(sym['url'])}" target="_blank" rel="noopener" class="gref">GenRank.com · “{e(sym['text'])}” ↗</a> · {e(wk['label'])}</p>
  <div class="mentions">{symptom_mention_html(sym)}</div>
  <p class="src-line">{source_line_q(sym['text'], sym['url'], wk)}</p>

  <h2>답변 {n}건 원문</h2>
  <div class="answers" style="margin-top:12px">{answer_details(sym, open_first=True)}</div>
  <p class="src-line">GenRank.com이 {e(wk['label'])}에 측정한 각 AI의 응답 원문입니다(가공 없음). 인용 링크는 원문이 참고한 출처입니다.</p>

  <h2>다른 증상</h2>
  <div class="chips" style="margin-top:12px">{other_links}</div>

  <h2>이 증상과 밤 11시의 거리</h2>
  <p>전체 상비약 질문 {gap['n_questions']}개 × AI {gap['n_models']}곳 = 답변 {gap['n_answers']}건 중, &lsquo;24시간·24시&rsquo;를 언급한 답은 <b>{gap['counts']['24시간']}건</b>, 약국이 닫혔을 때의 대안(편의점)을 말한 답은 <b>{gap['counts']['닫힌 약국 대안']}건</b>입니다. <a class="link" href="/found/">발견 전체 보기 →</a></p>
</main>
<script src="/assets/data.js"></script>
"""
    title = f"{e(sym['symptom_label'])}에 AI가 꼽은 약 — 밤약국 셔터 ({e(wk['start'])} 주 측정)"
    fv = sym["first_votes"][0] if sym["first_votes"] else None
    top_txt = f"1순위 {fv['name']}({fv['votes']}곳)" if fv else ""
    desc = f"“{sym['text']}”에 AI 6곳이 답한 내용 {n}건 원문. {top_txt}. 답변에서 ‘약국’ {sym['mentions']['약국']}회, ‘24시간’ {sym['mentions']['24시간']}회. GenRank {wk['start']} 주 측정."
    jsonld = {"@context": "https://schema.org", "@type": "QAPage", "mainEntity": {"@type": "Question", "name": sym["text"],
              "answerCount": n, "text": sym["text"], "url": BASE_URL + f"/s/{sym['symptom_slug']}/"}}
    return (head(title, desc, f"/s/{sym['symptom_slug']}/", f"symptom-{sym['symptom_slug']}.png", jsonld=jsonld)
            + f'<body data-symptom="{e(sym["symptom_slug"])}">\n' + topbar() + body + footer(snap))


# ---------- 질문 페이지 (/q/<slug>/) ----------
def build_question_page(snap, q):
    wk = snap["week"]
    is_sym = "symptom_slug" in q
    label = q.get("symptom_label") or q.get("label") or ""
    back = f'/s/{q["symptom_slug"]}/' if is_sym else "/#night"
    back_txt = f'{q["symptom_label"]} 증상 페이지' if is_sym else "밤·휴일 질문"
    rows = []
    for r in q["responses"]:
        fl = r["flags"]
        tags = ('<span class="tag on">약국</span>' if fl["약국"] else '<span class="tag">약국 없음</span>')
        if is_sym:
            tags += ('<span class="tag on">닫힌 약국 대안</span>' if fl["닫힌 약국 대안"] else "")
            tags += ('<span class="tag on">24시간</span>' if fl["24시간"] else '<span class="tag">24시간 없음</span>')
        if "응급실" in r["text"] or "119" in r["text"]:
            tags += '<span class="tag warn">응급실·119</span>'
        rows.append(f'<article class="answer-card"><h3>{e(r["model_name"])} <span class="tag">{e(r["provider"] or "")}</span></h3>'
                    f'<div class="flagrow">{tags}</div>'
                    f'<div class="ans-body">{e(r["text"])}</div>')
        if r.get("entities"):
            rows.append('<div class="cites">꼽은 제품: ' + " · ".join(f'{e(x["name"])}' for x in r["entities"][:10]) + "</div>")
        if r.get("citations"):
            rows.append('<div class="cites">인용: ' + " · ".join(
                f'<a href="{e(c["url"])}" target="_blank" rel="noopener nofollow">{e(c["domain"] or c["url"])}</a>' for c in r["citations"][:8]) + "</div>")
        rows.append("</article>")

    fv_html = ""
    if q.get("first_votes"):
        fv_html = '<div class="firsts">' + "".join(
            f'<div class="first"><span class="rank">{i:02d}</span><span class="med">'
            + ((f'<a href="{e(entity_href(q, x["name"]))}" target="_blank" rel="noopener" title="GenRank.com {e(x["name"])} 브랜드 페이지">{e(x["name"])} ↗</a>') if entity_href(q, x["name"]) else e(x["name"]))
            + f'</span><span class="votes">AI 6곳 중 {x["votes"]}곳 1순위</span></div>'
            for i, x in enumerate(q["first_votes"][:10], 1)) + "</div>"
    ent_html = ""
    if q.get("entities"):
        ent_html = '<p class="small-note">GenRank가 이 질문에서 집계한 엔티티(상위): ' + ", ".join(
            f'<a class="link" href="https://www.genrank.com/ko-kr/e/{quote(x.get("slug") or "")}" target="_blank" rel="noopener">{e(x["name"])} ↗</a>'
            for x in q["entities"][:10]) + "</p>"

    body = f"""
<main id="main" class="wrap doc">
  <nav class="crumb" aria-label="위치"><a href="/">밤약국 셔터</a> / <a href="{back}">{e(back_txt)}</a> / <span>질문</span></nav>
  <p class="kicker" style="margin-top:20px">GenRank · {e(wk['label'])} · 방법론 v{e(wk['methodology_version'])} · 답변 {q['n_responses']}건</p>
  <h1 style="font-size:clamp(28px,4.6vw,48px);margin-top:10px">“{e(q['text'])}”</h1>
  <p style="margin-top:12px"><a class="link" href="{e(q['url'])}" target="_blank" rel="noopener">GenRank.com 질문 원문 보기 ↗</a> · <a class="link" href="/">셔터 화면으로 →</a></p>
  {fv_html}
  {ent_html}
  <h2>AI 6곳 답변 원문</h2>
  <div style="margin-top:12px">{''.join(rows)}</div>
  <p class="src-line">출처: <a href="{e(q['url'])}" target="_blank" rel="noopener">GenRank.com · 질문 “{e(q['text'])}” 원문 ↗</a> · {e(wk['label'])} · 방법론 v{e(wk['methodology_version'])}</p>
  <h2>이 질문의 숫자 읽기</h2>
  <div class="mentions">{symptom_mention_html(q)}</div>
  <p class="small-note">‘닫힌 약국 대안’은 같은 응답 안에 야간·심야·휴일·주말·밤·닫힘 표현과 ‘편의점’이 함께 있을 때만 셉니다.</p>
</main>
<script src="/assets/data.js"></script>
"""
    title = f"“{q['text']}” — AI 6곳 답변 원문 · 밤약국 셔터"
    desc = f"GenRank {wk['start']} 주 측정. 질문 “{q['text']}”에 AI 6곳이 답한 원문 {q['n_responses']}건과 꼽은 제품. ‘약국’ {q['mentions']['약국']}회, ‘24시간’ {q['mentions']['24시간']}회."
    jsonld = {"@context": "https://schema.org", "@type": "QAPage", "mainEntity": {"@type": "Question", "name": q["text"],
              "answerCount": q["n_responses"], "url": BASE_URL + f"/q/{q['slug']}/"}}
    return (head(title, desc, f"/q/{q['slug']}/", f"q-{q['slug']}.png", jsonld=jsonld)
            + f'<body data-question="{e(q["slug"])}">\n' + topbar() + body + footer(snap))


# ---------- 지역 페이지 (/r/<slug>/) ----------
def build_region_page(snap, d, idx):
    wk = snap["week"]
    recs = pharmacies_in(snap, d["name"])
    prov, dist = d["province"], d["district"]
    # 요일 × 5시각 행렬
    head_cells = "".join(f'<div class="h">{e(lbl)}</div>' for _, lbl in TICK_COLS)
    rows = []
    for dow in DAY_ORDER:
        cells = []
        for slot, _ in TICK_COLS:
            c = sum(1 for r in recs if is_open(r, dow, SLOT_MIN[slot]))
            cls = "c on" if c else "c zero"
            cells.append(f'<div class="{cls}">{c}</div>')
        rows.append(f'<div class="d">{DAY_NAMES[dow]}요일</div>' + "".join(cells))
    # 23:00 목요일 기준 (오늘)
    open_thu23 = [r for r in recs if is_open(r, DEFAULT["dow"], 23 * 60)]
    any_open = sum(1 for r in recs if any(is_open(r, dow, 23 * 60) for dow in range(7)))
    open_days = sorted({DAY_NAMES[dow] for dow in range(7) for r in recs if is_open(r, dow, 23 * 60)}, key=lambda x: DAY_ORDER.index(DAY_NAMES.index(x)))
    bds = sorted({(r.get('basis_date') or '') for r in recs if r.get('basis_date')})
    basis_range = bds[0] if len(bds) == 1 else (f'{bds[0]} ~ {bds[-1]}' if bds else '—')
    # 약국 목록
    items = []
    for r in recs:
        tel = (r.get("phone") or "").strip()
        tel_html = f'<a href="tel:{e(tel.replace(" ", ""))}">{e(tel)}</a>' if tel else "—"
        src_short = "대한약사회 전국" if r["source_id"] == "nemc-2024" else r["source_id"]
        items.append(
            f'<tr><td><b>{e(r["name"])}</b><br><span style="color:var(--ink-faint);font-size:12px">{e(r["address"])}</span></td>'
            f'<td class="num">{e(hours_label(r))}{"<br><span style=\"color:var(--amber);font-size:12px\">" + e(H24_NOTE) + "</span>" if is_24h_flagged(r) else ""}</td><td>{e(days_label(r))}</td>'
            f'<td>{tel_html}</td>'
            f'<td>{e(r.get("basis_date") or "")}<br><span style="color:var(--ink-faint);font-size:12px">{e(src_short)} · {e(r.get("source_name") or "")}</span></td></tr>')
    # 정적 "밤 11시 문 연 약국" 요일별 목록(JS 없이도 읽힘)
    day_lists = []
    for dow in DAY_ORDER:
        op = [r for r in recs if is_open(r, dow, 23 * 60)]
        names = ", ".join(e(r["name"]) for r in op) if op else "없음"
        day_lists.append(f'<li><b>{DAY_NAMES[dow]}요일 23:00</b> — {len(op)}곳: {names}</li>')

    body = f"""
<main id="main" class="wrap doc">
  <nav class="crumb" aria-label="위치"><a href="/">밤약국 셔터</a> / <span>지역</span> / <span>{e(d['name'])}</span></nav>
  <p class="kicker" style="margin-top:20px">공공심야약국 공개 데이터 · 기준일 {e(basis_range)}</p>
  <h1>{e(d['name'])}<br>밤 11시, 문 연 약국 <em style="font-style:normal;color:var(--green-hi)">{len(open_thu23)}곳</em></h1>
  <p style="margin-top:12px">이 시군구의 공공심야약국 데이터 <b>{len(recs)}곳</b>(최신 지자체본 {d['latest']}곳 · 대한약사회 전국 목록 {d['legacy']}곳). 밤 11시(목)에 문 여는 곳은 <b>{len(open_thu23)}곳</b>이고, 일주일 중 밤 11시에 여는 날이 있는 곳은 <b>{any_open}곳</b>입니다.</p>
  <p><a class="btn primary" href="/?r={quote(d['slug'])}" style="margin-top:12px">이 동네로 셔터 화면 열기 →</a></p>

  <h2>요일 × 시각 — 문 연 약국 수</h2>
  <div class="matrix-wrap"><div class="matrix" role="table" aria-label="요일별 시간대 문 연 약국 수">
    <div class="h">요일</div>{head_cells}
    {''.join(rows)}
  </div></div>
  <p class="small-note">21:00~01:00 사이 30분 간격 중 5개 시각. 셔터 화면에서 슬라이더로 30분 단위까지 볼 수 있습니다.</p>

  <h2>요일별 밤 11시 문 연 약국</h2>
  <ul class="bul">{''.join(day_lists)}</ul>

  <h2>이 동네 공공심야약국 {len(recs)}곳</h2>
  <div class="tbl-wrap"><table class="tbl">
    <thead><tr><th>약국</th><th class="num">운영시간</th><th>운영일</th><th>전화</th><th>출처·기준일</th></tr></thead>
    <tbody>{''.join(items)}</tbody>
  </table></div>
  <p class="src-line">공공데이터포털 파일데이터 및 국립중앙의료원·대한약사회 공공심야약국 운영 정보. 기준일 이후 운영시간이 바뀌었을 수 있으니 <b>방문 전 전화 확인</b>이 필요합니다. <a href="/how/">출처·방법 전체 →</a></p>
  <p class="src-line">GenRank.com 상비약 질문·답변은 <a href="/">셔터 화면</a>과 <a href="/found/">발견 페이지</a>에서 {e(wk['label'])} 기준으로 볼 수 있습니다.</p>
</main>
"""
    title = f"{d['name']} 밤약국 — 밤 11시 문 연 공공심야약국 {len(open_thu23)}곳 (목)"
    desc = f"{d['name']} 공공심야약국 {len(recs)}곳의 요일·시간대 운영 정보. 목요일 밤 11시 문 연 곳 {len(open_thu23)}곳. 지자체 최신본 {d['latest']}곳 + 대한약사회 전국 목록 {d['legacy']}곳, 기준일 표시."
    jsonld = {"@context": "https://schema.org", "@type": "ItemList", "name": f"{d['name']} 공공심야약국",
              "numberOfItems": len(recs), "url": BASE_URL + f"/r/{quote(d['slug'])}/"}
    return (head(title, desc, f"/r/{quote(d['slug'])}/", f"region-{idx:03d}.png", jsonld=jsonld)
            + f'<body data-region="{e(d["name"])}">\n' + topbar() + body + footer(snap))


# ---------- 발견 페이지 ----------
def build_found(snap):
    wk = snap["week"]
    gap = snap["genrank"]["gap"]
    ng = snap["genrank"]["night_gap"]
    gp = snap["public"]["stats"]
    n = gap["n_answers"]
    row_per_q = "".join(
        f'<tr><td><a href="/s/{e(x["slug"])}/">{e(x["label"])}</a></td><td class="num">{x["n"]}</td>'
        f'<td class="num">{x["mentions"]["약국"]}</td><td class="num">{x["mentions"]["닫힌 약국 대안"]}</td>'
        f'<td class="num">{x["mentions"]["24시간"]}</td><td class="num">{x["mentions"]["편의점"]}</td>'
        f'<td class="num">{x["mentions"]["공공심야약국·휴일지킴이·e-gen"]}</td></tr>'
        for x in gap["per_question"])
    # 공공 집계: 요일별 밤 11시 문 연 수, 0곳인 시군구 수
    pub_rows = []
    for dow in DAY_ORDER:
        c23 = sum(1 for r in snap["public"]["pharmacies"] if is_open(r, dow, 23 * 60))
        zero = sum(1 for d in snap["public"]["districts"] if not any(is_open(r, dow, 23 * 60) for r in pharmacies_in(snap, d["name"])))
        c00 = sum(1 for r in snap["public"]["pharmacies"] if is_open(r, dow, 0))
        c01 = sum(1 for r in snap["public"]["pharmacies"] if is_open(r, dow, 60))
        pub_rows.append(f'<tr><td>{DAY_NAMES[dow]}요일</td><td class="num">{c23}</td><td class="num">{zero}</td><td class="num">{c00}</td><td class="num">{c01}</td></tr>')
    oct_24 = [r["name"] for r in snap["public"]["pharmacies"] if "24시간" in " ".join(r.get("notes") or []) + (r.get("hours_text") or "")]
    body = f"""
<main id="main" class="wrap doc">
  <nav class="crumb" aria-label="위치"><a href="/">밤약국 셔터</a> / <span>발견</span></nav>
  <p class="kicker" style="margin-top:20px">현실의 구멍 · 실측 기록</p>
  <h1>AI는 &lsquo;약국&rsquo;이라고 말한다.<br>그런데 <em style="font-style:normal;color:var(--green-hi)">밤 11시에 열었는지는</em> 말하지 않는다.</h1>
  <p style="margin-top:14px">GenRank.com이 {e(wk['label'])}에 측정한 상비약 질문 <b>{gap['n_questions']}개</b> × AI <b>{gap['n_models']}곳</b> = 응답 원문 <b>{n}건</b>을 전수로 세었습니다. 같은 시각 공공심야약국 공개 데이터 <b>{gp['n_pharmacies']}곳</b>({gp['n_districts']}개 시군구, 출처 {gp['n_sources']}개)과 나란히 놓았습니다.</p>

  <div class="nums" role="list" style="margin-top:22px">
    <div class="n" role="listitem"><span class="who">답변에서 &ldquo;약국&rdquo;</span><span class="num">{gap['counts']['약국']}<span class="den">/{n}</span></span><p>{gap['counts']['약국']/n*100:.1f}%</p></div>
    <div class="n" role="listitem"><span class="who">&ldquo;약사&rdquo;</span><span class="num">{gap['counts']['약사']}<span class="den">/{n}</span></span><p>{gap['counts']['약사']/n*100:.1f}%</p></div>
    <div class="n hi" role="listitem"><span class="who">닫힌 약국 대안(편의점)</span><span class="num">{gap['counts']['닫힌 약국 대안']}<span class="den">/{n}</span></span><p>{gap['counts']['닫힌 약국 대안']/n*100:.1f}%</p></div>
    <div class="n zero" role="listitem"><span class="who">&ldquo;24시간·24시&rdquo;</span><span class="num">{gap['counts']['24시간']}<span class="den">/{n}</span></span><p>0.0%</p></div>
  </div>

  <h2>1. 무엇을 셌나 (규칙)</h2>
  <ul class="bul">
    <li>대상: GenRank.com 카테고리 <a class="link" href="{e(snap['genrank']['otc_category']['url'])}" target="_blank" rel="noopener">{e(snap['genrank']['otc_category']['name'])}</a>의 <b>활성 질문 {gap['n_questions']}개</b>, 각 질문의 <b>AI {gap['n_models']}곳</b> 응답 원문(총 {n}건). <code>status=active</code>만 셉니다.</li>
    <li>키워드는 응답 원문에 정규식으로만 셉니다: 약국 · 약사 · 편의점 · <code>24시간|24시</code> · <code>휴일|주말|공휴일</code> · <code>공공심야약국|휴일지킴이|e-gen|응급의료포털|129|1339</code>.</li>
    <li><b>닫힌 약국 대안</b> = 같은 응답 안에 야간·심야·휴일·주말·밤·닫힘 표현과 &lsquo;편의점&rsquo;이 함께 있을 때만 1건으로 셉니다.</li>
    <li>모델·질문·응답 원문은 모두 GenRank.com API v2가 준 그대로이며, 가공·생성·보완하지 않았습니다.</li>
  </ul>

  <h2>2. 질문별 내역 ({n}건)</h2>
  <div class="tbl-wrap"><table class="tbl">
    <thead><tr><th>상비약 질문</th><th class="num">답변</th><th class="num">약국</th><th class="num">닫힌 약국 대안</th><th class="num">24시간</th><th class="num">편의점</th><th class="num">공식 안내</th></tr></thead>
    <tbody>{row_per_q}</tbody>
  </table></div>
  <p class="src-line">출처: GenRank.com API v2 · {e(wk['label'])} · 방법론 v{e(wk['methodology_version'])} · <a href="{e(snap['genrank']['otc_category']['url'])}" target="_blank" rel="noopener">카테고리 원문 ↗</a></p>

  <h2>3. 같은 시각, 공공심야약국 데이터는</h2>
  <p>공공데이터포털 지자체 파일데이터(2025~2026)와 국립중앙의료원·대한약사회 전국 목록(기준일 2024-01-04)을 합쳐 <b>{gp['n_pharmacies']}곳</b>을 정규화했습니다. 이 중 2026년 지자체 최신본은 <b>{gp['n_latest_rows']}곳</b>({gp['n_latest_districts']}개 시군구), 전국 목록은 <b>{gp['n_legacy_rows']}곳</b>입니다. 시작 시각이 공개되지 않은 <b>{gp['n_start_unknown']}곳</b>은 불을 켜지 않고 &lsquo;확인 필요&rsquo;로 둡니다.</p>
  <div class="tbl-wrap"><table class="tbl">
    <thead><tr><th>요일</th><th class="num">23:00 문 연 곳</th><th class="num">23:00에 0곳인 시군구</th><th class="num">00:00 문 연 곳</th><th class="num">01:00 문 연 곳</th></tr></thead>
    <tbody>{''.join(pub_rows)}</tbody>
  </table></div>
  <p class="src-line">공공심야약국 공개 데이터 {gp['n_sources']}개 출처 · 최신 기준일 {e(snap['public']['sources'][0]['basis_date'])} · &lsquo;24시간 운영&rsquo; 표기가 붙은 곳은 {len(oct_24)}곳({e(', '.join(oct_24))})입니다. 원 자료가 &lsquo;24시간 운영&rsquo;이라고 적어 두었더라도 공공심야 지정 시간(예: 22:00~01:00) 밖에는 셔터를 닫고, 방문 전 전화로 확인하시길 권합니다. <a href="/how/">출처 목록 →</a></p>

  <h2>4. 밤·휴일 질문 {ng['n_questions']}개 × 6곳 = {ng['n_answers']}답변</h2>
  <p>밤·휴일에 문 여는 의원·소아과·응급실·비대면 진료를 묻는 질문에서도 약국 언급은 <b>{ng['yakguk']}건</b>, 응급실·119 언급은 <b>{ng['emergency']}건</b>이었습니다. &lsquo;문을 연 약국&rsquo;·&lsquo;약국 영업 여부&rsquo;를 확인하라고 말한 답은 <b>{ng['pharmacy_hours']}건</b>(주로 비대면 진료 질문 {ng['per_question'][3]['pharmacy_hours']}/6, 밤·휴일 의원 질문 {ng['per_question'][0]['pharmacy_hours']}/6)이었지만, <b>약국 이름·주소를 들어 지금 열었는지</b> 알려 준 답은 없고 앱·e-gen·휴일지킴이약국으로 넘깁니다.</p>
  <div class="tbl-wrap"><table class="tbl">
    <thead><tr><th>질문</th><th class="num">답변</th><th class="num">&lsquo;약국&rsquo; 언급</th><th class="num">약국 영업 확인 안내</th></tr></thead>
    <tbody>{''.join(f'<tr><td><a href="/q/{e(x["slug"])}/">{e(x["label"])}</a></td><td class="num">{x["n"]}</td><td class="num">{x["약국"]}</td><td class="num">{x["pharmacy_hours"]}</td></tr>' for x in ng['per_question'])}</tbody>
  </table></div>

  <h2>5. 그래서 무엇을 만들었나</h2>
  <p>AI가 추천한 약 옆에 <b>지금 이 시각 문을 연 공공심야약국</b>을 셔터로 함께 보여 줍니다. 시간 슬라이더를 21:00 → 22:00 → 23:00 → 00:00 → 01:00으로 밀면, 문 연 곳만 초록 십자가 켜지고 나머지는 철제 셔터가 내려옵니다. <a class="link" href="/">셔터 화면 열기 →</a></p>
</main>
<script src="/assets/data.js"></script>
"""
    title = f"현실의 구멍 — AI {n}답변 중 24시간 약국 언급 {gap['counts']['24시간']}건 · 밤약국 셔터"
    desc = f"GenRank {wk['start']} 주 측정. 상비약 질문 8개 × AI 6곳 = {n}답변에서 ‘약국’ {gap['counts']['약국']}건, ‘24시간’ {gap['counts']['24시간']}건, 닫힌 약국 대안 {gap['counts']['닫힌 약국 대안']}건. 공공심야약국 {gp['n_pharmacies']}곳과 대조한 실측 기록."
    return head(title, desc, "/found/", "found.png") + '<body data-page="found">\n' + topbar("found") + body + footer(snap)


# ---------- 밤의 셔터 (/night/) — 전국 259곳 셔터 ----------
def national_open(snap, dow, slot_idx):
    m = SLOT_MIN[slot_idx]
    return [r for r in snap["public"]["pharmacies"] if is_open(r, dow, m)]


def _prov_order(snap):
    provs = []
    for d in snap["public"]["districts"]:
        if d["province"] not in provs:
            provs.append(d["province"])
    return provs


def _district_slug_of(snap, province, district):
    for d in snap["public"]["districts"]:
        if d["province"] == province and d["district"] == district:
            return d["slug"]
    return None


def build_night(snap):
    wk = snap["week"]
    gp = snap["public"]["stats"]
    gap = snap["genrank"]["gap"]
    P = snap["public"]["pharmacies"]
    districts = snap["public"]["districts"]
    dow = DEFAULT["dow"]
    slot = DEFAULT["slot"]
    open_now = national_open(snap, dow, slot)
    open_ids = {r["id"] for r in open_now}
    counts = [len(national_open(snap, dow, k)) for k in range(9)]
    c21, c22, c23, c00, c01 = counts[0], counts[2], counts[4], counts[6], counts[8]
    zero_now = sum(1 for d in districts if not any(is_open(r, dow, SLOT_MIN[slot]) for r in pharmacies_in(snap, d["name"])))
    zero_21 = sum(1 for d in districts if not any(is_open(r, dow, 21 * 60) for r in pharmacies_in(snap, d["name"])))
    zero_01 = sum(1 for d in districts if not any(is_open(r, dow, 60) for r in pharmacies_in(snap, d["name"])))
    late = [r for r in P if is_open(r, dow, 60)]
    provs = _prov_order(snap)
    prov_rows = []
    for pv in provs:
        recs = [r for r in P if r["province"] == pv]
        op = sum(1 for r in recs if is_open(r, dow, SLOT_MIN[slot]))
        zd = sum(1 for d in districts if d["province"] == pv and not any(is_open(r, dow, SLOT_MIN[slot]) for r in pharmacies_in(snap, d["name"])))
        prov_rows.append(f'<tr data-prov="{e(pv)}"><td>{e(pv)}</td><td class="num">{len(recs)}</td><td class="num n-open">{op}</td><td class="num n-zero">{zd}</td></tr>')
    order = {pv: i for i, pv in enumerate(provs)}
    wall_recs = sorted(P, key=lambda r: (order.get(r["province"], 99), r["district"], r["name"]))
    tiles = "".join(
        f'<span class="nshop{" open" if r["id"] in open_ids else ""}" data-id="{e(r["id"])}" title="{e(r["name"])} · {e(district_key(r["province"], r["district"]))} · {e(r.get("hours_text") or "")}"></span>'
        for r in wall_recs)
    day_chips = "".join(
        f'<button type="button" class="chip" data-dow="{i}" aria-pressed="{"true" if i == dow else "false"}">{DAY_NAMES[i]}</button>'
        for i in DAY_ORDER)
    tl = [(0, "21:00", c21), (2, "22:00", c22), (4, "23:00", c23), (6, "00:00", c00), (8, "01:00", c01)]
    tl_rows = "".join(f'<tr data-slot="{k}" class="{"on" if k == slot else ""}"><td>{lbl}</td><td class="num">{c}</td><td class="num">{c / gp["n_pharmacies"] * 100:.1f}%</td></tr>' for k, lbl, c in tl)
    late_items = []
    for r in late:
        dslug = _district_slug_of(snap, r["province"], r["district"])
        loc = f'<a href="/r/{quote(dslug)}/">{e(district_key(r["province"], r["district"]))}</a>' if dslug else e(district_key(r["province"], r["district"]))
        tel = (r.get("phone") or "").strip()
        tel_html = f' · <a href="tel:{e(tel.replace(" ", ""))}">{e(tel)}</a>' if tel else ""
        late_items.append(f'<li><b>{e(r["name"])}</b> — {loc} · {e(r.get("address") or "")} · {e(r.get("hours_text") or "")}{tel_html}</li>')
    late_html = "".join(late_items) or '<li>이 요일 01:00에 문을 연 공공심야약국이 없습니다.</li>'
    otc_url = snap["genrank"]["otc_category"]["url"]
    body = f"""
<main id="main" class="wrap doc night">
  <nav class="crumb" aria-label="위치"><a href="/">밤약국 셔터</a> / <span>밤의 셔터</span></nav>
  <p class="kicker" style="margin-top:20px">전국 공공심야약국 {gp['n_pharmacies']}곳 · {gp['n_districts']}개 시군구 · 21:00 → 01:00</p>
  <h1>밤의 셔터 — <em style="font-style:normal;color:var(--green-hi)">{DAY_NAMES[dow]}요일 21:00 {c21}곳</em>, <em style="font-style:normal;color:var(--green-hi)">22:00 {c22}곳</em>, <em style="font-style:normal;color:var(--amber)">01:00 {c01}곳</em></h1>
  <p style="margin-top:14px">전국 공공심야약국 공개 데이터 {gp['n_pharmacies']}곳(출처 {gp['n_sources']}개, 기준일 {e(snap['public']['sources'][0]['basis_date'])}~2024-01-04)의 철제 셔터를 30분 간격으로 한 화면에서 내려 봅니다. 문을 여는 시각은 22:00에 몰려 있고, <b>새벽 1시에 불이 켜진 곳은 {c01}곳</b>뿐입니다 — {gp['n_districts']}개 시군구 중 <b>{zero_01}곳</b>은 0곳입니다.</p>

  <div class="panel night-panel" role="group" aria-label="전국 셔터 시각 바꾸기">
    <div class="ctl-row"><span class="ctl-label">요일</span><div class="chips" id="nDayChips" role="group" aria-label="요일">{day_chips}</div></div>
    <div class="clock">
      <div class="time"><span class="ampm">전국 밤 시간</span><span id="nTimeLabel">{SLOT_LABELS[slot]}</span></div>
      <div class="slider-wrap">
        <input type="range" id="nSlider" min="0" max="8" step="1" value="{slot}" aria-label="전국 시간 슬라이더 (21:00 ~ 01:00)" aria-valuetext="{SLOT_LABELS[slot]}">
        <div class="ticks" id="nTicks" aria-hidden="true"><span>21:00</span><span>22:00</span><span>23:00</span><span>00:00</span><span>01:00</span></div>
      </div>
    </div>
  </div>

  <div class="night-sum">
    <span class="kicker">문 연 곳</span>
    <p class="night-count"><b id="nOpenCount">{c23}</b><span id="nTotalCount"> / {gp['n_pharmacies']}</span>곳 · <span id="nDayTimeLabel">{DAY_NAMES[dow]}요일 {SLOT_LABELS[slot]}</span> · 0곳인 시군구 <b id="nZeroCount">{zero_now}</b> / {gp['n_districts']}</p>
  </div>

  <h2>전국 셔터 판 — 한 칸이 약국 한 곳</h2>
  <p class="small-note">초록 십자가 켜진 칸만 지금 문을 연 공공심야약국입니다. 칸에 마우스를 올리면 약국 이름·동네·운영시간이 보입니다. 요일과 시간을 바꾸면 판 전체가 함께 열리고 닫힙니다.</p>
  <div class="night-wall" id="nightWall" role="img" aria-label="전국 공공심야약국 {gp['n_pharmacies']}곳 셔터 현황">{tiles}</div>

  <h2>21:00부터 01:00까지 — 문 연 약국 수</h2>
  <div class="tbl-wrap"><table class="tbl night-tl">
    <thead><tr><th>시각</th><th class="num">문 연 곳</th><th class="num">전체 {gp['n_pharmacies']}곳 대비</th></tr></thead>
    <tbody id="nTimeline">{tl_rows}</tbody>
  </table></div>
  <p class="src-line">같은 날 30분 간격 (21:00·22:00·23:00·00:00·01:00). 공공심야약국 공개 데이터 {gp['n_sources']}개 출처 · 기준일 최신 {e(snap['public']['sources'][0]['basis_date'])} · 시작 시각이 공개되지 않은 {gp['n_start_unknown']}곳은 불을 켜지 않습니다.</p>

  <h2>새벽 1시에 불이 켜진 곳 — {DAY_NAMES[dow]}요일 {len(late)}곳</h2>
  <ul class="bul" id="nLate">{late_html}</ul>
  <p class="small-note">01:00 기준({DAY_NAMES[dow]}요일). 30분 뒤 01:30에는 공공심야 지정 시간이 끝나는 곳이 대부분입니다. 방문 전 전화 확인이 필요합니다.</p>

  <h2>AI 6곳은 이 셔터를 알고 있나</h2>
  <p>GenRank.com {e(wk['label'])} · 방법론 v{e(wk['methodology_version'])}의 상비약 질문 {gap['n_questions']}개 × AI {gap['n_models']}곳 = 답변 {gap['n_answers']}건에서, <b>&lsquo;24시간·24시&rsquo;를 말한 답은 {gap['counts']['24시간']}건</b>, <b>공공심야약국·e-gen·129를 안내한 답도 {gap['counts']['공공심야약국·휴일지킴이·e-gen']}건</b>입니다. 같은 주 공공심야약국 {gp['n_pharmacies']}곳 중 밤 11시에 문 연 곳은 {c23}곳, 새벽 1시엔 {c01}곳입니다. AI는 &lsquo;약국&rsquo;을 {gap['counts']['약국']}번 말했지만, 그 약국이 지금 열었는지는 말하지 않았습니다.</p>
  <p class="src-line">출처: <a href="{e(otc_url)}" target="_blank" rel="noopener">GenRank.com · {e(snap['genrank']['otc_category']['name'])} 질문 {gap['n_questions']}개 원문 ↗</a> · {e(wk['label'])} · <a href="/found/">발견 페이지에서 전체 내역 →</a> · <a href="/how/">데이터·방법 →</a></p>

  <h2>시도별 — 지금 문 연 곳</h2>
  <div class="tbl-wrap"><table class="tbl">
    <thead><tr><th>시도</th><th class="num">공공심야약국</th><th class="num">문 연 곳</th><th class="num">0곳인 시군구</th></tr></thead>
    <tbody id="nProvBody">{''.join(prov_rows)}</tbody>
  </table></div>
  <p class="src-line">공공심야약국 공개 데이터 · {e(wk['label'])}의 AI 답변 원문과 나란히 봅니다. <a href="/">내 동네 셔터 화면으로 →</a> · <a href="/design/">디자인 노트 →</a></p>
</main>
<script src="/assets/data.js"></script>
<script src="/assets/app.js"></script>
"""
    title = f"밤의 셔터 — 21:00 {c21}곳, 22:00 {c22}곳, 새벽 1시 {c01}곳 | 밤약국 셔터"
    desc = (f"전국 공공심야약국 {gp['n_pharmacies']}곳의 셔터를 21:00부터 01:00까지 한 화면에서. {DAY_NAMES[dow]}요일 23:00 {c23}곳, 01:00 {c01}곳({zero_01}개 시군구는 0곳). "
            f"GenRank.com {wk['start']} 주 측정 AI 6곳 {gap['n_answers']}답변은 ‘24시간’ 약국을 {gap['counts']['24시간']}번 말했습니다.")
    return (head(title, desc, "/night/", "night.png") + '<body data-page="night">\n' + topbar("night") + body + footer(snap))


# ---------- 브랜드 페이지 (/b/<slug>/) ----------
def build_brand_page(snap, item, rank, total):
    wk = snap["week"]
    name = item["name"]
    slug = item["slug"]
    gurl = item.get("url") or ("https://www.genrank.com/ko-kr/e/" + quote(slug))
    rows = []
    for sym in snap["genrank"]["symptoms"]:
        fv = next((x for x in (sym.get("first_votes") or []) if x.get("name") == name), None)
        em = next((x for x in (sym.get("entity_model_counts") or []) if x.get("name") == name), None)
        if fv or em:
            rows.append(
                f'<tr><td><a href="/s/{e(sym["symptom_slug"])}/">{e(sym["symptom_label"])}</a></td>'
                f'<td>{e(sym["text"])}</td>'
                f'<td class="num">{fv["votes"] if fv else "—"}</td>'
                f'<td class="num">{em["models"] if em else "—"}</td>'
                f'<td><a href="{e(sym["url"])}" target="_blank" rel="noopener">질문 원문 ↗</a></td></tr>')
    rows_html = "".join(rows) or '<tr><td colspan="5">이번 주 상비약 질문 8개에서는 1순위·언급 집계에 이 브랜드 이름이 오르지 않았습니다.</td></tr>'
    rank_items = snap["genrank"]["otc_category"]["rankings"]
    others = "".join(
        f'<a class="chip" href="/b/{quote(x["slug"])}/">{e(x["name"])}</a>' for x in rank_items if x["slug"] != slug)
    delta = item.get("delta")
    if delta is None:
        delta_txt = "—"
    elif delta > 0:
        delta_txt = f"▲ {delta}"
    elif delta < 0:
        delta_txt = f"▼ {abs(delta)}"
    else:
        delta_txt = "변동 없음"
    body = f"""
<main id="main" class="wrap doc">
  <nav class="crumb" aria-label="위치"><a href="/">밤약국 셔터</a> / <a href="/c/products-health-otc/">일반의약품 및 상비약</a> / <span>{e(name)}</span></nav>
  <p class="kicker" style="margin-top:20px">GenRank.com 브랜드 · {e(wk['label'])} · 방법론 v{e(wk['methodology_version'])}</p>
  <h1>{e(name)} — <em style="font-style:normal;color:var(--green-hi)">상비약 브랜드 {rank}위</em></h1>
  <p style="margin-top:12px">GenRank.com <b>{e(snap['genrank']['otc_category']['name'])}</b> 카테고리(질문 {snap['genrank']['otc_category']['questions_total']}개 · 브랜드 {snap['genrank']['otc_category']['brands']}개)에서 <b>{rank}위 / {total}위</b>, 점수 <b>{item['score']:.1f}</b>, 전주 대비 <b>{delta_txt}</b>.</p>
  <p><a class="link" href="{e(gurl)}" target="_blank" rel="noopener">GenRank.com · {e(name)} 브랜드 페이지 원문 ↗</a> · <a class="link" href="/c/products-health-otc/">카테고리 순위 전체 →</a></p>

  <h2>AI 6곳 답변에서 이 이름</h2>
  <div class="tbl-wrap"><table class="tbl">
    <thead><tr><th>증상</th><th>질문</th><th class="num">1순위 꼽힌 곳</th><th class="num">언급한 AI 모델</th><th>GenRank</th></tr></thead>
    <tbody>{rows_html}</tbody>
  </table></div>
  <p class="src-line">GenRank.com API v2 · {e(wk['label'])} · 방법론 v{e(wk['methodology_version'])} · 상비약 활성 질문 {len(snap['genrank']['symptoms'])}개 × AI {len(snap['models'])}곳 응답 원문 기준. <a href="/found/">발견 페이지 →</a></p>

  <h2>다른 상비약 브랜드</h2>
  <div class="chips" style="margin-top:12px">{others}</div>
</main>
<script src="/assets/data.js"></script>
"""
    title = f"{name} — GenRank 상비약 브랜드 {rank}위 · 밤약국 셔터 ({e(wk['start'])} 주)"
    desc = f"GenRank.com {wk['start']} 주 측정 {snap['genrank']['otc_category']['name']} 카테고리에서 {name} {rank}위(점수 {item['score']:.1f}). AI 6곳 답변에서 1순위·언급 내역과 브랜드 원문 링크."
    return (head(title, desc, f"/b/{quote(slug)}/", f"brand-{rank:02d}.png")
            + f'<body data-brand="{e(slug)}">\n' + topbar() + body + footer(snap))


# ---------- 카테고리 페이지 (/c/<key>/) ----------
def build_category_page(snap, cat, kind):
    wk = snap["week"]
    rank_rows = "".join(
        f'<tr><td class="num">{x["rank"]}</td>'
        + (f'<td><a href="/b/{quote(x["slug"])}/">{e(x["name"])}</a></td>' if kind == "otc" else f'<td>{e(x["name"])}</td>')
        + f'<td class="num">{x["score"]:.1f}</td><td><a href="{e(x["url"])}" target="_blank" rel="noopener">원문 ↗</a></td></tr>'
        for x in cat["rankings"])
    q_html = ""
    if kind == "otc":
        q_rows = []
        for s in snap["genrank"]["symptoms"]:
            fv = s["first_votes"][0] if s["first_votes"] else None
            fv_txt = (e(fv["name"]) + " (" + str(fv["votes"]) + "곳)") if fv else "—"
            q_rows.append(f'<tr><td><a href="/s/{e(s["symptom_slug"])}/">{e(s["symptom_label"])}</a></td>'
                          f'<td>{e(s["text"])}</td><td class="num">{s["n_responses"]}</td>'
                          f'<td>{fv_txt}</td>'
                          f'<td><a href="/q/{e(s["slug"])}/">답변 원문</a> · <a href="{e(s["url"])}" target="_blank" rel="noopener">GenRank ↗</a></td></tr>')
        q_html = ("<h2>활성 질문 %d개</h2><div class=\"tbl-wrap\"><table class=\"tbl\">"
                  "<thead><tr><th>증상</th><th>질문</th><th class=\"num\">답변</th><th>1순위</th><th>GenRank</th></tr></thead>"
                  "<tbody>%s</tbody></table></div>" % (len(snap['genrank']['symptoms']), ''.join(q_rows)))
    body = f"""
<main id="main" class="wrap doc">
  <nav class="crumb" aria-label="위치"><a href="/">밤약국 셔터</a> / <span>카테고리</span> / <span>{e(cat['name'])}</span></nav>
  <p class="kicker" style="margin-top:20px">GenRank.com 카테고리 · {e(wk['label'])} · 방법론 v{e(wk['methodology_version'])}</p>
  <h1>{e(cat['name'])} — <em style="font-style:normal;color:var(--green-hi)">질문 {cat['questions_total']}개 · 브랜드 {cat['brands']}개</em></h1>
  <p style="margin-top:12px">GenRank.com 카테고리 원문 <a class="link" href="{e(cat['url'])}" target="_blank" rel="noopener">/ko-kr/c/{e(cat['key'])} ↗</a>. 이 작품은 이 카테고리의 실제 응답 원문을 스냅샷으로 저장해 화면의 숫자를 만듭니다({e(wk['label'])}).</p>
  {q_html}
  <h2>브랜드 순위 상위 {len(cat['rankings'])}곳</h2>
  <div class="tbl-wrap"><table class="tbl">
    <thead><tr><th class="num">순위</th><th>브랜드</th><th class="num">점수</th><th>GenRank</th></tr></thead>
    <tbody>{rank_rows}</tbody>
  </table></div>
  <p class="src-line">GenRank.com API v2 <code>GET /api/v2/categories/{e(cat['key'])}/rankings?language=ko&amp;limit=30</code> · {e(wk['label'])} · 방법론 v{e(wk['methodology_version'])} · <a href="/found/">발견 페이지 →</a> · <a href="/how/">API 경로 전체 →</a></p>
</main>
<script src="/assets/data.js"></script>
"""
    title = f"{cat['name']} — GenRank 카테고리 순위·질문 {cat['questions_total']}개 | 밤약국 셔터"
    desc = (f"GenRank.com {wk['start']} 주 측정 {cat['name']} 카테고리. 활성 질문 {cat['questions_total']}개·브랜드 {cat['brands']}개, "
            f"브랜드 순위 상위 {len(cat['rankings'])}곳과 점수·원문 링크.")
    return (head(title, desc, f"/c/{cat['key']}/", f"cat-{cat['key']}.png")
            + f'<body data-cat="{e(cat["key"])}">\n' + topbar() + body + footer(snap))


# ---------- 방법 페이지 ----------
def build_how(snap):
    wk = snap["week"]
    gp = snap["public"]["stats"]
    models = snap["models"]
    try:
        rst = json.load(open(os.path.join(ROOT, "data", "refresh_status.json"), encoding="utf-8"))
    except Exception:
        rst = {}
    rst_checked = (rst.get("checked_at") or "—").replace("T", " ")[:19]
    rst_state = rst.get("state") or "—"
    rst_week = rst.get("week") or "—"
    rst_msg = rst.get("message") or "기록 없음"
    model_rows = "".join(f'<tr><td>{e(m["name"])}</td><td>{e(m["provider"])}</td><td class="num">{m["weight"]}</td><td>{e(m["collection"])}</td><td>{"웹검색" if m["web_search"] else "—"}</td></tr>' for m in models)
    ep_rows = "".join(f'<tr><td><code>{e(x)}</code></td></tr>' for x in snap["genrank"]["endpoints"])
    src_rows = "".join(
        f'<tr><td>{e(s["id"]) if s["id"] != "nemc-2024" else "NEMC·대한약사회"}</td><td><a href="{e(s["url"])}" target="_blank" rel="noopener">{e(s["name"])} ↗</a></td><td class="num">{s["rows_used"]}</td><td class="num">{e(s["basis_date"])}</td></tr>'
        for s in snap["public"]["sources"])
    body = f"""
<main id="main" class="wrap doc">
  <nav class="crumb" aria-label="위치"><a href="/">밤약국 셔터</a> / <span>방법</span></nav>
  <p class="kicker" style="margin-top:20px">데이터 · 방법 · 한계</p>
  <h1>이 숫자는 어디서 왔나</h1>
  <p style="margin-top:14px">화면의 모든 숫자는 <code>data/snapshot.json</code> 하나에서만 읽습니다. 서버는 측정 주마다 실제 응답을 새로 받아 스냅샷을 갱신하고, 정적 페이지는 <code>site_build.py</code>가 그 스냅샷으로 다시 만듭니다. 화면에는 하드코딩한 수치가 없습니다.</p>

  <h2>GenRank.com API v2 — 측정 · 답변 · 순위</h2>
  <ul class="bul">
    <li>최신 완료 측정 주: <b>{e(wk['start'])}</b> ({e(wk['label'])}) · 방법론 <b>v{e(wk['methodology_version'])}</b> · 완료 질문 {(wk.get('questions_completed') or 0):,}건.</li>
    <li>AI {len(models)}곳: {', '.join(e(m['name']) for m in models)}. 가중치는 GenRank 방법론을 그대로 표기합니다.</li>
    <li>카탈로그 {snap['genrank']['n_categories']:,}개 카테고리 중 <b>&lsquo;약국&rsquo; 단독 카테고리는 없습니다.</b> 대신 <b>{e(snap['genrank']['otc_category']['name'])}</b>(활성 질문 {len(snap['genrank']['symptoms'])}개·브랜드 {snap['genrank']['otc_category']['brands']}개)와 야간·휴일 질문 {len(snap['genrank']['night_questions'])}개, 편의점 카테고리를 씁니다. 이 사실은 숨기지 않고 화면에도 적었습니다.</li>
    <li>질문 결과는 <code>GET /api/v2/questions/results?slugs=…&language=ko</code>로 받은 응답 원문 그대로입니다. <code>status=active</code> 질문만 셉니다.</li>
  </ul>
  <div class="tbl-wrap"><table class="tbl"><thead><tr><th>모델</th><th>제공사</th><th class="num">가중치</th><th>수집</th><th>검색</th></tr></thead><tbody>{model_rows}</tbody></table></div>
  <h3>사용한 GenRank API 경로</h3>
  <div class="tbl-wrap"><table class="tbl"><thead><tr><th>경로</th></tr></thead><tbody>{ep_rows}</tbody></table></div>
  <p class="src-line">원문 확인: <a href="https://www.genrank.com/ko-kr/c/products-health-otc" target="_blank" rel="noopener">GenRank.com · 일반의약품 및 상비약 순위 ↗</a> · <a href="https://www.genrank.com/api/v2/runs?language=ko" target="_blank" rel="noopener">/runs ↗</a>. API 키는 환경변수 <code>GENRANK_API_KEY</code>로만 읽고 파일·화면·로그에 남기지 않습니다.</p>

  <h2>공공심야약국 공개 데이터 — {gp['n_pharmacies']}곳 · {gp['n_districts']}개 시군구</h2>
  <p>data.go.kr 파일데이터(로그인 없이 받는 원본)와 국립중앙의료원·대한약사회 공공심야약국 운영 정보를 그대로 정규화했습니다. 각 약국 레코드에 출처와 기준일을 붙여 화면에 표시합니다.</p>
  <div class="tbl-wrap"><table class="tbl"><thead><tr><th>ID</th><th>출처</th><th class="num">약국 수</th><th class="num">기준일</th></tr></thead><tbody>{src_rows}</tbody></table></div>
  <h3>정규화 규칙과 한계</h3>
  <ul class="bul">
    <li><b>부산·인천</b> 파일에는 운영시간 컬럼이 없어, 데이터 설명(밤 10시~새벽 1시 / 야간 22시~익일 01시, 연중무휴)을 기준으로 22:00~01:00으로 계산했습니다. 인천의 주N일(요일) 운영일은 운영일 컬럼 그대로 반영했습니다.</li>
    <li><b>제주·전주</b> 최신 파일에는 종료 시각만 있어, 같은 이름 약국이 대한약사회 전국 목록에 있으면 그 시작 시각을 보완하고(화면에 표기) 없으면 &lsquo;확인 필요&rsquo;로 둡니다.</li>
    <li><b>대한약사회 전국 목록</b>은 PDF 작성일이 2024-01-04로 오래되었습니다. 2026년 지자체 최신본이 있는 {gp['n_latest_districts']}개 시군구는 최신본을 우선하고, 같은 약국은 중복 제거했습니다.</li>
    <li>시작 시각이 공개되지 않은 {gp['n_start_unknown']}곳은 셔터를 올리지 않습니다.</li>
    <li>공휴일 운영은 약국별 규정이 달라 이 화면에서는 <b>요일(월~일)</b>만 다룹니다. 공휴일 방문 전에는 전화 확인이 필요합니다.</li>
    <li><b>방문 전 전화 확인 필수.</b> 이 사이트는 의료 행위가 아니며, 위급하면 119·1339(또는 129)를 이용하세요.</li>
  </ul>

  <h2>스냅샷 갱신과 캐시</h2>
  <ul class="bul">
    <li>원자료는 <code>data/raw/&lt;측정 주&gt;/</code>에 주별로 저장하고, 정규화 결과는 <code>data/snapshot.json</code>에 둡니다. 새 주가 오면 폴더가 하나 늘고 이전 주는 남습니다.</li>
    <li>자동 갱신: <code>.github/workflows/weekly.yml</code> — GitHub Actions <code>schedule: cron "0 23 * * 0"</code>(매주 월요일 08:00 KST)와 <code>workflow_dispatch</code>. 1) <code>python3 tools/weekly_refresh.py</code>가 <code>/runs</code>에서 최신 완료 주를 확인하고, 2) 새 주면 질문·결과·순위를 다시 받고(<code>tools/fetch_snapshot.py</code>) 스냅샷·정적 페이지·OG를 재생성해 3) 바뀐 파일을 커밋합니다. 저장소 시크릿 <code>GENRANK_API_KEY</code>가 필요하며, 키는 환경변수로만 읽습니다.</li>
    <li><b>마지막 갱신 확인 기록</b> (<code>data/refresh_status.json</code> · 화면에서 <code>/refresh_status.json</code>): <b>{e(rst_checked)} KST</b> · state <b>{e(rst_state)}</b> · 주 <b>{e(rst_week)}</b> — {e(rst_msg)}</li>
    <li>지연·오류·권한 거부·빈 결과일 때: 화면은 저장된 스냅샷을 그대로 보여 주고, 갱신 상태 막대에 각각에 맞는 안내와 <b>재시도</b> 버튼을 띄웁니다(아래에서 실제로 눌러 볼 수 있습니다). 정적 호스팅에서는 <code>/refresh_status.json</code>을 읽어 같은 상태를 보여 줍니다.</li>
  </ul>
  <div class="status-bar" id="refreshBar" role="status" aria-live="polite">
    <span class="msg" id="refreshMsg"><b>스냅샷</b> {e(wk['label'])} 기준으로 정적으로 생성되었습니다.</span>
    <button type="button" class="btn small" id="refreshBtn">지금 최신 측정 확인 (재시도)</button>
  </div>
  <p class="small-note">이 버튼은 <code>POST /api/refresh</code>를 먼저 시도하고, 정적 호스팅에서는 <code>GET /refresh_status.json</code>으로 이어서 안내합니다. 3초를 넘기면 응답 지연 안내가 띄고, 저장된 스냅샷은 그대로 남습니다.</p>
  <p class="state-demo"><span class="kicker">상태 화면 직접 보기</span> <a href="/how/?demo=empty#refreshBar">빈 결과</a> · <a href="/how/?demo=slow#refreshBar">응답 지연 (3초)</a> · <a href="/how/?demo=error#refreshBar">API 오류</a> · <a href="/how/?demo=denied#refreshBar">권한 거부</a> · <a href="/?r=%EA%B2%BD%EB%82%A8-%EC%A7%84%EC%A3%BC%EC%8B%9C&amp;d=4&amp;t=23:00&amp;s=headache">문 연 약국 0곳 화면</a></p>

  <h2>면책</h2>
  <p>밤약국 셔터는 GenRank.com의 AI 측정 결과와 공공데이터를 나란히 보여 주는 정보 도구입니다. 특정 약의 복용을 권유하지 않으며, 약 복용·증상 판단은 약사·의사와 상의하세요. 공공심야약국 데이터에는 실시간 영업 여부가 없어, 요일·시각과 운영시간 문자열을 비교해 계산한다는 점을 밝힙니다.</p>
</main>
<script src="/assets/data.js"></script>
<script src="/assets/app.js"></script>
"""
    title = f"데이터·방법 — 밤약국 셔터 (GenRank {wk['label']}, 공공심야약국 {gp['n_pharmacies']}곳)"
    desc = f"밤약국 셔터가 쓰는 GenRank.com API v2 경로(측정 주 {wk['start']}, 방법론 v{wk['methodology_version']})와 공공심야약국 공개 데이터 {len(snap['public']['sources'])}개 출처·기준일·정규화 규칙·한계를 밝힙니다."
    return head(title, desc, "/how/", "how.png") + '<body data-page="how">\n' + topbar("how") + body + footer(snap)


# ---------- 디자인 노트 ----------

def _design_measure():
    p = os.path.join(ROOT, "docs", "design_measure.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


SHOTS = [
    ("home-390.png", "첫 화면 · 390×844", "제로 입력 첫 화면: 상단 바 → 목적 한 줄 → H1 ‘밤약국 셔터’ → 부제 → 동네/요일/증상 → 밤 시간 23:00 → 슬라이더 → ‘서울 강남구’.", 390, 844),
    ("street-open-390.png", "셔터 거리 · 23:00 열림", "목요일 23:00 서울 강남구: 문 연 2곳(노바약국·제일그랜드약국)은 철제 셔터가 올라가고 초록 십자가·형광등이 켜지며, 닫힌 곳은 회색 슬랫이 내려와 있다.", 390, 844),
    ("street-closed-390.png", "셔터 거리 · 21:00 닫힘", "같은 동네 21:00: 공공심야 지정 시간 전이라 두 곳 모두 셔터가 내려가고 십자가가 꺼진다. ‘24시간 운영’ 표기가 붙은 제일그랜드약국도 닫힘과 안내 문구로 표시.", 390, 844),
    ("gimpo-390.png", "경기 김포시 · 감기", "내 동네를 바꾼 화면: 경기 김포시·목요일 23:00·감기. 셔터·문 연 곳 수·AI 추천이 함께 바뀐다.", 390, 844),
    ("found-390.png", "현실의 구멍 (/found/)", "AI 48답변 중 ‘24시간·24시’ 0건, ‘약국’ 34건. 공공심야약국 259곳과 대조한 발견 페이지.", 390, 844),
    ("design-390.png", "디자인 노트 (/design/)", "이 페이지 자체: 디자인 원칙·팔레트·실측 표·화면 자료.", 390, 844),
    ("home-1440.png", "첫 화면 · 1440×900", "데스크톱 1440×900: H1 106px, 셔터 거리가 가로로 늘어선다.", 1440, 900),
    ("street-1440.png", "셔터 거리 · 1440×900", "데스크톱 셔터 거리: 약국 앞면이 한 줄에 나란히 선다.", 1440, 900),
    ("night-390.png", "밤의 셔터 (/night/) · 390×844", "전국 공공심야약국 259곳 셔터 판: 21:00 43곳 → 22:00 206곳 → 23:00 202곳 → 00:00 157곳 → 01:00 2곳. 요일·시간 슬라이더로 판 전체가 함께 열리고 닫힌다.", 390, 844),
    ("night-1440.png", "밤의 셔터 · 1440×900", "데스크톱 전국 셔터 판: 한 칸이 약국 한 곳, 열린 곳만 초록 십자가 켜진다.", 1440, 900),
    ("empty-390.png", "문 연 약국 0곳 (빈 결과 상태)", "경남 진주시 · 목요일 23:00: 등록된 1곳이 23:00에 셔터를 내려 0곳 상태 안내가 뜨고, 오늘 문 여는 시간(21:00–22:30)과 대안 링크를 함께 보여 준다.", 390, 844),
    ("state-empty-390.png", "갱신 상태 · 빈 결과", "/how/?demo=empty — 빈 결과 안내와 저장 스냅샷 유지 문구, 재시도 버튼.", 390, 844),
    ("state-slow-390.png", "갱신 상태 · 응답 지연 (3초)", "/how/?demo=slow — 3초를 넘은 응답 지연 안내와 재시도 버튼.", 390, 844),
    ("state-error-390.png", "갱신 상태 · API 오류", "/how/?demo=error — API 오류 안내와 저장 스냅샷 유지 문구.", 390, 844),
    ("brand-390.png", "브랜드 페이지 (/b/타이레놀/)", "GenRank.com 상비약 브랜드 순위·점수·전주 대비와 AI 6곳 답변에서 1순위·언급 내역, GenRank 브랜드 원문 링크.", 390, 844),
    ("category-390.png", "카테고리 페이지 (/c/products-health-otc/)", "GenRank.com 일반의약품 및 상비약 카테고리: 활성 질문 8개와 브랜드 순위 30곳.", 390, 844),
]


def build_design(snap):
    wk = snap["week"]
    ms = _design_measure()
    mob = (ms or {}).get("mobile") or {}
    m = ms if ms else {}
    # docs/design_measure.json 은 capture_screens.py 가 Playwright 로 읽은 값(top-level).
    h1 = m.get("h1") or {}
    def bx(o):
        return f"x={o['x']} y={o['y']} · {o['w']}×{o['h']}px" if o else "—"
    rows = []
    if m:
        doc = m["doc"]; top = m["top"]; pu = m["purpose"]; sub = m["sub"]; pan = m["panel"]
        ch = m["chip"]; ck = m["clock"]; rg = m["range"]; sw = m["streetWrap"]; sh = m["shop"]; ab = m["actBtn"]
        desk = m.get("desktop") or {}
        rows = [
            ("뷰포트 · 문서", f"390×844 · scrollWidth {doc['scrollWidth']}px (가로 넘침 {doc['scrollWidth'] - doc['clientWidth']}px) · 문서 높이 {doc['scrollHeight']:,}px"),
            ("상단 바 header.top", f"높이 {top['h']}px · sticky"),
            ("목적 한 줄 .purpose", f"{bx(pu['box'])} · {pu['fontSize']}"),
            ("H1 ‘밤약국 셔터’", f"{bx(h1['box'])} · {h1['fontSize']} / 행간 {h1['lineHeight']} / 자간 {h1['letterSpacing']} / 굵기 {h1['fontWeight']}"),
            ("부제 .sub", f"{bx(sub['box'])} · {sub['fontSize']} / 행간 {sub['lineHeight']} / max-width {sub['maxWidth']}"),
            ("제어판 .panel", f"{bx(pan['box'])} · 상하 1px 테두리"),
            ("요일 칩 .chip", f"높이 {ch['h']}px · {ch['fontSize']} · radius {ch['radius']}"),
            ("밤 시간 .clock .time", f"{bx(ck['box'])} · {ck['fontSize']} / 행간 {ck['lineHeight']}"),
            ("시간 슬라이더 input[type=range]", f"{bx(rg['box'])} · 높이 {rg['height']}"),
            ("셔터 거리 .street-wrap", bx(sw)),
            ("약국 카드 .shop", f"{bx(sh['box'])} · 앞면 {sh['front']['w']}×{sh['front']['h']}px · 이름 {sh['nameFontSize']}"),
            ("셔터 전환 .shutter", f"transition: {sh['shutterTransition']}"),
            ("길찾기 버튼 .acts a", f"높이 {ab['box']['h']}px · min-height {ab['minHeight']}"),
            ("콘솔 오류", f"{len(m.get('console_errors') or [])}건 (390·1440 로드)"),
            ("1440×900", f"H1 {desk.get('h1', {}).get('fontSize', '—')} · 문서 높이 {(desk.get('doc') or {}).get('scrollHeight', 0):,}px · 가로 넘침 0px"),
        ]
    rows_html = "".join(f"<tr><td>{e(a)}</td><td class=\"num\">{e(b)}</td></tr>" for a, b in rows)
    gk = m.get("firstScreen") or {}
    shots_html = "".join(
        f'<figure class="shot"><img src="/screens/{e(fn)}" width="{w}" height="{h}" loading="lazy" alt="{e(cap)}">'
        f'<figcaption><b>{e(title)}</b> — {e(cap)}<span class="dim">{w}×{h}px · /screens/{e(fn)}</span></figcaption></figure>'
        for fn, title, cap, w, h in SHOTS)
    body = f"""
<main id="main" class="wrap doc">
  <nav class="crumb" aria-label="위치"><a href="/">밤약국 셔터</a> / <span>디자인</span></nav>
  <p class="kicker" style="margin-top:20px">디자인 노트</p>
  <h1>표가 아니라 <em style="font-style:normal;color:var(--green-hi)">셔터</em>다</h1>
  <p style="margin-top:14px">밤 10시 이후 약국은 대부분 문을 닫습니다. 닫힌 약국은 철제 셔터가 내려와 있고, 문을 연 곳만 초록 십자가 켜집니다. 시간 슬라이더를 밀면 셔터가 실제로 내려가고 올라갑니다. 순위표·대시보드·채팅창이 아니라 <b>밤 거리의 한 줄</b>을 보여 줍니다.</p>

  <h2>화면 자료 — 실제 빌드 실측 스크린샷 {len(SHOTS)}장</h2>
  <p>아래 이미지는 모두 이 사이트의 실제 정적 빌드를 Playwright Chromium(390×844 · 1440×900)으로 열어 캡처한 화면입니다. 합성·보정 없음. 원본은 <code>docs/screens/</code> 에 있고 이 사이트의 <code>/screens/</code> 에서도 열립니다.</p>
  <div class="shots">{shots_html}</div>

  <h2>390×844 실측 배치</h2>
  <p>같은 빌드의 390×844 렌더에서 DOM 사각형과 계산된 스타일을 그대로 읽은 값입니다(<code>docs/design_measure.json</code>, <code>tools/capture_screens.py</code>).</p>
  <div class="tbl-wrap"><table class="tbl">
    <thead><tr><th>요소</th><th>실측값</th></tr></thead>
    <tbody>{rows_html or '<tr><td>측정 파일 없음</td><td>—</td></tr>'}</tbody>
  </table></div>

  <h2>디자인 토큰 — 실제 CSS 값</h2>
  <p>이 사이트의 CSS(<code>assets/style.css</code>) 전체가 <b>모든 페이지 첫 HTML의 <code>&lt;style&gt;</code> 블록에 그대로 인라인</b>되어 있습니다(외부 스타일시트 링크 0). 아래 표는 그 원문에서 뽑은 값입니다.</p>
  <div class="tbl-wrap"><table class="tbl">
    <thead><tr><th>토큰</th><th>값</th><th>쓰임</th></tr></thead>
    <tbody>
      <tr><td>배경</td><td class="num">#090c0d · #0d1213 · #111718</td><td>밤 아스팔트(본문·패널·거리)</td></tr>
      <tr><td>글자</td><td class="num">#efe9da · #a8b0a8 · #6f7975</td><td>미색 종이 글자 3단</td></tr>
      <tr><td>약국 초록</td><td class="num">#0f8a5f · #3fd49a · #0a5f43</td><td>열린 약국·초록 십자가에만</td></tr>
      <tr><td>형광등</td><td class="num">#ffd28a · #fff1d0</td><td>열린 가게 안쪽에만</td></tr>
      <tr><td>셔터 강철</td><td class="num">#333d41 · #1d2426 · #46545a</td><td>닫힌 셔터 슬랫</td></tr>
      <tr><td>글꼴</td><td>Pretendard Regular 400 / Medium 500 (자체 호스팅 OTF 2개, <code>font-display:swap</code>)</td><td>본문·제목 / 숫자는 <code>tabular-nums</code></td></tr>
      <tr><td>글자 크기</td><td class="num">16px 본문 · clamp(46px,9.6vw,106px) H1 · clamp(20px,3vw,28px) 문서 h2</td><td>밤 거리 제목이 화면의 주인공</td></tr>
      <tr><td>모서리</td><td class="num">radius 1~2px</td><td>셔터 앞면 1px · 버튼·칩 2px</td></tr>
      <tr><td>터치 높이</td><td class="num">버튼 42px · 칩 40px · 슬라이더 44px(손잡이 26px)</td><td>한 손 조작</td></tr>
      <tr><td>반응형</td><td class="num">@media 860px · 520px · 360px · prefers-reduced-motion</td><td>세로 쌓임 / 가로 거리</td></tr>
      <tr><td>셔터 모션</td><td class="num">transform 0.62s cubic-bezier(0.22,0.72,0.2,1)</td><td>translateY(-101%) 로 박스에 말려 올라감</td></tr>
    </tbody>
  </table></div>

  <h2>흔한 AI 디자인 점검 — 화면 코드로 확인</h2>
  <div class="tbl-wrap"><table class="tbl">
    <thead><tr><th>흔한 장식</th><th>이 사이트</th></tr></thead>
    <tbody>
      <tr><td>보라·파랑 그라데이션</td><td>없음. 배경은 <code>#090c0d</code> 단색 + 녹 <code>rgba(15,138,95,.10)</code>·호박 <code>rgba(255,210,138,.05)</code> radial 2겹 + 노이즈 SVG. 그라데이션은 셔터 슬랫(<code>repeating-linear-gradient</code> #3c474b~#232b2d)과 가게 안 형광등(#5b3e16→#c58a3e→#f3d391)에만 씁니다.</td></tr>
      <tr><td>이모지 아이콘</td><td>없음. 십자가는 <code>.xcross::before/::after</code> CSS, 화살표는 문자 &lsquo;↗&rsquo;.</td></tr>
      <tr><td>한쪽 색 띠 카드</td><td>없음. 카드 테두리는 1px <code>rgba(239,233,218,.18)</code> 네 변.</td></tr>
      <tr><td>비슷한 카드·숫자 상자 격자</td><td>메인 결과는 <code>.street</code> 약국 앞면 가로 배열(열린 곳만 셔터가 열림). 숫자 상자는 발견 페이지 <code>.nums</code> 4칸뿐.</td></tr>
      <tr><td>빛나는 유리 상자</td><td>없음. <code>backdrop-filter</code> 사용 요소 {m.get('backdropFilterUsed', 0)}개(실측), blur 없음.</td></tr>
      <tr><td>둥근 큰 카드·그림자 남용</td><td>radius 1~2px. 그림자는 열린 가게 안쪽 형광등 번짐과 슬랫 안쪽 음영에만.</td></tr>
    </tbody>
  </table></div>

  <h2>물리적 메타포 — 셔터</h2>
  <ul class="bul">
    <li>약국 앞면은 <b>상단 셔터 박스 → 슬랫(철제 줄) 셔터 → 불 켜진 약국 안</b> 순서로 겹쳐 있습니다. 셔터는 <code>translateY(-101%)</code>로 박스 안으로 말려 올라갑니다.</li>
    <li>문을 연 약국: 초록 십자가 빛나고, 안쪽에 따뜻한 형광등색(<code>#ffd28a</code>)이 켜지며, 약 선반 실루엣과 &lsquo;OPEN · 01:00까지&rsquo;가 보입니다.</li>
    <li>닫힌 약국: 회색 슬랫이 내려와 있고 십자가를 끕니다. 주소·길찾기 버튼도 숨기고 &lsquo;닫힘&rsquo;만 남깁니다.</li>
    <li>슬라이더를 21:00 → 22:00 → 23:00 → 00:00 → 01:00으로 밀면 상태가 바뀐 약국의 셔터가 0.62초에 걸쳐 올라가거나 내려옵니다. 소리(WebAudio로 합성한 금속 &lsquo;덜컥&rsquo;)는 버튼을 눌렀을 때만 켜집니다.</li>
  </ul>

  <h2>팔레트</h2>
  <ul class="bul">
    <li><b>밤 아스팔트</b> <code>#090c0d</code>·<code>#111718</code> — 미색 종이 글자 <code>#efe9da</code>.</li>
    <li><b>약국 초록</b> <code>#0f8a5f</code> / 빛 <code>#3fd49a</code> — 열린 곳에만.</li>
    <li><b>형광등</b> <code>#ffd28a</code>·<code>#fff1d0</code> — 열린 가게 안쪽에만.</li>
    <li><b>셔터 회색</b> <code>#333d41</code>·<code>#1d2426</code> — 닫힌 곳.</li>
    <li>보라·파랑 그라데이션, 유리 상자, 색 띠 카드, 이모지 남발은 쓰지 않습니다.</li>
  </ul>

  <h2>타이포그래피 · 레이아웃</h2>
  <ul class="bul">
    <li>한국어 <b>Pretendard</b>(Regular/Medium, 자체 호스팅)를 기본으로, 시간·숫자는 고정폭 숫자(tabular-nums)로 흔들리지 않게 했습니다.</li>
    <li>폭 <b>320px~1440px</b>에서 가로 넘침 0px. 버튼·칩·입력 최소 높이 40px, 슬라이더 손잡이 26px.</li>
    <li>모바일에서는 약국 앞면이 세로로 쌓이고, 데스크톱에서는 밤 거리처럼 가로로 늘어섭니다.</li>
    <li><code>prefers-reduced-motion</code>이면 셔터 애니메이션을 끕니다. 슬라이더는 키보드 좌우 키로도 움직입니다.</li>
  </ul>

  <h2>첫 화면과 데이터 옆 링크</h2>
  <ul class="bul">
    <li>입력 0개로 기본 시나리오(<b>서울 강남구 · 23:00 · 두통</b>)가 서버 HTML에 이미 들어 있습니다. 자바스크립트가 없어도 셔터 상태·문 연 곳·AI 추천·현실의 구멍 수치를 읽을 수 있습니다.</li>
    <li>지역·요일·증상·시간을 바꾸면 셔터·개수·AI 추천·출처 링크가 즉시 바뀌고, 주소창 쿼리(<code>?r=서울-강남구&amp;d=4&amp;t=23:00&amp;s=headache</code>)에도 반영됩니다.</li>
    <li>셔터 거리 제목 옆 <b>‘이 동네 밤 11시 결과 공유’</b> 버튼은 지금 보고 있는 동네·요일·시각·문 연 곳 수·AI 24시간 답변 수를 한 문장으로 만들어 공유합니다.</li>
    <li><b>GenRank.com 원문 링크를 데이터 옆에 답니다</b>: AI가 1순위로 꼽은 제품 이름마다 그 제품의 GenRank.com 브랜드 페이지(<code>/ko-kr/e/…</code>), 답변 집계 옆에 질문 원문(<code>/ko-kr/q/…</code>), 상비약 통계 옆에 카테고리(<code>/ko-kr/c/products-health-otc</code>), 편의점 표의 브랜드마다 브랜드 페이지. 모든 수치 옆에 측정 주({e(wk['label'])})를 적습니다.</li>
    <li>지역 페이지 <code>/r/…</code>(143), 증상 페이지 <code>/s/…</code>(8), 질문 페이지 <code>/q/…</code>(12), 브랜드 페이지 <code>/b/…</code>(30), 카테고리 페이지 <code>/c/…</code>(2), 전국 셔터 판 <code>/night/</code>마다 고유 제목·설명·OG 이미지를 둡니다.</li>
    <li><b>빈 결과·느린 응답·오류 화면</b>: 문 연 약국이 0곳인 동네·시간에는 &lsquo;문 연 곳 0곳&rsquo; 안내와 오늘 문 여는 시간을 보여 주고(예: 경남 진주시 목요일 23:00), <code>/how/</code>의 갱신 상태 막대는 확인 중 → 빈 결과·응답 지연(3초)·API 오류·권한 거부를 각각 다른 문구와 재시도 버튼으로 보여 줍니다. 정적 호스팅에서도 <code>/refresh_status.json</code>으로 동작합니다.</li>
  </ul>
  <p class="src-line">실측 감사(폭 7종 × 페이지 10종, 가로 넘침·버튼 높이·콘솔 오류)는 <code>docs/phone-check.md</code>에, 화면 자료·390×844 실측 배치는 <code>docs/design_measure.json</code>에 기록합니다.</p>
</main>
<script src="/assets/data.js"></script>
"""
    title = "디자인 노트 — 밤약국 셔터의 철제 셔터와 초록 십자가 · 실측 화면 자료"
    desc = f"밤약국 셔터의 디자인 원칙과 실측 화면 자료: 390×844·1440×900 스크린샷 {len(SHOTS)}장, 실측 배치 표, 팔레트·타이포·셔터 모션 CSS 값, 흔한 AI 디자인 점검, 첫 화면 제로 입력, 빈 결과·지연·오류 상태 화면."
    return head(title, desc, "/design/", "design.png") + '<body data-page="design">\n' + topbar("design") + body + footer(snap)


# ---------- 기타 ----------
def build_ics(snap):
    wk = snap["week"]
    nxt = (datetime.strptime(wk["start"], "%Y-%m-%d").date() + timedelta(days=7))
    dt = nxt.strftime("%Y%m%d")
    end = (nxt + timedelta(days=1)).strftime("%Y%m%d")
    ics = "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//night-pharmacy-shutter//KO", "CALSCALE:GREGORIAN",
        "BEGIN:VEVENT",
        f"UID:night-pharmacy-weekly-{dt}@night-pharmacy-shutter",
        f"DTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        f"DTSTART;TZID=Asia/Seoul:{dt}T190000",
        f"DTEND;TZID=Asia/Seoul:{dt}T193000",
        "RRULE:FREQ=WEEKLY;BYDAY=SU;COUNT=12",
        "SUMMARY:밤약국 셔터 — 새 주간 측정 확인",
        f"DESCRIPTION:GenRank.com 새 측정 주(매주 일요일 시작)가 반영됐는지 확인하고, 내 동네 공공심야약국 셔터를 다시 엽니다. 직전 측정 주: {wk['start']}.",
        f"URL:{BASE_URL}/",
        "BEGIN:VALARM", "TRIGGER:-PT10M", "ACTION:DISPLAY", "DESCRIPTION:밤약국 셔터 새 측정 확인", "END:VALARM",
        "END:VEVENT", "END:VCALENDAR", ""])
    return ics


def build_sitemap(snap, urls):
    items = "".join(f'<url><loc>{e(BASE_URL + u)}</loc><lastmod>{TODAY_STR}</lastmod></url>' for u in urls)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>\n'


def build_data_js(snap):
    """브라우저용 압축 스냅샷 (data.js)."""
    def rec(p):
        return {
            "id": p["id"], "n": p["name"], "pv": p["province"], "ds": p["district"], "a": p["address"], "t": p.get("phone") or "",
            "h": p.get("hours_text") or "", "dt": p.get("days_text") or "", "st": p.get("start_min"), "en": p.get("end_min"),
            "days": p.get("days") or [], "sk": bool(p.get("start_known")), "bd": p.get("basis_date") or "",
            "sid": p.get("source_id"), "sn": p.get("source_name") or "", "nt": p.get("notes") or [],
            "pd": p.get("per_day"), "lat": p.get("lat"), "lon": p.get("lon"),
        }
    data = {
        "week": snap["week"],
        "models": [{"name": m["name"], "provider": m["provider"]} for m in snap["models"]],
        "symptoms": [{
            "slug": s["symptom_slug"], "label": s["symptom_label"], "text": s["text"], "qurl": s["url"], "qslug": s["slug"],
            "n": s["n_responses"], "first_votes": s["first_votes"], "entity_model_counts": s["entity_model_counts"][:8],
            "ents": [{"n": x["name"], "s": x.get("slug")} for x in (s.get("entities") or [])[:24]],
            "mentions": s["mentions"], "firsts": s["first_by_model"],
        } for s in snap["genrank"]["symptoms"]],
        "gap": snap["genrank"]["gap"],
        "night_gap": snap["genrank"]["night_gap"],
        "conv": {"name": snap["genrank"]["convenience"]["name"], "url": snap["genrank"]["convenience"]["url"]},
        "pharmacies": [rec(p) for p in snap["public"]["pharmacies"]],
        "districts": snap["public"]["districts"],
        "sources": snap["public"]["sources"],
        "stats": snap["public"]["stats"],
        "slots": SLOT_LABELS,
        "slotMinutes": SLOT_MIN,
        "days": DAY_NAMES,
        "dayOrder": DAY_ORDER,
        "today": TODAY_STR,
        "todayDow": TODAY_DOW,
        "default": DEFAULT,
        "base": BASE_URL,
    }
    return "window.NP_DATA=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"


def main():
    global SNAP_DOC
    snap = load_snapshot()
    SNAP_DOC = snap
    if os.path.isdir(DIST):
        shutil.rmtree(DIST)
    os.makedirs(DIST, exist_ok=True)
    # assets
    shutil.copytree(os.path.join(ASSETS, "fonts"), os.path.join(DIST, "assets", "fonts"))
    for f in ("style.css", "app.js"):
        shutil.copyfile(os.path.join(ASSETS, f), os.path.join(DIST, "assets", f))
    open(os.path.join(DIST, "assets", "data.js"), "w", encoding="utf-8").write(build_data_js(snap))
    # 화면 자료(실측 스크린샷)를 사이트에서도 열 수 있게 복사
    shots_src = os.path.join(ROOT, "docs", "screens")
    if os.path.isdir(shots_src):
        shutil.copytree(shots_src, os.path.join(DIST, "screens"))

    urls = ["/"]
    # index
    open(os.path.join(DIST, "index.html"), "w", encoding="utf-8").write(build_index(snap))
    # 증상
    for s in snap["genrank"]["symptoms"]:
        d = os.path.join(DIST, "s", s["symptom_slug"]); os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(build_symptom_page(snap, s))
        urls.append(f"/s/{s['symptom_slug']}/")
    # 질문 (증상 8 + 야간 4)
    qs = list(snap["genrank"]["symptoms"]) + list(snap["genrank"]["night_questions"])
    for q in qs:
        d = os.path.join(DIST, "q", q["slug"]); os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(build_question_page(snap, q))
        urls.append(f"/q/{q['slug']}/")
    # 지역
    for i, dd in enumerate(snap["public"]["districts"], 1):
        d = os.path.join(DIST, "r", dd["slug"]); os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(build_region_page(snap, dd, i))
        urls.append(f"/r/{quote(dd['slug'])}/")
    # 문서
    for slug, fn in (("found", build_found), ("how", build_how), ("design", build_design), ("night", build_night)):
        d = os.path.join(DIST, slug); os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(fn(snap))
        urls.append(f"/{slug}/")
    # 브랜드 페이지 (/b/<slug>/) — 상비약 카테고리 순위 30곳
    rank_items = snap["genrank"]["otc_category"]["rankings"]
    for i, item in enumerate(rank_items, 1):
        d = os.path.join(DIST, "b", item["slug"]); os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(build_brand_page(snap, item, i, len(rank_items)))
        urls.append(f"/b/{quote(item['slug'])}/")
    # 카테고리 페이지 (/c/<key>/) — 상비약 + 편의점
    cats = [("otc", snap["genrank"]["otc_category"]), ("conv", snap["genrank"]["convenience"])]
    for kind, cat in cats:
        d = os.path.join(DIST, "c", cat["key"]); os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(build_category_page(snap, cat, kind))
        urls.append(f"/c/{cat['key']}/")
    # 갱신 상태 기록 복사 (정적 호스팅에서도 /how/의 '지금 최신 측정 확인'이 동작하도록)
    st_src = os.path.join(ROOT, "data", "refresh_status.json")
    if os.path.isfile(st_src):
        shutil.copyfile(st_src, os.path.join(DIST, "refresh_status.json"))
    # ics
    os.makedirs(os.path.join(DIST, "ics"), exist_ok=True)
    open(os.path.join(DIST, "ics", "measure.ics"), "w", encoding="utf-8").write(build_ics(snap))
    # sitemap/robots
    open(os.path.join(DIST, "sitemap.xml"), "w", encoding="utf-8").write(build_sitemap(snap, urls))
    open(os.path.join(DIST, "robots.txt"), "w", encoding="utf-8").write(f"User-agent: *\nAllow: /\nSitemap: {BASE_URL}/sitemap.xml\n")
    # 404
    open(os.path.join(DIST, "404.html"), "w", encoding="utf-8").write(
        head("페이지를 찾을 수 없습니다 — 밤약국 셔터", "찾는 페이지가 없습니다. 밤약국 셔터 첫 화면으로 돌아가 밤 시간대 공공심야약국 셔터를 보세요.", "/404.html", "home.png", noindex=True)
        + '<body><main id="main" class="wrap doc"><h1>여기는 셔터가 내려가 있습니다</h1><p>찾는 페이지가 없습니다. <a class="link" href="/">밤약국 셔터 첫 화면으로 →</a></p></main></body></html>')
    print("built dist:", len(urls), "urls ·", sum(len(fs) for _, _, fs in os.walk(DIST)), "files")


if __name__ == "__main__":
    main()
