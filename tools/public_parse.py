#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""공공심야약국 공개 데이터 정규화 — data/public/ 원자료 → 표준 레코드.

원자료:
 - data/public/nemc_simya.txt  (국립중앙의료원·대한약사회 전국 공공심야약국 운영 정보 PDF, 2024-01 작성)
 - data/public/datagokr/<pk>/  (data.go.kr 지자체 파일데이터 2025~2026 최신본)
각 레코드는 출처(source)·기준일(basis_date)을 그대로 보존한다.
"""
from __future__ import annotations
import csv, glob, io, json, os, re
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUB = os.path.join(ROOT, "data", "public")
DG = os.path.join(PUB, "datagokr")

DAY_ORDER = ["일", "월", "화", "수", "목", "금", "토"]  # index 0=Sun
DAY_INDEX = {"일": 0, "월": 1, "화": 2, "수": 3, "목": 4, "금": 5, "토": 6}
PROVINCES = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"]
FULL_PROVINCE = {
    "서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시", "인천": "인천광역시",
    "광주": "광주광역시", "대전": "대전광역시", "울산": "울산광역시", "세종": "세종특별자치시",
    "경기": "경기도", "강원": "강원특별자치도", "충북": "충청북도", "충남": "충청남도",
    "전북": "전북특별자치도", "전남": "전라남도", "경북": "경상북도", "경남": "경상남도", "제주": "제주특별자치도",
}

def hm_to_min(s: str):
    m = re.match(r"^\s*(\d{1,2})\s*[:시]\s*(\d{2})?\s*$", s.strip())
    if not m:
        return None
    h = int(m.group(1)); mi = int(m.group(2) or 0)
    return h * 60 + mi

def parse_time_label(s: str):
    """'22:00', '24:00', '23:59', '익일 01:00', '01:00', '00:00' → 분(0..1440+). 익일 표시는 +1440."""
    s = s.strip().replace("시", ":").replace("분", "")
    nxt = bool(re.search(r"익일|다음\s*날|새벽", s))
    m = re.search(r"(\d{1,2})(?::|\s)?(\d{2})?", s)
    if not m: return None
    h = int(m.group(1)); mi = int(m.group(2) or 0)
    v = h * 60 + mi
    if nxt and v < 12 * 60: v += 1440
    return v

def parse_hours_text(txt: str):
    """'22:00~01:00', '22:00~익일01:00', '20:00~익일 1시', '22시~익일 2시', '09:00-24:00' → (start,end,note)"""
    if not txt: return None
    t = txt.strip()
    note = ""
    m24 = re.search(r"24\s*시간\s*운영", t)
    if m24: note = "24시간 운영 표기"
    m = re.search(r"(\d{1,2}\s*[:시]\s*\d{0,2})\s*[~\-–]\s*(익일\s*)?(\d{1,2}\s*[:시]\s*\d{0,2})", t)
    if not m: return None
    def tomin(x):
        x = x.replace(" ", "").replace("시", ":")
        if x.endswith(":"): x += "00"
        hh, mm = x.split(":")[:2]
        return int(hh) * 60 + int(mm or 0)
    st = tomin(m.group(1)); en = tomin(m.group(3))
    if m.group(2) and en < 12 * 60: en += 1440
    return st, en, note

def parse_days(text: str):
    """요일 제한 텍스트 → (days set or None=all, note). None이면 전 요일."""
    t = (text or "").strip()
    if not t: return None, ""
    note = t
    # 휴무 표현
    days = set(range(7))
    m_off = re.search(r"(토|일|월|화|수|목|금)요일\s*미운영", t)
    if m_off:
        days.discard(DAY_INDEX[m_off.group(1)]); return days, note
    if "둘째" in t and "넷째" in t and "휴무" in t:
        # '월~토/ 둘째, 넷째 토요일 휴무'
        mm = re.search(r"(월)\s*[~\-]\s*(토)", t)
        if mm:
            return set(range(1, 7)), note
    # 범위 '월~금'
    m_rng = re.search(r"(월|화|수|목|금|토|일)\s*[~\-]\s*(월|화|수|목|금|토|일)", t)
    if m_rng:
        a, b = DAY_INDEX[m_rng.group(1)], DAY_INDEX[m_rng.group(2)]
        # 한국식 월..일 순서
        seq = [1, 2, 3, 4, 5, 6, 0]
        ia, ib = seq.index(a), seq.index(b)
        return set(seq[ia:ib + 1]), note
    found = {DAY_INDEX[c] for c in "월화수목금토일" if c in t}
    if found:
        return found, note
    return None, ""

def norm_district(province: str, district: str) -> tuple[str, str]:
    """시도 약칭과 시군구를 표준화(예: 경기 김포시, 서울 강남구)."""
    p = (province or "").strip()
    for full, short in [(v, k) for k, v in FULL_PROVINCE.items()]:
        if p.startswith(full): p = short
    p = p.replace("특별자치도", "").replace("특별자치시", "").replace("특별시", "").replace("광역시", "").replace("도", "")[:2]
    if p == "전남광주": p = "광주"
    d = (district or "").strip()
    return p, d

def parse_nemc():
    """NEMC/대한약사회 PDF 텍스트 → 레코드 목록."""
    path = os.path.join(PUB, "nemc_simya.txt")
    lines = [l.strip() for l in open(path, encoding="utf-8") if l.strip()]
    out = []
    for raw in lines:
        if raw.startswith("(") or raw.startswith("지역명") or raw.startswith("공공심야약국"):
            continue
        if raw.split(" ")[0] not in PROVINCES:
            continue
        # 한 줄에 두 약국이 붙어 나온 행 분리: '... 101호경북 경산시 큰경북약국 ...'
        chunks = re.split(r"(?<=호)(?=(?:경북|경기|서울|부산|대구|인천|광주|대전|울산|세종|강원|충북|충남|전북|전남|경남|제주)\s+\S*[시군구]\s+)", raw)
        chunks = [c.strip() for c in chunks if c.strip()]
        for line in chunks:
            toks = line.split()
            if len(toks) < 6: continue
            prov, dist = toks[0], toks[1]
            phone_idx = None
            for i, tk in enumerate(toks):
                if i >= 2 and re.fullmatch(r"(0\d{1,2}|0507|010)[-‐]\d{3,4}[-‐]\d{4}", tk):
                    phone_idx = i; break
            if phone_idx is None: continue
            mid = " ".join(toks[2:phone_idx])
            addr = " ".join(toks[phone_idx + 1:])
            phone = toks[phone_idx]
            mh = re.search(r"(\d{1,2}:\d{2}\s*~\s*(?:익일\s*)?\d{1,2}:\d{2})", mid)
            if not mh: continue
            name = mid[:mh.start()].strip()
            rest = mid[mh.end():].strip()
            h = parse_hours_text(mh.group(1))
            if not h: continue
            st, en, hnote = h
            days, dnote = parse_days(rest)
            out.append({
                "name": name, "province": prov, "district": dist, "address": addr, "phone": phone,
                "hours_text": mh.group(1).replace(" ", "") + (f" {rest}" if rest else ""),
                "start_min": st, "end_min": en, "days": sorted(days) if days is not None else list(range(7)),
                "days_text": rest or "전 요일", "notes": [x for x in [hnote, dnote] if x],
                "source_id": "nemc-2024",
                "source_name": "국립중앙의료원·대한약사회 공공심야약국 운영 정보 (전국)",
                "source_url": "https://media.nemc.or.kr/file/download_file_encrypt.do?fileitemno=0a31abe4e31d03223c0531d0c4bc24e1",
                "basis_date": "2024-01-04",
                "lat": None, "lon": None, "start_known": True,
                "raw_hours": mh.group(1) + (" " + rest if rest else ""),
            })
    return out

def read_csv_any(path):
    b = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp949", "euc-kr"):
        try:
            t = b.decode(enc); break
        except Exception:
            t = None
    if t is None: t = b.decode("utf-8", "replace")
    return list(csv.DictReader(io.StringIO(t)))

def meta_of(pk):
    p = os.path.join(DG, pk, "_meta.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}

def parse_datagokr():
    out = []
    def add(**kw):
        kw.setdefault("lat", None); kw.setdefault("lon", None); kw.setdefault("notes", [])
        out.append(kw)

    # 15054009 대구 12
    pk = "15054009"; m = meta_of(pk)
    for p in glob.glob(os.path.join(DG, pk, "*.csv")):
        for r in read_csv_any(p):
            h = parse_hours_text(r.get("운영시간", ""))
            if not h: continue
            add(name=r["약국명"].strip(), province="대구", district=r["구군"].strip(), address=r["주소"].strip(), phone=r["전화"].strip(),
                hours_text=r["운영시간"].strip(), start_min=h[0], end_min=h[1], days=list(range(7)), days_text="전 요일",
                source_id=pk, source_name=m.get("dataNm", "대구광역시_공공심야약국"), source_url=m.get("page_url", ""),
                basis_date="2026-09-21", raw_hours=r["운영시간"].strip(), start_known=True)

    # 15127987 부산 19 — 시간 컬럼 없음, 데이터 설명(22:00~익일 01:00, 연중무휴)
    pk = "15127987"; m = meta_of(pk)
    for p in glob.glob(os.path.join(DG, pk, "*.csv")):
        for r in read_csv_any(p):
            add(name=r["약국명"].strip(), province="부산", district=r["관리지역"].strip(), address=r["소재지(도로명)"].strip(), phone=r["전화번호"].strip(),
                hours_text="22:00~01:00 (데이터 설명)", start_min=22*60, end_min=25*60, days=list(range(7)), days_text="연중무휴(데이터 설명)",
                source_id=pk, source_name=m.get("dataNm", "부산광역시_공공심야약국"), source_url=m.get("page_url", ""),
                basis_date=(r.get("데이터 기준일") or "2026-08-10").strip(), raw_hours="22:00~01:00", start_known=True,
                notes=["CSV에 운영시간 컬럼이 없어 데이터 설명(야간 22시~익일 01시, 연중무휴) 기준"])

    # 15085049 인천 35 — 운영일(365일/주N일(요일)), 시간은 데이터 설명 22:00~01:00
    pk = "15085049"; m = meta_of(pk)
    for p in glob.glob(os.path.join(DG, pk, "*.csv")):
        for r in read_csv_any(p):
            days, dnote = parse_days(r.get("운영일", ""))
            add(name=r["약국명"].strip(), province="인천", district=r["군_구"].strip(), address=("인천광역시 " + r["소재지"].strip()), phone=r["연락처"].strip(),
                hours_text="22:00~01:00 (데이터 설명)", start_min=22*60, end_min=25*60,
                days=sorted(days) if days is not None else list(range(7)), days_text=r.get("운영일", "").strip(),
                source_id=pk, source_name=m.get("dataNm", "인천광역시_공공 심야 약국 현황"), source_url=m.get("page_url", ""),
                basis_date="2026-02-28", raw_hours="22:00~01:00", start_known=True,
                notes=["운영일 컬럼 기준", "시간은 데이터 설명(밤 10시~새벽 1시) 기준"])

    # 15043697 제주 6 — 운영종료시간 + 운영요일만 (시작 시각 없음 → NEMC 같은 약국 시작 시각 보완)
    pk = "15043697"; m = meta_of(pk)
    for p in glob.glob(os.path.join(DG, pk, "*.csv")):
        for r in read_csv_any(p):
            en = parse_time_label(r.get("운영종료시간", ""))
            if en is None: continue
            days, dnote = parse_days(r.get("운영요일", ""))
            add(name=r["약국명"].strip(), province="제주", district=(r.get("행정시", "") + " " + r.get("읍면동", "")).strip(),
                address=r["소재지"].strip(), phone="",
                hours_text=f"~{r['운영종료시간'].strip()}", start_min=None, end_min=en,
                days=sorted(days) if days is not None else list(range(7)), days_text=r.get("운영요일", "").strip(),
                source_id=pk, source_name=m.get("dataNm", "제주특별자치도_공공심야약국현황"), source_url=m.get("page_url", ""),
                basis_date=(r.get("데이터기준일자") or "2026-09-05").strip(), raw_hours=f"종료 {r['운영종료시간'].strip()}",
                start_known=False, notes=["CSV에 운영종료시간만 있음"])

    # 15102457 파주 5 — 요일별 시작/종료
    pk = "15102457"; m = meta_of(pk)
    for p in glob.glob(os.path.join(DG, pk, "*.csv")):
        for r in read_csv_any(p):
            add(name=r["약국명"].strip(), province="경기", district="파주시", address=(r.get("소재지도로명주소") or "").strip(), phone=(r.get("전화번호") or "").strip(),
                hours_text="요일별 상이", start_min=None, end_min=None, days=list(range(7)), days_text="요일별",
                source_id=pk, source_name=m.get("dataNm", "경기도 파주시_공공심야약국"), source_url=m.get("page_url", ""),
                basis_date=(r.get("데이터기준일자") or "2026-09-07").strip(), raw_hours="요일별 운영시간 컬럼",
                start_known=True, notes=["요일별 운영시간(평일/토/일/공휴일) 컬럼 사용"],
                lat=float(r["위도"]) if r.get("위도") else None, lon=float(r["경도"]) if r.get("경도") else None,
                per_day={
                    "weekday": {"start": parse_time_label(r.get("평일운영시작시간", "")), "end": parse_time_label(r.get("평일운영종료시간", "")),
                                 "break": (parse_time_label(r.get("평일휴게시작시간", "")), parse_time_label(r.get("평일휴게종료시간", "")))},
                    "sat": {"start": parse_time_label(r.get("토요일운영시작시간", "")), "end": parse_time_label(r.get("토요일운영종료시간", "")),
                             "break": (parse_time_label(r.get("토요일휴게시작시간", "")), parse_time_label(r.get("토요일휴게종료시간", "")))},
                    "sun": {"start": parse_time_label(r.get("일요일운영시작시간", "")), "end": parse_time_label(r.get("일요일운영종료시간", "")),
                             "break": (parse_time_label(r.get("일요일휴게시작시간", "")), parse_time_label(r.get("일요일휴게종료시간", "")))},
                    "holiday": {"start": parse_time_label(r.get("공휴일운영시작시간", "")), "end": parse_time_label(r.get("공휴일운영종료시간", "")),
                                 "break": (parse_time_label(r.get("공휴일휴게시작시간", "")), parse_time_label(r.get("공휴일휴게종료시간", "")))},
                })

    # 15143815 전주 7 — 비고(종료 시각만)
    pk = "15143815"; m = meta_of(pk)
    for p in glob.glob(os.path.join(DG, pk, "*.csv")):
        for r in read_csv_any(p):
            note = (r.get("비고") or "").strip()
            en = None
            m1 = re.search(r"(\d{1,2}:\d{2})까지", note)
            if m1:
                en = parse_time_label(m1.group(1))
                if en is not None and en < 12 * 60: en += 1440  # '익일 01:00' / '24:00'
            add(name=r["기관명"].strip(), province="전북", district=r["주소"].split()[1] if len(r["주소"].split()) > 1 else "", address=r["주소"].strip(), phone=r["전화번호"].strip(),
                hours_text=note, start_min=None, end_min=en, days=list(range(7)), days_text="전 요일",
                source_id=pk, source_name=m.get("dataNm", "전북특별자치도 전주시_공공심야약국"), source_url=m.get("page_url", ""),
                basis_date="2025-06-09", raw_hours=note, start_known=False, notes=["비고에 종료 시각만 표기"])

    # 15143001 광주 남구 2 — 요일별 시간
    pk = "15143001"; m = meta_of(pk)
    for p in glob.glob(os.path.join(DG, pk, "*.csv")):
        for r in read_csv_any(p):
            st = parse_time_label(r.get("평일운영시작시간", "")); en = parse_time_label(r.get("평일운영종료시간", ""))
            if en is not None and en <= 12 * 60: en += 1440
            days, _ = parse_days(r.get("운영요일", ""))
            add(name=r["약국명"].strip(), province="광주", district="남구", address=r["소재지도로명주소"].strip(), phone=r["전화번호"].strip(),
                hours_text=f"{r.get('평일운영시작시간','')}~{r.get('평일운영종료시간','')}", start_min=st, end_min=en,
                days=sorted(days) if days is not None else list(range(7)), days_text=r.get("운영요일", "").strip(),
                source_id=pk, source_name=m.get("dataNm", "전남광주통합특별시 남구_공공심야약국"), source_url=m.get("page_url", ""),
                basis_date=(r.get("데이터기준일자") or "2026-05-12").strip(), raw_hours=f"{r.get('평일운영시작시간','')}~{r.get('평일운영종료시간','')}",
                start_known=True, notes=["평일·주말·공휴일 운영시간 컬럼"])

    # 15144354 김해 2 — 운영시간 22:00~01:00, 운영일 일요일, 운영주기 4주연속
    pk = "15144354"; m = meta_of(pk)
    for p in glob.glob(os.path.join(DG, pk, "*.csv")):
        for r in read_csv_any(p):
            h = parse_hours_text(r.get("운영시간", ""))
            days, _ = parse_days(r.get("운영일", ""))
            add(name=r["약국명"].strip(), province="경남", district="김해시", address=r["도로명주소"].strip(), phone=r["전화번호"].strip(),
                hours_text=r["운영시간"].strip() + f" ({r.get('운영일','')} {r.get('운영주기','')})", start_min=h[0] if h else None, end_min=h[1] if h else None,
                days=sorted(days) if days is not None else list(range(7)), days_text=f"{r.get('운영일','')} {r.get('운영주기','')}".strip(),
                source_id=pk, source_name=m.get("dataNm", "경상남도 김해시_공공심야약국 현황"), source_url=m.get("page_url", ""),
                basis_date=(r.get("데이터 기준일") or "2026-09-04").strip(), raw_hours=r["운영시간"].strip(), start_known=True,
                lat=float(r["위도"]) if r.get("위도") else None, lon=float(r["경도"]) if r.get("경도") else None)

    # 15155784 서울 중구 2
    pk = "15155784"; m = meta_of(pk)
    for p in glob.glob(os.path.join(DG, pk, "*.csv")):
        for r in read_csv_any(p):
            h = parse_hours_text(r.get("운영시간", ""))
            days, _ = parse_days(r.get("운영요일", ""))
            add(name=r["약국명"].strip(), province="서울", district="중구", address=r["주소"].strip(), phone=r["전화번호"].strip(),
                hours_text=r["운영시간"].strip(), start_min=h[0] if h else None, end_min=h[1] if h else None,
                days=sorted(days) if days is not None else list(range(7)), days_text=r.get("운영요일", "").strip(),
                source_id=pk, source_name=m.get("dataNm", "서울특별시 중구_공공심야약국"), source_url=m.get("page_url", ""),
                basis_date="2026-12-08", raw_hours=r["운영시간"].strip(), start_known=True,
                lat=float(r["위도"]) if r.get("위도") else None, lon=float(r["경도"]) if r.get("경도") else None)

    # 15162172 서울 서초구 2
    pk = "15162172"; m = meta_of(pk)
    for p in glob.glob(os.path.join(DG, pk, "*.csv")):
        for r in read_csv_any(p):
            h = parse_hours_text(r.get("운영시간", ""))
            days, _ = parse_days(r.get("운영요일", ""))
            add(name=r["약국명칭"].strip(), province="서울", district="서초구", address=r["도로명주소"].strip(), phone=r["약국전화번호"].strip(),
                hours_text=r["운영시간"].strip(), start_min=h[0] if h else None, end_min=h[1] if h else None,
                days=sorted(days) if days is not None else list(range(7)), days_text=r.get("운영요일", "").strip(),
                source_id=pk, source_name=m.get("dataNm", "서울특별시 서초구_공공심야약국"), source_url=m.get("page_url", ""),
                basis_date=(r.get("데이터기준일자") or "2026-08-27").strip(), raw_hours=r["운영시간"].strip(), start_known=True,
                lat=float(r["위도"]) if r.get("위도") else None, lon=float(r["경도"]) if r.get("경도") else None)

    # 15166846 울산 남구 2 (공공심야약국 행만) + 달빛어린이병원 1
    pk = "15166846"; m = meta_of(pk)
    for p in glob.glob(os.path.join(DG, pk, "*.csv")):
        for r in read_csv_any(p):
            if r.get("구분") != "공공심야약국": continue
            h = parse_hours_text(r.get("운영시간", ""))
            add(name=r["기관명"].strip(), province="울산", district="남구", address=r["주소"].strip(), phone=r["전화번호"].strip(),
                hours_text=r["운영시간"].strip(), start_min=h[0] if h else None, end_min=h[1] if h else None,
                days=list(range(7)), days_text="전 요일", source_id=pk,
                source_name=m.get("dataNm", "울산광역시 남구_달빛어린이병원 및 공공심야약국"), source_url=m.get("page_url", ""),
                basis_date="2026-09-21", raw_hours=r["운영시간"].strip(), start_known=True)
    return out

def fill_start_from_nemc(recs):
    """지자체 최신본에 시작 시각이 없으면, 같은 이름의 NEMC 전국 목록에서 시작 시각을 가져와 병기."""
    nemc = [r for r in recs if r["source_id"] == "nemc-2024"]
    for r in recs:
        if r["source_id"] == "nemc-2024": continue
        if r.get("start_known"): continue
        cand = [n for n in nemc if n["name"].replace(" ", "") == r["name"].replace(" ", "")]
        if cand and r.get("end_min") is not None:
            # 같은 종료 시각을 가진 항목 우선
            same = [n for n in cand if n["end_min"] == r["end_min"]]
            pick = (same or cand)[0]
            r["start_min"] = pick["start_min"]; r["start_known"] = True
            r["notes"].append(f"시작 시각은 대한약사회 전국 목록({pick['hours_text']})에서 보완")
        elif cand and r.get("end_min") is None:
            pick = cand[0]
            r["start_min"] = pick["start_min"]; r["end_min"] = pick["end_min"]; r["start_known"] = True
            r["hours_text"] = pick["hours_text"]
            r["notes"].append("운영시간 컬럼이 없어 대한약사회 전국 목록에서 보완")

def dedupe(recs):
    """같은 (시도, 시군구, 약국명)이 2026 최신본과 2024 전국본에 모두 있으면 2026만 남긴다.
    단 2026본에 시작 시각이 없어 보완한 경우도 2026만 남기고 notes에 남긴다."""
    keys_2026 = set()
    for r in recs:
        if r["source_id"] != "nemc-2024":
            keys_2026.add((r["province"], r["district"].split()[0], r["name"].replace(" ", "")))
    out = []
    for r in recs:
        k = (r["province"], r["district"].split()[0], r["name"].replace(" ", ""))
        if r["source_id"] == "nemc-2024" and k in keys_2026:
            continue
        out.append(r)
    return out

def build():
    nemc = parse_nemc()
    dg = parse_datagokr()
    allrecs = nemc + dg
    fill_start_from_nemc(allrecs)
    allrecs = dedupe(allrecs)
    # id 부여
    for i, r in enumerate(allrecs, 1):
        r["id"] = f"ph{i:03d}"
    return allrecs

if __name__ == "__main__":
    recs = build()
    print("total", len(recs))
    from collections import Counter
    print("by source:", Counter(r["source_id"] for r in recs))
    print("by province:", Counter(r["province"] for r in recs))
    provs = sorted({(r["province"], r["district"]) for r in recs})
    print("districts", len(provs))
    nohours = [r for r in recs if not r.get("start_known")]
    print("no start:", len(nohours), [(r["name"], r["source_id"], r["hours_text"]) for r in nohours])
    json.dump(recs, open(os.path.join(ROOT, "data", "pharmacies_raw_normalized.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
