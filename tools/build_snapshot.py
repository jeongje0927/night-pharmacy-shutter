#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""밤약국 셔터 — 실측 원자료 → data/snapshot.json.

원자료(모두 실제 응답):
 - data/raw/<week>/runs.json, models.json, methodology.json, categories.json
 - data/raw/<week>/questions/*.json      (카테고리별 질문 목록)
 - data/raw/<week>/results_all.json      (활성 질문 결과 109개, 6모델 원문)
 - data/raw/<week>/rankings/*.json       (카테고리 순위)
 - data/public/...                       (공공심야약국 공개 데이터)
숫자 계산은 전부 이 파일 하나에서 한다. 하드코딩 금지.
"""
from __future__ import annotations
import json, os, re
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_ROOT = os.path.join(ROOT, "data", "raw")
KST = timezone(timedelta(hours=9))
sys_path = os.path.join(ROOT, "tools")

import public_parse

SYMPTOMS = [
    # slug, 짧은 이름, 화면 순서
    ("headache", "두통", "health-otc-best-pain-relief"),
    ("cold", "감기", "health-otc-best-cold-medicine-2"),
    ("digestion", "체했을 때", "health-otc-best-digestive"),
    ("muscle", "근육통", "health-otc-best-pain-patch"),
    ("wound", "상처", "health-otc-best-ointment"),
    ("allergy", "비염", "health-otc-best-allergy"),
    ("gums", "잇몸", "health-otc-best-gum-medicine"),
    ("cabinet", "가정 상비약", "over-counter-medicines-family-medicine-cabinet-ko"),
]
NIGHT_Q = [
    ("night-holiday-open-clinics", "밤·휴일 문 여는 의원"),
    ("health-pediatrics-best-night-care", "야간 진료 소아과"),
    ("health-pediatrics-best-night-care-2", "소아 응급실"),
    ("health-telemedicine-best-general-2", "밤·주말 비대면 진료"),
]
CONV_Q = [
    "convenience-store-chains", "convenience-store-desserts", "convenience-store-franchises-to-open",
    "convenience-store-lunch-boxes", "convenience-stores-buy-one-get-one",
]

# 응답 원문에서 세는 키워드 (정규식, 실제 응답 텍스트에만 적용)
MENTION_PATTERNS = {
    "약국": r"약국",
    "약사": r"약사",
    "편의점": r"편의점",
    "24시간": r"24\s*시간|24\s*시",
    "휴일·주말·공휴일": r"휴일|주말|공휴일",
    "밤·야간·심야": r"야간|심야|한밤|밤에|밤늦|새벽",
    "공공심야약국·휴일지킴이·e-gen": r"공공심야약국|휴일지킴이|e-gen|응급의료포털|129|1339",
    "처방": r"처방",
}
# "약국이 닫혔을 때의 대안" — 야간/휴일/주말 문맥과 '편의점'이 같은 응답에 함께 있어야 센다
CLOSED_PAT = r"(야간|심야|휴일|주말|공휴일|밤|문을?\s*닫|닫힌)"
ALT_PAT = r"편의점"

def latest_week(raw_root):
    weeks = sorted([d for d in os.listdir(raw_root) if re.match(r"^\d{4}-\d{2}-\d{2}$", d)])
    return weeks[-1]

def week_label(ws: str) -> str:
    return f"{ws} 주 측정"

def genrank_q_url(slug): return f"https://www.genrank.com/ko-kr/q/{slug}"
def genrank_c_url(key): return f"https://www.genrank.com/ko-kr/c/{key}"
def genrank_e_url(slug): return f"https://www.genrank.com/ko-kr/e/{slug}"

def norm_entities(resp):
    ents = resp.get("entities") or []
    out = []
    for e in ents:
        out.append({"id": e.get("id"), "slug": e.get("slug"), "name": e.get("name"), "rank": e.get("rank"), "role": e.get("role")})
    return out

def build_question_result(r, models_by_id):
    q = r["question"]
    responses = []
    first_votes = Counter()
    mention_total = Counter()
    first_by_model = []
    for resp in r.get("responses") or []:
        txt = resp.get("response_text") or ""
        ents = norm_entities(resp)
        # 그 모델이 첫 번째로 꼽은 약 = rank 최소 (없으면 목록 첫 항목)
        first = None
        if ents:
            cand = sorted(ents, key=lambda e: (e["rank"] if isinstance(e["rank"], int) else 99))
            first = cand[0]["name"]
            first_votes[first] += 1
        for e in ents:
            mention_total[e["name"]] += 1
        flags = {k: bool(re.search(p, txt)) for k, p in MENTION_PATTERNS.items()}
        flags["닫힌 약국 대안"] = bool(re.search(CLOSED_PAT, txt) and re.search(ALT_PAT, txt))
        m = models_by_id.get(resp["model_id"], {})
        responses.append({
            "model_id": resp["model_id"], "model_name": m.get("name") or resp["model_id"],
            "provider": m.get("provider"), "weight": m.get("weight"),
            "measured_at": resp.get("measured_at"), "route": resp.get("route"),
            "url": genrank_q_url(q["slug"]),
            "text": txt,
            "entities": ents,
            "citations": [{"url": c.get("url"), "domain": c.get("domain"), "title": c.get("title")} for c in (resp.get("citations") or [])][:8],
            "flags": flags,
            "first": first,
        })
        first_by_model.append({"model_id": resp["model_id"], "model_name": m.get("name"), "first": first})
    n = len(responses)
    mcounts = {k: sum(1 for x in responses if x["flags"][k]) for k in list(MENTION_PATTERNS) + ["닫힌 약국 대안"]}
    return {
        "slug": q["slug"], "text": q["text"], "intent": q.get("intent"), "topic": q.get("topic"),
        "url": genrank_q_url(q["slug"]),
        "categories": q.get("categories") or [],
        "status": q.get("status"),
        "n_responses": n,
        "responses": responses,
        "first_by_model": first_by_model,
        "first_votes": [{"name": k, "votes": v} for k, v in first_votes.most_common()],
        "entity_model_counts": [{"name": k, "models": v} for k, v in mention_total.most_common(20)],
        "mentions": mcounts,
        "entities": [{"name": e.get("name"), "slug": e.get("slug")} for e in (r.get("entities") or [])],
    }

def main():
    week = latest_week(RAW_ROOT)
    raw = os.path.join(RAW_ROOT, week)
    runs = json.load(open(os.path.join(raw, "runs.json"), encoding="utf-8"))
    models_doc = json.load(open(os.path.join(raw, "models.json"), encoding="utf-8"))
    method = json.load(open(os.path.join(raw, "methodology.json"), encoding="utf-8"))
    cats = json.load(open(os.path.join(raw, "categories.json"), encoding="utf-8"))
    results_doc = json.load(open(os.path.join(raw, "results_all.json"), encoding="utf-8"))
    results = {r["question"]["slug"]: r for r in results_doc["results"]}
    models = models_doc.get("models") or []
    models_by_id = {m["model_id"]: m for m in models}

    run = None
    for r in runs.get("runs") or []:
        if r.get("scope") == "national" and r.get("language") == "ko" and r.get("status") == "completed" and r.get("week_start") == week:
            if run is None or (r.get("completed_at") or "") > (run.get("completed_at") or ""): run = r
    mver = (run or {}).get("methodology_version") or (runs.get("meta") or {}).get("methodology_version") or ""

    cat_by_key = {c["key"]: c for c in cats.get("categories") or []}
    def ranking(key):
        p = os.path.join(raw, "rankings", f"{key}.json")
        if not os.path.exists(p): return None
        return json.load(open(p, encoding="utf-8"))

    # --- OTC 카테고리 + 증상 8개 ---
    otc_key = "products-health-otc"
    otc_cat = cat_by_key.get(otc_key, {})
    otc_rank_doc = ranking(otc_key) or {}
    otc_rankings = [{
        "rank": e.get("rank"), "name": e.get("name"), "slug": e.get("slug"),
        "url": genrank_e_url(e.get("slug")), "score": e.get("score"),
        "prev_rank": e.get("previous_rank"),
        "delta": (None if e.get("previous_rank") is None or e.get("rank") is None else e["previous_rank"] - e["rank"]),
    } for e in otc_rank_doc.get("rankings") or []]

    symptoms = []
    for slug, label, qslug in SYMPTOMS:
        r = results.get(qslug)
        if not r: continue
        qr = build_question_result(r, models_by_id)
        qr.update({"symptom_slug": slug, "symptom_label": label})
        symptoms.append(qr)

    # 전체 gap 집계 (OTC 활성 질문 8개 × 6모델 = 48답변)
    n_ans = sum(s["n_responses"] for s in symptoms)
    gap_counts = Counter()
    for s in symptoms:
        for k, v in s["mentions"].items(): gap_counts[k] += v
    gap = {
        "n_questions": len(symptoms),
        "n_models": len({r["model_id"] for s in symptoms for r in s["responses"]}),
        "n_answers": n_ans,
        "counts": dict(gap_counts),
        "per_question": [{"slug": s["symptom_slug"], "label": s["symptom_label"], "qslug": s["slug"], "n": s["n_responses"], "mentions": s["mentions"]} for s in symptoms],
    }

    # --- 야간·휴일 질문 4개 ---
    night = []
    for slug, label in NIGHT_Q:
        r = results.get(slug)
        if not r: continue
        qr = build_question_result(r, models_by_id)
        qr["label"] = label
        night.append(qr)
    n_night_ans = sum(x["n_responses"] for x in night)
    PHARM_HOURS = re.compile(r"약국[^.\n]{0,30}(운영|영업|문을?\s*열|24\s*시간|야간|심야|휴일)|(야간|심야|휴일|문을?\s*연)[^.\n]{0,20}약국")
    night_gap = {
        "n_questions": len(night), "n_answers": n_night_ans,
        "yakguk": sum(x["mentions"]["약국"] for x in night),
        "emergency": sum(1 for x in night for r in x["responses"] if re.search(r"응급실|119", r["text"])),
        "pharmacy_hours": sum(1 for x in night for r in x["responses"] if PHARM_HOURS.search(r["text"])),
        "per_question": [{"slug": x["slug"], "label": x["label"], "n": x["n_responses"], "약국": x["mentions"]["약국"],
                          "pharmacy_hours": sum(1 for r in x["responses"] if PHARM_HOURS.search(r["text"]))} for x in night],
    }

    # --- 편의점 카테고리 ---
    conv_key = "services-retail-convenience"
    conv_cat = cat_by_key.get(conv_key, {})
    conv_rank_doc = ranking(conv_key) or {}
    conv_rankings = [{"rank": e.get("rank"), "name": e.get("name"), "slug": e.get("slug"), "url": genrank_e_url(e.get("slug")),
                      "score": e.get("score"), "delta": (None if e.get("previous_rank") is None else e["previous_rank"] - e["rank"])}
                     for e in (conv_rank_doc.get("rankings") or [])[:10]]
    conv_qs = []
    for qslug in CONV_Q:
        r = results.get(qslug)
        if not r: continue
        qr = build_question_result(r, models_by_id)
        conv_qs.append({k: qr[k] for k in ("slug", "text", "url", "n_responses", "first_votes", "mentions")})
    # 안전상비의약품 판매업소(광주 남구 최신본)
    safe_otc_rows = 0
    safe_otc_meta = None
    for d in os.listdir(os.path.join(ROOT, "data", "public", "datagokr")):
        mp = os.path.join(ROOT, "data", "public", "datagokr", d, "_meta.json")
        if os.path.exists(mp):
            mm = json.load(open(mp, encoding="utf-8"))
            if "안전상비의약품" in (mm.get("dataNm") or ""):
                safe_otc_meta = mm; safe_otc_rows = int(mm.get("row_count") or 0)

    # --- 공공심야약국 ---
    pharmacists = public_parse.build()
    # 정렬: 시도(가나다) → 시군구 → 약국명
    prov_order = {p: i for i, p in enumerate(["서울", "경기", "인천", "부산", "대구", "광주", "대전", "울산", "세종", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"])}
    pharmacists.sort(key=lambda r: (prov_order.get(r["province"], 99), r["district"], r["name"]))
    for i, r in enumerate(pharmacists, 1): r["id"] = f"ph{i:03d}"

    sources = []
    seen_src = set()
    for r in pharmacists:
        sid = r["source_id"]
        if sid in seen_src: continue
        seen_src.add(sid)
        n = sum(1 for x in pharmacists if x["source_id"] == sid)
        sources.append({"id": sid, "name": r["source_name"], "url": r["source_url"], "basis_date": r["basis_date"], "rows_used": n})
    sources.sort(key=lambda s: (s["basis_date"], s["id"]), reverse=True)

    dmap = defaultdict(lambda: {"total": 0, "latest": 0, "legacy": 0})
    for r in pharmacists:
        k = f"{r['province']} {r['district']}".strip()
        dmap[k]["total"] += 1
        if r["source_id"] == "nemc-2024": dmap[k]["legacy"] += 1
        else: dmap[k]["latest"] += 1
    districts = []
    for k, v in dmap.items():
        p, _, d = k.partition(" ")
        districts.append({"name": k, "province": p, "district": d, "slug": f"{p}-{d}".replace(" ", "-"), **v})
    districts.sort(key=lambda x: (prov_order.get(x["province"], 99), x["district"]))

    # 공공 데이터 기본 통계(목요일 밤 11시 기준 등) — build 시점 계산이 아닌 시간대별 계산은 JS도 동일 로직
    pub_stats = {
        "n_pharmacies": len(pharmacists),
        "n_districts": len(districts),
        "n_sources": len(sources),
        "n_latest_rows": sum(1 for r in pharmacists if r["source_id"] != "nemc-2024"),
        "n_legacy_rows": sum(1 for r in pharmacists if r["source_id"] == "nemc-2024"),
        "n_latest_districts": len({(r["province"], r["district"]) for r in pharmacists if r["source_id"] != "nemc-2024"}),
        "n_start_unknown": sum(1 for r in pharmacists if not r.get("start_known")),
        "safe_otc_rows": safe_otc_rows,
        "safe_otc_source": (safe_otc_meta or {}).get("dataNm"),
        "safe_otc_url": (safe_otc_meta or {}).get("page_url"),
        "safe_otc_basis": (lambda mm: f"{mm[:4]}-{mm[4:6]}-{mm[6:]}" if mm else "")((re.search(r"_(\d{8})$", ((safe_otc_meta or {}).get("dataNm") or "")).group(1) if re.search(r"_(\d{8})$", ((safe_otc_meta or {}).get("dataNm") or "")) else "")),
    }

    snapshot = {
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "week": {"start": week, "label": week_label(week), "methodology_version": mver,
                 "completed_at": (run or {}).get("completed_at"),
                 "questions_total": (run or {}).get("questions_total"),
                 "questions_completed": (run or {}).get("questions_completed"),
                 "runs_source_url": "https://www.genrank.com/api/v2/runs?language=ko"},
        "models": [{"model_id": m["model_id"], "name": m.get("name"), "provider": m.get("provider"), "weight": m.get("weight"), "web_search": m.get("web_search"), "collection": m.get("collection")} for m in models],
        "genrank": {
            "n_categories": cats.get("total"),
            "otc_category": {"key": otc_key, "name": otc_cat.get("name_ko"), "url": genrank_c_url(otc_key),
                             "questions_total": otc_cat.get("questions"), "brands": otc_cat.get("brands"), "rankings": otc_rankings},
            "symptoms": symptoms,
            "night_questions": night,
            "night_gap": night_gap,
            "convenience": {"key": conv_key, "name": conv_cat.get("name_ko"), "url": genrank_c_url(conv_key),
                            "questions_total": conv_cat.get("questions"), "brands": conv_cat.get("brands"), "rankings": conv_rankings, "questions": conv_qs},
            "gap": gap,
            "endpoints": [
                "GET https://www.genrank.com/api/v2/runs?language=ko&weeks=8",
                "GET https://www.genrank.com/api/v2/models?language=ko",
                "GET https://www.genrank.com/api/v2/methodology?language=ko",
                "GET https://www.genrank.com/api/v2/categories?language=ko",
                "GET https://www.genrank.com/api/v2/categories/{key}/questions?language=ko&limit=200",
                "GET https://www.genrank.com/api/v2/categories/{key}/rankings?language=ko&limit=30",
                "GET https://www.genrank.com/api/v2/categories/{key}/matrix?language=ko&limit=10",
                "GET https://www.genrank.com/api/v2/questions/results?slugs={slug,...}&language=ko",
            ],
        },
        "public": {"pharmacies": pharmacists, "sources": sources, "districts": districts, "stats": pub_stats},
    }
    out = os.path.join(ROOT, "data", "snapshot.json")
    json.dump(snapshot, open(out, "w", encoding="utf-8"), ensure_ascii=False)
    print("wrote", out, os.path.getsize(out), "bytes")
    print("week", week, "v", mver, "models", len(models))
    print("symptoms", len(symptoms), "n_answers", n_ans)
    print("gap counts", dict(gap_counts))
    print("night gap", night_gap)
    print("public", pub_stats)

if __name__ == "__main__":
    main()
