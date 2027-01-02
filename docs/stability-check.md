# 밤약국 셔터 — 안정성 점검 기록

실행: `LD_LIBRARY_PATH=/workspace/.local/chrome-libs/usr/lib/x86_64-linux-gnu python3 tools/test_stability.py --ui`
결과: **33개 케이스 · FAIL 0** (2027-01-02 v1.2)

## 상태별 안내 (화면은 저장 스냅샷으로 그대로 열림)

| 상태 | 언제 | 화면 문구(요지) | 재시도 |
|---|---|---|---|
| `ok` | `/runs` 최신 완료 주 == 스냅샷 주(2026-12-27) | "최신 측정 — 최신 완료 주 2026-12-27, 화면 스냅샷과 같습니다. 마지막 확인 …" | 버튼 다시 활성 |
| `new_week` | `/runs` 최신 완료 주 > 스냅샷 주 | "새 측정 주 — 새 주가 완료되었습니다. 주간 갱신(tools/weekly_refresh.py)을 돌리세요." | 버튼 다시 활성 |
| `slow` | GenRank 응답 3초 초과 (fetch 타임아웃 3.0s, AbortController) | "응답 지연 (3초 이상) — 화면은 저장된 스냅샷(2026-12-27 주 측정)을 그대로 보여 줍니다. 잠시 뒤 재시도해 주세요." | 버튼 다시 활성 |
| `empty` | `/runs` 200이지만 완료된 한국 측정 주가 없음 / 질문 결과 0 | "빈 결과 — 최신 주에 완료된 질문 결과가 없습니다. 저장된 스냅샷을 보여 줍니다." | 버튼 다시 활성 |
| `denied` | 환경변수 키 없음 또는 HTTP 401/403 | "권한 거부 (API 키) — GenRank.com이 API 키를 거부했습니다. 서버 환경변수 GENRANK_API_KEY를 확인하세요." | 버튼 다시 활성 |
| `error` | 연결 실패·429·5xx·JSON 해석 실패 | "API 오류 — GenRank.com 오류/연결하지 못했습니다. 화면은 저장된 스냅샷으로 열립니다." | 버튼 다시 활성 |
| 정적 호스팅 | `/api/refresh` 없음 (Vercel 정적 등) | `GET /refresh_status.json` 을 읽어 "정적 스냅샷 확인 · 최신 측정 …" (마지막 확인 시각 표시). 상태 파일도 없으면 "API 오류 — 상태 파일을 읽지 못했습니다" | 버튼 다시 활성 |

- **빈 결과(0곳) 화면**: 문 연 약국이 0곳인 동네·시간(예: 경남 진주시 목요일 23:00)에 "지금 문을 연 공공심야약국이 0곳입니다" + 오늘 문 여는 시간(21:00–22:30, 링크) + 119·129 안내 표시(UI 테스트 확인).
- **상태 화면 데모**: `/how/?demo=empty|slow|error|denied` — 같은 안내 컴포넌트를 링크로 열어 확인 (`docs/screens/state-*-390.png`).
- 상태 강제(테스트): `NP_FORCE_STATE=ok|new_week|slow|empty|denied|error` 가 `/api/refresh` 응답을 그대로 돌려줍니다.
- 키 없음: `/api/refresh` → `denied`, `tools/weekly_refresh.py` → exit 2, `tools/fetch_snapshot.py` → 안내 후 종료. 테스트는 `NP_STATUS_PATH` 임시 파일에 기록해 저장소의 `data/refresh_status.json` 을 덮어쓰지 않습니다.
- 연결 불가(`GENRANK_API_BASE=http://127.0.0.1:9/api/v2`): `/api/refresh` → `error`, `snapshot_week` 유지.
- 없는 페이지 → 404 + 안내 HTML(`/404.html`, noindex).
- `/api/status` · `/ics/measure.ics` · `/og/home.png` 모두 200.

## 실제 API로 확인한 것 (2027-01-02 · 2026-12-31)

- 2027-01-02: `GENRANK_API_KEY` 환경변수 → `tools/weekly_refresh.py --check-only` : "최신 완료 주 2026-12-27 · 스냅샷 주 2026-12-27 · 0.38s → 최신 완료 주 2026-12-27 — 스냅샷과 같아 변경 없음" (exit 0). `data/refresh_status.json` checked_at `2027-01-02T12:53:14+09:00`.
- 2026-12-31: `tools/weekly_refresh.py --check-only` : 최신 완료 주 2026-12-27 · 0.31s → 변경 없음 (exit 0).
- `tools/fetch_snapshot.py --force` : 호출 34회 + 질문 결과 251건, `data/raw/2026-12-27/` 재수집 성공 → `build_snapshot.py` 재실행 후 수치 동일(48답변·약국 34·24시간 0).
- API 키 값은 어떤 출력·파일·HTML에도 기록하지 않음(`source_check`에서 `grk_`·`Bearer ` 패턴 0건).
- 주간 자동 갱신: `.github/workflows/weekly.yml` — cron `0 23 * * 0`(월 08:00 KST) + `workflow_dispatch`, `GENRANK_API_KEY`는 저장소 시크릿.

## 그 밖의 정적 검증 (`tools/source_check.py` — 2,237 PASS · 0 FAIL, 2027-01-02)

- 페이지 201개(홈 1 + 문서 4(found·how·design·night) + 증상 8 + 질문 12 + 지역 143 + 브랜드 30 + 카테고리 2 + 404 1), 고유 `<title>` 200개, 모든 페이지 `meta description`·`canonical`·`og:image`·`index,follow`(404 제외).
- 홈 첫 HTML(서버 렌더)에 목적 문장·기본 시나리오(서울 강남구·목요일 23:00)·열린 약국 2곳·타이레놀 6/6 1순위·`AI 48답변`·`34`/`48`·`0` 수치 포함.
- `/night/` 셔터 칸 259개 == 약국 수, `/how/` 상태 안내·데모 링크, `dist/refresh_status.json` 존재, 브랜드·카테고리 페이지 본문, `.github/workflows/weekly.yml`, README 상단 API 경로·`/design/`·검증 스크립트 확인.
- 내부 링크 전수 존재, GenRank.com 원문 링크 100+개, sitemap 200 URL = 페이지 수, robots 허용, og 이미지 200장.

## 폭별 감사 (`tools/phone_audit.py` → `docs/phone-check.md`)

- 폭 7종(320·360·390·414·768·1280·1440) × 페이지 13종(홈·홈 변형 2·발견·방법·디자인·밤의 셔터·브랜드·카테고리·증상·질문·지역 2) = 91회 로드: 가로 넘침 0, 문서 밖 요소 0, 콘솔 오류 0, 40px 미만 버튼 0.
- 인터랙션(모든 폭): 23:00 2곳 → 21:00 0곳 → 22:00 2곳, 증상 '감기' 전환 시 질문 문구 변경, 일요일 전환 시 라벨 갱신.
- 화면 자료(`tools/capture_screens.py`): 390×844·1440×900 실측 스크린샷 16장, 콘솔 오류 0, `/night/` 셔터 칸 259(열림 202) · 가로 넘침 0.
