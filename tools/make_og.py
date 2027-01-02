#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""밤약국 셔터 — 페이지별 고유 OG 이미지 1200×630 → dist/og/*.png

    python3 tools/make_og.py
"""
from __future__ import annotations
import glob, json, os, sys
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import site_build as SB  # noqa: E402

OUT = os.path.join(ROOT, "dist", "og")
SNAP = json.load(open(os.path.join(ROOT, "data", "snapshot.json"), encoding="utf-8"))

FONT_M = os.path.join(ROOT, "assets", "fonts", "Pretendard-Medium.otf")
FONT_R = os.path.join(ROOT, "assets", "fonts", "Pretendard-Regular.otf")
# 고정폭 숫자용 글꼴: 시스템에 있으면 쓰고 없으면 Pretendard로 대체
_mono = sorted(glob.glob("/usr/share/fonts/**/NotoSans*Mono*CJK*.tt*", recursive=True))
FONT_MONO = _mono[0] if _mono else FONT_R

W, H = 1200, 630
BG = (9, 12, 13)
BG2 = (15, 20, 21)
INK = (239, 233, 218)
DIM = (168, 176, 168)
FAINT = (111, 121, 117)
GREEN = (15, 138, 95)
GREEN_HI = (63, 212, 154)
LAMP = (255, 210, 138)
LAMP_HI = (255, 241, 208)
STEEL_D = (51, 61, 65)
STEEL_DD = (29, 36, 38)


def font(size, kind="m"):
    p = {"m": FONT_M, "r": FONT_R, "mono": FONT_MONO}[kind]
    return ImageFont.truetype(p, size)


def wrap(draw, text, f, width, max_lines=3):
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur); cur = ""; continue
        t = cur + ch
        if draw.textlength(t, font=f) > width and cur:
            lines.append(cur); cur = ch
        else:
            cur = t
        if len(lines) >= max_lines:
            break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines:
        rest = text[sum(len(x) for x in lines):]
        if rest and lines:
            while lines[-1] and draw.textlength(lines[-1] + "…", font=f) > width:
                lines[-1] = lines[-1][:-1]
            lines[-1] += "…"
    return lines


def base_canvas():
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    # 아스팔트 세로 결
    for y in range(H):
        k = y / H
        r = int(BG2[0] + (BG[0] - BG2[0]) * k)
        g = int(BG2[1] + (BG[1] - BG2[1]) * k)
        b = int(BG2[2] + (BG[2] - BG2[2]) * k)
        d.line([(0, y), (W, y)], fill=(r, g, b))
    # 은은한 초록·형광등 글로우
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([760, 60, 1260, 560], fill=(15, 138, 95, 34))
    gd.ellipse([900, 150, 1140, 390], fill=(255, 210, 138, 22))
    img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")
    return img, ImageDraw.Draw(img)


def cross(d, cx, cy, size, color, glow=False):
    if glow:
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(g)
        for r, a in [(size * 1.7, 30), (size * 1.25, 50), (size * 1.0, 70)]:
            gd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color + (a,))
        img_part = Image.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, 0)), g)
    t = size * 0.16
    d.rectangle([cx - t, cy - size * 0.42, cx + t, cy + size * 0.42], fill=color)
    d.rectangle([cx - size * 0.42, cy - t, cx + size * 0.42, cy + t], fill=color)


def shopfront(d, img):
    """오른쪽 반쯤 열린 약국 셔터: 위는 형광등 켜진 안, 아래는 회색 슬랫."""
    x0, x1, y0, y1 = 840, 1140, 120, 560
    d.rounded_rectangle([x0 - 8, y0 - 8, x1 + 8, y1 + 8], radius=6, fill=(6, 9, 10), outline=(52, 64, 68), width=2)
    # 안쪽 (열린 부분) — 따뜻한 형광등
    lit_top = y0 + 12
    lit_bot = y0 + 168
    for yy in range(lit_top, lit_bot):
        k = (yy - lit_top) / max(1, lit_bot - lit_top)
        col = (int(95 + 160 * k), int(64 + 140 * k), int(22 + 100 * k))
        d.line([(x0, yy), (x1, yy)], fill=col)
    # 열린 안 십자가
    cross(d, (x0 + x1) // 2, y0 + 88, 96, (10, 95, 67))
    # 셔터 슬랫 (아래 절반)
    yy = lit_bot
    i = 0
    while yy < y1:
        d.rectangle([x0, yy, x1, yy + 11], fill=(42, 51, 54) if i % 2 == 0 else (58, 71, 75))
        d.line([(x0, yy + 11), (x1, yy + 11)], fill=(22, 28, 30), width=2)
        yy += 22; i += 1
    # 셔터 박스
    d.rectangle([x0, y0, x1, y0 + 12], fill=(58, 69, 73))
    d.rectangle([x0, y0, x1, y0 + 3], fill=(94, 108, 113))
    # 하단 잠금 손잡이
    d.rounded_rectangle([(x0 + x1) // 2 - 26, y1 - 18, (x0 + x1) // 2 + 26, y1 - 9], radius=2, fill=(15, 20, 21), outline=(85, 99, 106))
    # 바닥 빛 웅덩이
    d.ellipse([x0 + 40, y1 + 2, x1 - 40, y1 + 26], fill=(40, 46, 44))


def make(path, kicker, title, sub, time_txt="23:00", badge=None):
    img, d = base_canvas()
    shopfront(d, img)
    # 상단 브랜드
    cross(d, 74, 64, 22, GREEN_HI)
    d.text((98, 48), "밤약국 셔터", font=font(28, "m"), fill=INK)
    d.text((98, 86), kicker, font=font(17, "mono"), fill=FAINT)
    # 시계
    if time_txt:
        d.text((56, 132), time_txt, font=font(84, "mono"), fill=INK)
        d.text((58, 226), "밤 시간 · 문 연 곳만 불이 켜집니다", font=font(17, "r"), fill=DIM)
    # 제목
    fsize = 60 if len(title) <= 26 else (50 if len(title) <= 42 else 42)
    f = font(fsize, "m")
    lines = wrap(d, title, f, 740, max_lines=3)
    y = 286 if time_txt else 150
    for ln in lines:
        d.text((56, y), ln, font=f, fill=INK)
        y += int(fsize * 1.2)
    # 배지
    if badge:
        bw = int(d.textlength(badge, font=font(24, "mono"))) + 30
        yb = min(y + 12, 524)
        d.rounded_rectangle([56, yb, 56 + bw, yb + 46], radius=3, fill=GREEN)
        d.text((70, yb + 9), badge, font=font(24, "mono"), fill=(255, 255, 255))
        y = yb + 56
    # 부제
    f2 = font(21, "r")
    yy = max(y + 12, 528)
    for ln in wrap(d, sub, f2, 740, max_lines=2):
        d.text((56, yy), ln, font=f2, fill=DIM)
        yy += 29
    # 하단 측정 주
    wk = SNAP["week"]
    d.text((56, 592), f"GenRank.com API v2 · {wk['label']} · 방법론 v{wk['methodology_version']} · 공공심야약국 공개 데이터", font=font(15, "mono"), fill=FAINT)
    img.save(path, optimize=True)


def main():
    os.makedirs(OUT, exist_ok=True)
    wk = SNAP["week"]
    gap = SNAP["genrank"]["gap"]
    gp = SNAP["public"]["stats"]

    # 홈 — 기본 시나리오(서울 강남구, 목 23:00)
    recs = SB.pharmacies_in(SNAP, SB.DEFAULT["region"])
    op = [r for r in recs if SB.is_open(r, SB.DEFAULT["dow"], 23 * 60)]
    make(os.path.join(OUT, "home.png"), "밤 10시 이후 · 공공심야약국 × AI 상비약",
         f"밤 11시, 문 연 약국은\n{len(op)}곳뿐이다",
         f"서울 강남구 · 목요일 23:00 · 이 동네 공공심야약국 {len(recs)}곳 중 {len(op)}곳",
         time_txt="23:00", badge=f"AI {gap['n_answers']}답변 중 24시간 약국 언급 {gap['counts']['24시간']}건")

    for s in SNAP["genrank"]["symptoms"]:
        fv = s["first_votes"][0] if s["first_votes"] else None
        badge = f"1순위 {fv['name']} · AI 6곳 중 {fv['votes']}곳" if fv else "이름을 꼽은 답 없음"
        make(os.path.join(OUT, f"symptom-{s['symptom_slug']}.png"), f"증상 · {s['symptom_label']} · GenRank {wk['label']}",
             s["text"], f"답변 {s['n_responses']}건 원문 · ‘약국’ {s['mentions']['약국']}회 · ‘24시간’ {s['mentions']['24시간']}회",
             time_txt="", badge=badge)

    qs = list(SNAP["genrank"]["symptoms"]) + list(SNAP["genrank"]["night_questions"])
    for q in qs:
        make(os.path.join(OUT, f"q-{q['slug']}.png"), "질문 · AI 6곳 답변 원문",
             "“" + q["text"] + "”", f"답변 {q['n_responses']}건 원문 · ‘약국’ {q['mentions']['약국']}회 · ‘24시간’ {q['mentions']['24시간']}회",
             time_txt="")

    for i, dd in enumerate(SNAP["public"]["districts"], 1):
        recs = SB.pharmacies_in(SNAP, dd["name"])
        op = [r for r in recs if SB.is_open(r, SB.DEFAULT["dow"], 23 * 60)]
        make(os.path.join(OUT, f"region-{i:03d}.png"), "공공심야약국 공개 데이터",
             f"{dd['name']} 밤 11시\n문 연 약국 {len(op)}곳",
             f"공공심야약국 {len(recs)}곳(최신본 {dd['latest']} · 전국 목록 {dd['legacy']}) · 목요일 23:00 기준",
             time_txt="23:00")

    make(os.path.join(OUT, "found.png"), "현실의 구멍 · 실측 기록",
         f"AI {gap['n_answers']}답변, 24시간 약국을\n말한 답은 {gap['counts']['24시간']}개",
         f"‘약국’ {gap['counts']['약국']}/{gap['n_answers']} · 닫힌 약국 대안 {gap['counts']['닫힌 약국 대안']}/{gap['n_answers']} · ‘24시간’ {gap['counts']['24시간']}/{gap['n_answers']}",
         time_txt="")
    make(os.path.join(OUT, "how.png"), "데이터 · 방법 · 한계",
         "이 숫자는 어디서 왔나",
         f"GenRank.com API v2 {wk['start']} 주 · 방법론 v{wk['methodology_version']} · 공공심야약국 {gp['n_pharmacies']}곳·{gp['n_sources']}개 출처",
         time_txt="")
    make(os.path.join(OUT, "design.png"), "디자인 노트",
         "표가 아니라 셔터다",
         "밤 아스팔트 · 닫힌 철제 셔터 · 열린 약국만 켜지는 초록 십자가",
         time_txt="23:00")
    # 밤의 셔터 (/night/)
    nc = [sum(1 for r in SNAP["public"]["pharmacies"] if SB.is_open(r, SB.DEFAULT["dow"], SB.SLOT_MIN[k])) for k in (0, 2, 4, 6, 8)]
    make(os.path.join(OUT, "night.png"), f"전국 공공심야약국 {gp['n_pharmacies']}곳 셔터 판 · 21:00 → 01:00",
         f"21:00 {nc[0]}곳, 22:00 {nc[1]}곳\n23:00 {nc[2]}곳, 01:00 {nc[4]}곳",
         f"전국 {gp['n_pharmacies']}곳 · {gp['n_districts']}개 시군구 · 새벽 1시 {nc[4]}곳 · 목요일 기준",
         time_txt="01:00")
    # 브랜드 페이지 (/b/<slug>/) 30곳
    for i, item in enumerate(SNAP["genrank"]["otc_category"]["rankings"], 1):
        make(os.path.join(OUT, f"brand-{i:02d}.png"), f"GenRank 상비약 브랜드 순위 {i}위",
             item["name"], f"{item['name']} · 점수 {item['score']:.1f} · 일반의약품 및 상비약 {i}위",
             time_txt="")
    # 카테고리 페이지 (/c/<key>/)
    for cat in (SNAP["genrank"]["otc_category"], SNAP["genrank"]["convenience"]):
        make(os.path.join(OUT, f"cat-{cat['key']}.png"), "GenRank.com 카테고리",
             cat["name"], f"활성 질문 {cat['questions_total']}개 · 브랜드 {cat['brands']}개 · {wk['label']}",
             time_txt="")
    n = len([f for f in os.listdir(OUT) if f.endswith(".png")])
    print("og images:", n)


if __name__ == "__main__":
    main()
