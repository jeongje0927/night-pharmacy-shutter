# 밤약국 셔터 — night-pharmacy-shutter

> **밤 10시 이후, 문을 연 약국만 불이 켜집니다.**
> 밤 11시에 갑자기 열이 나거나 약이 떨어진 밤 — 이 동네에서 지금 문을 연 **공공심야약국**과 **AI 6곳이 꼽은 상비약**을, 철제 셔터가 올라가는 가운데 나란히 봅니다.

GenRank.com 개발 트랙(0158 교체) 신작 **「밤약국 셔터」** 1단계: 실측 검증 + MVP 프로토타입.
GenRank.com API v2의 실제 응답 원문(측정 주 **2026-12-27**, 방법론 **v7.3**, AI 6곳)과 공공심야약국 공개 데이터(**259곳 · 143개 시군구 · 12개 출처**)를 정적으로 렌더(SSG)한 사이트입니다.

**라이브**: https://night-pharmacy-shutter.vercel.app (Vercel · 정적 `dist/` 167페이지, [GitHub](https://github.com/jeongje0927/night-pharmacy-shutter))

> **v1.1 보완 (2027-01-01)** — GenRank 0158 1차 심사(68.1/80) 지적을 반영:
> ① **화면 근거를 코드·자료로 제시** — `assets/style.css` 전체(팔레트·글꼴·여백·반응형·셔터 모션)를 모든 페이지 첫 HTML의 `<style>` 블록에 인라인(외부 스타일시트 0), `/design/`에 실제 빌드를 Playwright Chromium으로 캡처한 **스크린샷 8장**(`/screens/…`, `docs/screens/` 원본)과 **390×844 실측 배치표**(`docs/design_measure.json`), 디자인 토큰·흔한 AI 디자인 점검표.
> ② **데이터 옆 GenRank.com 원문 링크** — AI 1순위 제품 이름마다 그 제품의 GenRank.com 브랜드 페이지(`/ko-kr/e/…`), 답변 집계 옆 질문 원문(`/ko-kr/q/…`), 상비약 통계 옆 카테고리(`/ko-kr/c/products-health-otc`).
> ③ **시각 아이덴티티 정교화** — 셔터 슬랫(`repeating-linear-gradient`)·초록 십자가(`.xcross`)·형광등 안쪽을 CSS로 그리고, 흔한 장식(보라/파랑 그라데이션·이모지·색 띠 카드·유리 상자·둥근 큰 카드)을 쓰지 않음을 `/design/` 표와 CSS 원문으로 확인 가능.

---

## 이 서비스 아니면 모를 사실 (실측)

**AI는 '약국'이라고 말한다. 그런데 밤 11시에 열었는지는 말하지 않는다.**

- GenRank.com `일반의약품 및 상비약` 카테고리의 **활성 질문 8개**(두통 진통제·종합감기약·소화제·파스·가정 상비약·상처 연고·비염약·잇몸약) × **AI 6곳** = 응답 원문 **48건**을 전수로 셌습니다.
  - 답변에서 **"약국" 34/48(70.8%)**, "약사" 29/48(60.4%).
  - **"24시간·24시" 언급 0/48(0.0%)**, **"공공심야약국·휴일지킴이·e-gen·129" 안내 0/48**.
  - **약국이 닫혔을 때의 대안을 알려 준 답 2/48(4.2%)** — 둘 다 Gemini 3.5 Flash-Lite가 감기약·소화제 문항에서 "야간이나 휴일이라 약국이 문을 닫았을 때 편의점 안전상비의약품"을 언급한 경우.
  - "편의점" 언급 8/48(16.7%).
- 같은 시각 공공심야약국 공개 데이터(259곳) 기준:
  - **목요일 23:00 문 연 곳 202곳 / 143개 시군구 중 14곳은 0곳** (00:00 157곳, 01:00 2곳).
  - 일요일 23:00 231곳, 토요일 23:00 198곳(가장 적음).
  - 기준일이 가장 최신인 지자체본(2025~2026)은 **94곳(45개 시군구)**, 나머지 165곳은 대한약사회 전국 목록(**2024-01-04**) 기준임을 화면에 그대로 표기.
  - **시작 시각이 공개되지 않은 7곳은 불을 켜지 않고 '확인 필요'**로 둡니다.
- 밤·휴일 질문 4개(밤·휴일 문 여는 의원 / 야간 소아과 / 소아 응급실 / 밤·주말 비대면 진료) × 6곳 = 24답변: '약국' 언급 13건, 응급실·119 17건, **'문을 연 약국·약국 영업 여부' 확인 안내 10건**(비대면 진료 5/6, 밤·휴일 의원 4/6, 야간 소아과 1/6, 소아 응급실 0/6). 다만 **약국 이름·주소를 들어 지금 열었는지** 알려 준 답은 없었습니다.
- GenRank.com에 **'약국' 단독 카테고리는 없습니다**(657개 카테고리 실측). 그래서 상비약 카테고리·야간 질문·편의점 카테고리를 씁니다 — 이 사실을 `/how/`에 숨기지 않고 적었습니다.

발견 전체: `/found/` · 방법·한계: `/how/`

---

## 첫 화면 — 셔터를 밀면 결과가 바뀐다 (390×844 실측)

| 첫 화면 (제로 입력) | 23:00 — 문 연 곳만 불이 켜짐 | 21:00 — 셔터 내려감 | 1440 데스크톱 |
|---|---|---|---|
| ![홈 390](docs/images/home-390.png) | ![열림](docs/images/street-390-open.png) | ![닫힘](docs/images/street-390-closed.png) | ![홈 1440](docs/images/home-1440.png) |

- **입력 0개**: 열자마자 서버 렌더 기본 시나리오 **서울 강남구 · 목요일 · 23:00 · 두통**이 열려 있습니다(자바스크립트 없이도 셔터 상태·문 연 곳·AI 추천·수치가 문서에 있음).
- **시간 슬라이더 21:00 → 01:00 (30분 간격 9칸)**: 밀면 문 연 약국의 철제 셔터가 0.62초에 걸쳐 말려 올라가고, 초록 십자가 켜지고, 안쪽에 따뜻한 형광등색 불이 들어옵니다. 닫힌 약국은 회색 슬랫이 내려오고 십자가 꺼집니다.
- **요일(월~일) · 동네(17개 시도 → 143개 시군구) · 증상(8개)** 을 바꾸면 셔터·개수·AI 추천·출처 링크가 즉시 바뀌고 주소창 쿼리(`?r=서울-강남구&d=4&t=23:00&s=headache`)에도 반영됩니다.
- **바로 할 일**: 카카오맵 길찾기 · 네이버지도 · 전화 · 주소 공유(Web Share/클립보드). 위급 시 119 · 1339 · 129(편의점 대체 섹션).
- **다시 찾아올 이유**: 내 동네 저장(localStorage) · 주간 측정 알림 `.ics`(매주 일요일 19:00, 다음 측정 주 2027-01-03 시작) · 체크리스트(전화 확인 · 주말 재확인 · 다음 주 재방문).
- **셔터 소리**(선택): WebAudio로 합성한 금속 '덜컥' — 버튼을 눌렀을 때만 켜집니다.
- **'24시간 운영' 표기 처리**: 원 자료에 `(24시간 운영)`이 붙은 약국(제일그랜드약국 1곳)은 공공심야 지정 시간(22:00~01:00) 밖에서는 셔터를 닫고 카드에 `공공심야 지정 시간 22:00~01:00 · 24시간 운영 표기(방문 전 확인)`라고 적습니다. 지정 시간 안에서는 `영업 중`과 함께 `24시간 운영 표기(방문 전 확인)`를 주석으로 답니다 — '닫힘'과 '24시간'이 나란히 보여 혼동을 주지 않도록 공공심야 지정 시간과 원 자료의 표기를 나눠 씁니다.

| 경기 김포시 · 감기 | 인천 서구(11곳) | 현실의 구멍 (/found) | 지역 페이지 (/r/…) |
|---|---|---|---|
| ![김포](docs/images/gimpo-390.png) | ![인천](docs/images/incheon-seo-390.png) | ![발견](docs/images/found-390.png) | ![지역](docs/images/region-390.png) |

| 증상 페이지 (/s/…) | 질문 페이지 (/q/…) | 방법 (/how) | 1440 셔터 거리 |
|---|---|---|---|
| ![증상](docs/images/symptom-390.png) | ![질문](docs/images/question-390.png) | ![방법](docs/images/how-390.png) | ![거리 1440](docs/images/street-1440.png) |

---

## 화면 자료 — 실측 스크린샷 8장 · 390×844 배치표

`tools/capture_screens.py` 가 실제 빌드를 Playwright Chromium(390×844 · 1440×900)으로 열어 캡처한 화면입니다(합성·보정 없음). 원본은 `docs/screens/`, 라이브에서는 `/screens/<이름>.png`, `/design/`의 "화면 자료" 절에서 캡션·치수와 함께 보입니다.

| 파일 | 화면 | 무엇이 보이는가 |
|---|---|---|
| `home-390.png` | 첫 화면 390×844 | 목적 한 줄 → H1 ‘밤약국 셔터’(46px) → 부제 → 동네/요일/증상 → 밤 시간 23:00(54px) → 슬라이더 → ‘서울 강남구’ |
| `street-open-390.png` | 셔터 거리 23:00 | 문 연 2곳(노바약국·제일그랜드약국) 셔터 열림·초록 십자가·형광등, 닫힌 곳은 회색 슬랫 |
| `street-closed-390.png` | 셔터 거리 21:00 | 공공심야 지정 시간 전: 두 곳 모두 셔터 내려감(‘24시간 운영’ 표기 약국도 닫힘 + 안내) |
| `gimpo-390.png` | 경기 김포시 · 감기 | 동네·증상을 바꾼 화면 |
| `found-390.png` | 현실의 구멍 `/found/` | AI 48답변 중 ‘24시간’ 0건, ‘약국’ 34건 |
| `design-390.png` | 디자인 노트 `/design/` | 이 페이지 자체(원칙·실측·화면 자료) |
| `home-1440.png` · `street-1440.png` | 1440×900 | H1 106px, 셔터 거리가 가로로 이어짐 |

390×844 실측 배치(같은 빌드의 DOM 사각형·계산 스타일, `docs/design_measure.json`): 문서 너비 390px(가로 넘침 0px) · 상단 바 57px · H1 y=114 46px/행간 45.08px/자간 -2.07px/500 · 부제 15px/24px · 제어판 y=285 358×484 · 요일 칩 40px · 밤 시간 54px · 슬라이더 358×44px · 셔터 거리 y=777 · 약국 카드 358×339(앞면 358×156) · 길찾기 버튼 40px · 셔터 전환 `0.62s cubic-bezier(0.22,0.72,0.2,1)` · 콘솔 오류 0.

---

## 실행

```bash
pip install -r requirements.txt

# 1) 정적으로 열기 (API 키 불필요) — dist/ 는 빌드 산출물
python3 app.py            # http://127.0.0.1:8000  (/api/refresh 포함)
# 또는 정적 파일만: python3 -m http.server -d dist 8000

# 2) 데이터부터 다시 만들기
python3 tools/build_snapshot.py   # data/raw/2026-12-27/ → data/snapshot.json   (API 0회)
python3 site_build.py             # data/snapshot.json → dist/ (167 페이지)
python3 tools/make_og.py          # 페이지별 OG 이미지 167장 → dist/og/
```

```bash
# 3) 주간 갱신 (새 측정 주가 왔을 때) — 키는 환경변수로만
GENRANK_API_KEY="$GENRANK_API_KEY" python3 tools/weekly_refresh.py --check-only   # 확인만 (1 호출)
GENRANK_API_KEY="$GENRANK_API_KEY" python3 tools/weekly_refresh.py                # 새 주면 수집→스냅샷→정적→OG
GENRANK_API_KEY="$GENRANK_API_KEY" python3 tools/fetch_snapshot.py [--force]      # 원자료만 수집
python3 tools/fetch_public_pharmacies.py                                          # 공공데이터포털 파일데이터 재다운로드
```

```bash
# 4) 검증 (Playwright Chromium 필요 — 먼저 python3 -m playwright install chromium)
python3 tools/source_check.py        # SSG 본문·출처·SEO·링크·키 노출 1,864 케이스 (API 0회)
python3 tools/phone_audit.py          # 320~1440 × 10페이지 70회 (Chromium 필요: python3 -m playwright install chromium)
python3 tools/capture_images.py       # docs/images/ 스크린샷 17장
python3 tools/capture_screens.py      # docs/screens/ 실측 스크린샷 8장 + docs/design_measure.json (Chromium 필요)
python3 tools/test_stability.py --ui  # 27 케이스
```

- `GENRANK_API_KEY`: 서버 환경변수로만 읽습니다(코드·정적 산출물에 값이 들어가지 않음). `.env.example`은 빈 placeholder뿐, `.env`는 `.gitignore` 제외. `dist/`(HTML·JS·CSS)와 스냅샷·로그에 키 값 패턴(`grk_`, `Bearer `) 0건을 `source_check`가 확인합니다.
- `PUBLIC_BASE_URL`(선택): canonical·OG 절대 주소. 기본 `https://night-pharmacy-shutter.vercel.app`.

---

## GenRank.com API v2 사용 경로

| 용도 | 경로 |
|---|---|
| 측정 주·방법론 | `GET /api/v2/runs?language=ko&weeks=8` → 최신 완료 national 주 **2026-12-27**, 방법론 **7.3** |
| AI 6곳 | `GET /api/v2/models?language=ko` → Claude Haiku 5.5 · Gemini 3.5 Flash-Lite · GPT-6 Luna · Google AI Overviews · Naver AI Tab · Naver AI Briefing |
| 방법론 문서 | `GET /api/v2/methodology?language=ko` |
| 카테고리 카탈로그 | `GET /api/v2/categories?language=ko` → 657개(‘약국’ 단독 카테고리 없음 확인) |
| 질문 목록 | `GET /api/v2/categories/{key}/questions?language=ko&limit=200` ×14 (products-health-otc, products-health-vitamins, products-health-hangover, products-health, services-retail-convenience, services-retail-drugstores, services-retail, services-health-primary-care, services-health-ent, services-health-pediatrics, software-health-telemedicine, places-healthcare, services-health, products-health-monitors) |
| 카테고리 순위 | `GET /api/v2/categories/{key}/rankings?language=ko&limit=30` ×9 |
| 질문별 응답 원문 | `GET /api/v2/questions/results?slugs=…&language=ko` (활성 질문 40개씩 bulk; 2026-12-31 재수집 251건 — 스냅샷은 그중 상비약 8 + 야간 4 질문 사용) |

- 원문 링크: 화면의 모든 질문·엔티티·카테고리 옆에 `https://www.genrank.com/ko-kr/q/{slug}` · `/e/{slug}` · `/c/{key}` 링크와 **측정 주(2026-12-27 주 측정)** 를 표시합니다.
- `data/raw/<측정 주>/` 에 API 응답을 주별로 캐시, `data/snapshot.json` 이 유일한 화면 데이터 입구입니다(런타임 API 호출 없음 → 지연·키 노출 위험 없음).
- **데이터 옆 링크**: AI 1순위 제품 이름마다 `/ko-kr/e/{브랜드}` (스냅샷 `entities` 의 slug), 답변 집계 옆 `/ko-kr/q/{질문}`, 상비약 통계 옆 `/ko-kr/c/products-health-otc`, 편의점 표의 브랜드마다 `/ko-kr/e/{브랜드}`.

---

## 공공심야약국 공개 데이터 (12개 출처)

| 출처 | 약국 수 | 기준일 |
|---|---:|---|
| 부산광역시_공공심야약국 (data.go.kr 15127987) | 19 | 2026-08-10 |
| 인천광역시_공공 심야 약국 현황 (15085049) | 35 | 2026-02-28 |
| 대구광역시_공공심야약국 운영현황 (15054009) | 12 | 2026-09-21 |
| 제주특별자치도_공공심야약국현황 (15043697) | 6 | 2026-09-05 |
| 서울특별시 중구_공공심야약국 (15155784) | 2 | 2026-12-08 |
| 서울특별시 서초구_공공심야약국 (15162172) | 2 | 2026-08-27 |
| 경기도 파주시_공공심야약국 (15102457) | 5 | 2026-09-07 |
| 전북특별자치도 전주시_공공심야약국 (15143815) | 7 | 2025-06-09 |
| 전남광주통합특별시 남구_공공심야약국 (15143001) | 2 | 2026-05-12 |
| 경상남도 김해시_공공심야약국 현황 (15144354) | 2 | 2026-09-04 |
| 울산광역시 남구_달빛어린이병원 및 공공심야약국 현황 (15166846) | 2 | 2026-09-21 |
| 국립중앙의료원·대한약사회 공공심야약국 운영 정보 (전국 PDF) | 165 (중복 제거 후) | 2024-01-04 |
| (참고) 전남광주통합특별시 남구_안전상비의약품 판매업소 (15142994) | 145 | 2026-02-06 |

합계 **259곳 · 143개 시군구**(중복 약국은 2026 최신본만 유지). 부산·인천은 CSV에 운영시간 컬럼이 없어 데이터 설명(22:00~익일 01:00)으로 계산했고, 제주·전주는 종료 시각만 있어 같은 이름 약국이 전국 목록에 있으면 시작 시각을 보완(화면에 표기)합니다. 공휴일 운영은 다루지 않으며 **방문 전 전화 확인**을 안내합니다.

---

## 파일 구조

```
work_night_pharmacy/
├── app.py                      # 로컬 서버: dist/ 정적 + POST /api/refresh (상태별 안내) + /api/status
├── site_build.py               # SSG: 스냅샷 → dist/ (홈·증상8·질문12·지역143·문서3·404·sitemap·robots·ics)
├── assets/
│   ├── style.css               # 밤 아스팔트 + 철제 셔터 + 약국 초록/형광등 팔레트, 320~1440 반응형
│   ├── app.js                  # 슬라이더·요일·동네·증상 → 셔터·AI 추천 즉시 갱신, 사운드, 저장, 공유, 갱신 막대
│   └── fonts/Pretendard-{Regular,Medium}.otf
├── data/
│   ├── snapshot.json           # 화면의 모든 숫자 (GenRank + 공공심야약국, 출처·기준일 포함)
│   ├── raw/2026-12-27/         # GenRank API v2 원자료 (runs·models·methodology·categories·questions·rankings·results)
│   ├── public/                 # 공공심야약국 원자료 (NEMC PDF 텍스트 + data.go.kr CSV 12개 + _meta.json)
│   ├── pharmacies_raw_normalized.json
│   └── refresh_status.json     # 마지막 갱신 확인 결과
├── tools/
│   ├── fetch_snapshot.py       # GenRank API 수집 (키 env 전용, 2.2초 페이스, 429 재시도)
│   ├── fetch_public_pharmacies.py  # data.go.kr 파일데이터 다운로드 (로그인 불필요)
│   ├── public_parse.py         # 공공심야약국 정규화 (시간·요일 파싱, 중복 제거, 시작 시각 보완)
│   ├── build_snapshot.py       # 원자료 → data/snapshot.json (gap 집계 정규식은 여기 한 곳)
│   ├── weekly_refresh.py       # 주간 자동 갱신 + 상태 기록
│   ├── make_og.py              # 페이지별 OG 1200×630 167장
│   ├── capture_images.py       # 390×844 / 1440×900 실측 스크린샷
│   ├── capture_screens.py      # docs/screens/ 실측 스크린샷 8장 + docs/design_measure.json (390×844 배치 실측)
│   ├── phone_audit.py          # 폭 7종 × 10페이지 감사 → docs/phone-check.md
│   ├── source_check.py         # 정적 HTML 검증 1,864 케이스
│   ├── test_stability.py       # 상태별 안내·폴백·키 없음 27 케이스
│   └── probe_catalog.py / probe_questions.py  # 1단계 실측 기록 (카탈로그·질문 스캔)
├── docs/
│   ├── images/                 # 스크린샷 17장 (README 삽입용, 2x)
│   ├── screens/                # 실측 스크린샷 8장 (390×844·1440×900 1x, dist/screens/ 로 복사 · /design/ 갤러리)
│   ├── design_measure.json     # 390×844 실측 배치·계산 스타일·콘솔 오류 (Playwright)
│   ├── phone-check.md          # 폭별 감사 결과
│   └── stability-check.md      # 안정성 점검 기록
├── dist/                       # 빌드 산출물 (167 HTML + og 167 + assets + sitemap/robots/ics)
├── .env.example / requirements.txt / .gitignore
└── README.md
```

---

## 화면·페이지

- `/` — 셔터 첫 화면(기본: 서울 강남구·목요일·23:00·두통) + AI 추천 + 현실의 구멍 + 편의점 대체 + 밤·휴일 질문 + 재방문.
- `/s/{symptom}/` ×8 — 증상별: AI 6곳 1순위, 답변 6건 원문(아코디언), 멘션 표, GenRank 원문 링크.
- `/q/{slug}/` ×12 — 상비약 8 + 야간 질문 4: AI 6곳 답변 원문 그대로, 꼽은 제품·인용 링크, 플래그.
- `/r/{시도}-{시군구}/` ×143 — 요일×시각 문 연 약국 수 행렬, 요일별 23:00 문 연 약국, 전체 목록(운영시간·전화·출처·기준일).
- `/found/` — 실측 발견(규칙·질문별 내역·공공 통계·야간 질문).
- `/how/` — API 경로, 모델 가중치, 공공 출처표, 정규화 규칙·한계, 갱신 상태 확인(재시도 버튼).
- `/design/` — 디자인 노트. `/ics/measure.ics` — 주간 측정 알림. `/sitemap.xml`, `/robots.txt`, `/404.html`.

---

## 검증 결과 요약 (2027-01-01 v1.1 빌드 재검증)

| 검사 | 결과 |
|---|---|
| `tools/source_check.py` | **1,864 PASS · 0 FAIL** — 페이지 168, 고유 title 167, 모든 페이지 meta/canonical/og, SSR 수치 포함, 내부 링크 전수, GenRank 링크 100+, sitemap 167, 키 노출 0 |
| `tools/phone_audit.py` | **70회 로드 FAIL 0** — 가로 넘침 0(320~1440), 콘솔 오류 0, 40px 미만 버튼 0, 인터랙션 정상 |
| `tools/test_stability.py --ui` | **27 케이스 FAIL 0** — ok/new_week/slow/empty/denied/error + 정적 폴백 + 키 없음 종료 코드 |
| `tools/capture_images.py` | 390×844 / 1440×900 스크린샷 17장, 콘솔 오류 0 |
| `tools/capture_screens.py` | 실측 스크린샷 8장(`docs/screens/`) + `docs/design_measure.json` — 가로 넘침 0, 콘솔 오류 0, 인라인 `<style>` 1개·외부 스타일시트 0 |
| 실제 API | `weekly_refresh.py --check-only` 최신 주 2026-12-27 확인 · `fetch_snapshot.py --force` 재수집 후 수치 동일 |

---

## 디자인 노트 (요약)

- **메타포**: 표·순위표·대시보드·챗봇 대신 **밤 거리의 약국 앞면과 철제 셔터**. 셔터가 올라간 곳만 약국 초록(`#0f8a5f`/`#3fd49a`) 십자가 빛나고 형광등색(`#ffd28a`) 안이 보입니다. 닫힌 곳은 셔터 회색(`#333d41`·`#1d2426`)뿐입니다.
- **팔레트**: 밤 아스팔트 `#090c0d`·`#111718`, 밤 종이 `#efe9da`, 약국 초록, 형광등, 셔터 회색, 경고 호박색. 보라·파랑 그라데이션·유리 상자·색 띠 카드·이모지 남발 없음.
- **타이포**: Pretendard(자체 호스팅) + 고정폭 숫자. 첫 화면 `clamp(46px, 9.6vw, 106px)`.
- **인라인 CSS**: `assets/style.css` 전체가 모든 페이지 `<style>` 블록에 들어갑니다(외부 스타일시트 0). 첫 HTML만 읽어도 실제 배색·글꼴·여백·반응형 규칙이 그대로 보입니다.
- **실측 근거**: `/design/`에 스크린샷 8장·390×844 배치표·디자인 토큰·흔한 AI 디자인 점검표. `backdrop-filter` 사용 요소 0개, `border-radius` 1~2px.
- **반응형**: 320px~1440px, 가로 넘침 0. 버튼·칩·셀렉트 40px+, 슬라이더 손잡이 26px.
- **접근성**: 건너뛰기 링크, `aria-pressed`/`aria-live`, `prefers-reduced-motion`에서 셔터 애니메이션 끔, 키보드 좌우로 슬라이더 동작.

---

## 한계와 다음 단계

- **GenRank에 '약국' 카테고리 없음** → 상비약 카테고리·야간 질문·편의점으로 대체했음을 화면에 명시.
- **공공심야약국 전국 최신 통합 목록은 없음**: 2026 지자체 최신본 45개 시군구 + 2024-01 대한약사회 전국 목록 165곳. 2024년 정보는 바뀌었을 수 있어 기준일을 노출하고 전화 확인을 안내.
- **E-Gen 심야운영약국 전국 CSV**는 이 환경에서 연결 불가(timeout)로 쓰지 않았고, data.go.kr 전국 약국 OpenAPI는 인증키가 필요해 미사용.
- 공휴일 운영·실시간 영업 여부는 데이터에 없어 요일·시각 계산만 합니다.
- **아직 하지 않은 것**: genrank.com 제출, 시연 영상의 외부(YouTube) 업로드.
- **배포**: GitHub `jeongje0927/night-pharmacy-shutter`(public) → Vercel 프로젝트 `night-pharmacy-shutter`(Preset Other · `vercel.json`의 `outputDirectory: dist` · `trailingSlash: true`). GitHub main에 푸시하면 Vercel이 `dist/`를 그대로 프로덕션으로 재배포합니다. `data/refresh_status.json`은 빌드 시각 스냅샷일 뿐이며, 주간 갱신은 로컬에서 `tools/weekly_refresh.py` 실행 후 `dist/`를 커밋하는 방식입니다(`/api/refresh`는 로컬 `app.py` 전용).
