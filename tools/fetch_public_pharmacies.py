#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""공공데이터포털 파일데이터(공공심야약국 등) 다운로드 — 로그인 없이 파일데이터만.
각 데이터셋 페이지의 fn_fileDataDown(pk, uddi, ...) 인자를 읽어
/tcs/dss/selectFileDataDownload.do → /cmm/cmm/fileDownload.do 로 원본 파일을 받는다.
"""
from __future__ import annotations
import json, os, re, sys, time
from datetime import datetime, timezone, timedelta
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "public", "datagokr")
KST = timezone(timedelta(hours=9))
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
       "Accept-Language": "ko-KR,ko;q=0.9"}
S = requests.Session(); S.headers.update(HDR)

def fetch_one(pk: str):
    url = f"https://www.data.go.kr/data/{pk}/fileData.do"
    r = S.get(url, timeout=40)
    if r.status_code != 200:
        print("  page", pk, r.status_code); return None
    h = r.text
    m = re.search(r"fn_fileDataDown\('" + re.escape(pk) + r"',\s*'([^']+)',\s*'([^']*)',\s*'([^']*)',\s*'([^']*)'\)", h)
    if not m:
        m2 = re.search(r"fn_fileDataDown\(([^)]*)\)", h)
        print("  no fn_fileDataDown match", pk, m2.group(0) if m2 else None); return None
    uddi, a3, a4, a5 = m.group(1), m.group(2), m.group(3), m.group(4)
    # 제목/수정일 메타
    title = None
    t = re.search(r"<title>([^<]+)</title>", h)
    if t: title = t.group(1).strip()
    d = os.path.join(OUT, pk); os.makedirs(d, exist_ok=True)
    # POST download info
    r2 = S.post("https://www.data.go.kr/tcs/dss/selectFileDataDownload.do", data={
        "publicDataPk": pk, "publicDataDetailPk": uddi, "atchFileId": "", "fileDetailSn": a4 or "1",
        "publicDataTyCode": "PR0051"}, timeout=40, headers={"Referer": url})
    try:
        j = r2.json()
    except Exception:
        print("  bad json", pk, r2.status_code, r2.text[:120]); return None
    if not j.get("status"):
        print("  status false", pk, str(j)[:200]); return None
    atch = j["atchFileId"]; sn = j["fileDetailSn"]
    info = j.get("dataSetFileDetailInfo") or {}
    data_nm = info.get("dataNm") or info.get("publicDataSj") or pk
    ext = info.get("atchFileExtsn") or "csv"
    orig = info.get("orginlFileNm") or f"{data_nm}.{ext}"
    # final download
    r3 = S.get("https://www.data.go.kr/cmm/cmm/fileDownload.do", params={
        "atchFileId": atch, "fileDetailSn": sn, "dataNm": data_nm}, timeout=60, headers={"Referer": url})
    if r3.status_code != 200 or len(r3.content) < 10:
        print("  file dl fail", pk, r3.status_code, len(r3.content)); return None
    safe = re.sub(r"[^0-9A-Za-z가-힣._-]+", "_", orig)[:80]
    fp = os.path.join(d, safe)
    open(fp, "wb").write(r3.content)
    meta = {"pk": pk, "page_url": url, "dataNm": data_nm, "origFileNm": orig, "ext": ext,
            "atchFileId": atch, "fileDetailSn": sn, "row_count": info.get("atchFileCo"),
            "provider": info.get("insttNm") or info.get("provdInstt"),
            "updt": info.get("updtDt"), "regist": info.get("registDt"),
            "fetched_at": datetime.now(KST).isoformat(timespec="seconds"),
            "file": fp, "bytes": len(r3.content)}
    json.dump(meta, open(os.path.join(d, "_meta.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"  OK {pk} {data_nm} :: {safe} ({len(r3.content)} bytes, rows={info.get('atchFileCo')})")
    return meta

def main():
    ids = sys.argv[1:] or ["15054009","15127987","15043697","15085049","15102457","15143815","15143001","15144354","15155784","15166846","15162172","15040222","15142994"]
    for pk in ids:
        print("==", pk)
        try:
            fetch_one(pk)
        except Exception as e:
            print("  ERR", pk, repr(e))
        time.sleep(1.5)

if __name__ == "__main__":
    main()
