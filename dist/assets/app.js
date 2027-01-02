/* 밤약국 셔터 — 화면 조작: 시간 슬라이더 × 요일 × 동네 × 증상 → 셔터·AI 추천·출처 즉시 갱신 */
(function () {
  "use strict";
  var D = window.NP_DATA;
  if (!D) return;

  var SLOT_MIN = D.slotMinutes, SLOT_LABELS = D.slots;
  var DAYS = D.days, DAY_ORDER = D.dayOrder;

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function enc(s) { return encodeURIComponent(s); }

  /* ---------- 시간 계산 (site_build.py 와 동일 규칙) ---------- */
  function inSpan(st, en, m) {
    if (st == null || en == null) return false;
    if (en > 1440) return m >= st || (m + 1440) < en;
    if (en <= st) return m >= st || m < en;
    return st <= m && m < en;
  }
  function perDayKey(dow) { return dow === 0 ? "sun" : (dow === 6 ? "sat" : "weekday"); }
  function isOpen(rec, dow, minute) {
    if (rec.pd) {
      var h = rec.pd[perDayKey(dow)] || {};
      var st = h.start, en = h.end;
      if (st == null || en == null) return false;
      if (en === 0) en = 1440;
      if (!inSpan(st, en, minute)) return false;
      var br = h.break;
      if (br && br[0] != null && br[1] != null && br[0] <= minute && minute < br[1]) return false;
      return true;
    }
    if ((rec.days || []).indexOf(dow) < 0) return false;
    if (!rec.sk) return false;
    return inSpan(rec.st, rec.en, minute);
  }
  function isUnknownOpen(rec, dow, minute) {
    if (rec.sk || rec.pd) return false;
    if ((rec.days || []).indexOf(dow) < 0) return false;
    var en = rec.en;
    if (en == null) return true;
    if (en > 1440) return minute >= (en - 1440) && minute < 120;
    if (en <= 1440 && en >= 22 * 60) return minute >= 19 * 60 && minute < en;
    return true;
  }
  function hhmm(v) {
    v = (v === 1440) ? 1440 : ((v % 1440) + 1440) % 1440;
    var h = Math.floor(v / 60), m = v % 60;
    return (h < 10 ? "0" : "") + h + ":" + (m < 10 ? "0" : "") + m;
  }
  function endLabel(rec, dow) {
    var en = rec.pd ? ((rec.pd[perDayKey(dow)] || {}).end) : rec.en;
    if (en == null) return "";
    return hhmm(en);
  }
  var H24_NOTE = "24시간 운영 표기(방문 전 확인)";
  function is24h(rec) { return /24시간/.test((rec.h || "") + " " + (rec.nt || []).join(" ")); }
  function strip24h(t) { return String(t || "").replace(/\s*\(?\s*24시간[^)·]*\)?\s*/g, " ").replace(/^[\s·]+|[\s·]+$/g, ""); }
  function hoursLabel(rec, dow) {
    if (rec.pd) {
      var h = rec.pd[perDayKey(dow)] || {};
      if (h.start == null || h.end == null) return (is24h(rec) ? strip24h(rec.h) : rec.h) || "요일별 운영";
      return hhmm(h.start) + "~" + hhmm(h.end);
    }
    return (is24h(rec) ? strip24h(rec.h) : rec.h) || "";
  }
  function telHref(t) { return "tel:" + String(t || "").replace(/\s+/g, ""); }

  /* ---------- 상태 ---------- */
  var districtsByProv = {};
  D.districts.forEach(function (d) {
    (districtsByProv[d.province] = districtsByProv[d.province] || []).push(d);
  });
  var STATE = {
    region: D.default.region, dow: D.todayDow, slot: D.default.slot, symptom: D.default.symptom,
    sound: false
  };

  function findDistrict(name) {
    for (var i = 0; i < D.districts.length; i++) if (D.districts[i].name === name) return D.districts[i];
    return null;
  }
  function districtPharmacies(name) {
    return D.pharmacies.filter(function (p) { return (p.pv + " " + p.ds) === name; });
  }
  function symptomBySlug(slug) {
    for (var i = 0; i < D.symptoms.length; i++) if (D.symptoms[i].slug === slug) return D.symptoms[i];
    return D.symptoms[0];
  }

  /* ---------- URL / 저장값 ---------- */
  function parseInit() {
    var q = new URLSearchParams(location.search);
    var r = q.get("r"); if (r) { r = r.replace(/-/g, " "); if (findDistrict(r)) STATE.region = r; }
    var d = q.get("d"); if (d != null && d !== "" && !isNaN(+d) && +d >= 0 && +d <= 6) STATE.dow = +d;
    var t = q.get("t"); if (t) { var idx = SLOT_LABELS.indexOf(t); if (idx >= 0) STATE.slot = idx; }
    var s = q.get("s"); if (s && symptomBySlug(s) && symptomBySlug(s).slug === s) STATE.symptom = s;

    var hasAny = q.toString().length > 0;
    if (!q.get("r")) {
      try { var saved = localStorage.getItem("np_region"); if (saved && findDistrict(saved)) STATE.region = saved; } catch (e) {}
    }
    if (!q.get("d")) {
      var now = new Date();
      STATE.dow = now.getDay();
    }
    if (!q.get("t")) {
      var h = new Date().getHours();
      var m = new Date().getMinutes();
      // 밤 시간(21:00~01:59)이면 지금 시각에 가장 가까운 슬롯, 아니면 23:00(기본 시나리오)
      var mins = h * 60 + m;
      var idx = 4;
      if (mins >= 21 * 60 || mins < 2 * 60) {
        var norm = mins < 2 * 60 ? mins + 1440 : mins;
        idx = Math.max(0, Math.min(8, Math.round((norm - 21 * 60) / 30)));
      }
      STATE.slot = idx;
    }
    if (!q.get("s")) {
      try { var ss = localStorage.getItem("np_symptom"); if (ss && symptomBySlug(ss).slug === ss) STATE.symptom = ss; } catch (e) {}
    }
  }

  function syncUrl() {
    var q = new URLSearchParams();
    q.set("r", STATE.region.replace(/ /g, "-"));
    q.set("d", String(STATE.dow));
    q.set("t", SLOT_LABELS[STATE.slot]);
    q.set("s", STATE.symptom);
    try { history.replaceState(null, "", location.pathname + "?" + q.toString()); } catch (e) {}
  }

  /* ---------- 렌더 ---------- */
  var provSel = document.getElementById("provSel");
  var distSel = document.getElementById("distSel");
  var streetEl = document.getElementById("street");
  var unknownBox = document.getElementById("unknownBox");
  var emptyEl = document.getElementById("streetEmpty");

  function fillDistricts(prov, selected) {
    var arr = districtsByProv[prov] || [];
    distSel.innerHTML = arr.map(function (d) {
      return '<option value="' + esc(d.district) + '"' + (d.district === selected ? " selected" : "") + '>' + esc(d.district) + " (" + d.total + ")</option>";
    }).join("");
  }

  function shopHTML(rec, dow, minute) {
    var open = isOpen(rec, dow, minute);
    var unknown = !open && isUnknownOpen(rec, dow, minute);
    var dayOk = rec.pd ? true : (rec.days || []).indexOf(dow) >= 0;
    var cls = open ? "open" : (unknown ? "closed unknown" : "closed");
    var stateTxt = open ? "영업 중" : (unknown ? "확인 필요" : "닫힘");
    var hrs = hoursLabel(rec, dow);
    var dayTxt = DAYS[dow] + "요일";
    var h24 = is24h(rec);
    var qLine;
    if (open) qLine = '<p class="q"><span>' + dayTxt + ' 영업 중</span><span class="hrs">' + esc(hrs) + '</span></p>';
    else if (unknown) qLine = '<p class="q"><span>확인 필요 · 시작 시각 미공개</span><span class="hrs">' + esc(hrs) + '</span></p>';
    else if (h24) qLine = '<p class="q"><span>' + (dayOk ? "" : "오늘 휴무 · ") + '공공심야 지정 시간 ' + esc(hrs) + ' · ' + esc(H24_NOTE) + '</span></p>';
    else qLine = '<p class="q"><span>' + (dayOk ? "지금은 닫힘" : "오늘 휴무") + '</span><span class="hrs">' + esc(hrs) + '</span></p>';
    var notes = (rec.nt || []).slice(0, 2);
    if (h24 && open) notes = [H24_NOTE].concat(notes);
    var note = notes.length ? '<p class="note">' + esc(notes.join(" · ")) + '</p>' : "";
    var acts = "";
    if (open) {
      var shareTxt = rec.n + " · " + rec.a + " · " + rec.t + " · " + hrs;
      acts = '<div class="acts">' +
        '<a href="https://map.kakao.com/link/search/' + enc(rec.a) + '" target="_blank" rel="noopener">카카오맵</a>' +
        '<a href="https://map.naver.com/p/search/' + enc(rec.a) + '" target="_blank" rel="noopener">네이버지도</a>' +
        (rec.t ? '<a href="' + esc(telHref(rec.t)) + '">전화 ' + esc(rec.t) + '</a>' : "") +
        '<button type="button" data-share="' + esc(shareTxt) + '">주소 공유</button></div>';
    }
    var inside = '<div class="inside"><span class="xcross lit-cross" aria-hidden="true"></span><span class="in-state">OPEN</span>' +
      '<span class="in-until">' + esc(endLabel(rec, dow) || "영업") + '까지</span><span class="shelves" aria-hidden="true"></span></div>';
    return '<article class="shop ' + cls + '" data-id="' + esc(rec.id) + '" data-state="' + stateTxt + '">' +
      '<div class="shop-sign"><span class="xcross" aria-hidden="true"></span><h3 class="shop-name">' + esc(rec.n) + '</h3><span class="state">' + stateTxt + '</span></div>' +
      '<div class="shop-front"><span class="cassette" aria-hidden="true"></span>' + inside + '<div class="shutter" aria-hidden="true"></div></div>' +
      '<div class="shop-meta">' + qLine + '<p class="addr">' + esc(rec.a) + '</p>' +
      '<p class="closed-line">기준일 ' + esc(rec.bd) + ' · ' + esc(rec.sn) + '</p>' + note + acts + '</div></article>';
  }

  function emptyZeroHTML(recs) {
    var day = DAYS[STATE.dow];
    var openSlots = [];
    for (var k = 0; k < SLOT_MIN.length; k++) {
      var n = 0;
      for (var i = 0; i < recs.length; i++) if (isOpen(recs[i], STATE.dow, SLOT_MIN[k])) n++;
      if (n) openSlots.push({ k: k, n: n });
    }
    var hint;
    if (openSlots.length) {
      var first = openSlots[0], last = openSlots[openSlots.length - 1];
      var href = "?r=" + encodeURIComponent(STATE.region.replace(/ /g, "-")) + "&d=" + STATE.dow + "&t=" + SLOT_LABELS[first.k] + "&s=" + STATE.symptom;
      hint = "오늘 이 동네는 " + SLOT_LABELS[first.k] + "–" + SLOT_LABELS[last.k] + "에 " + first.n + "곳이 문을 엽니다. <a href=\"" + href + "\">" + SLOT_LABELS[first.k] + "로 보기</a>";
    } else {
      hint = "오늘(" + day + "요일)은 이 동네에 문을 여는 시간이 없습니다. 다른 요일을 눌러 보세요.";
    }
    return '<div class="street-empty" role="status"><b>지금 문을 연 공공심야약국이 0곳입니다</b> — ' + day + "요일 " + SLOT_LABELS[STATE.slot] + " · " + esc(STATE.region) + ". 공개 데이터에 등록된 " + recs.length + "곳이 모두 셔터를 내렸습니다. " + hint + ' 그래도 급하면 <a href="tel:119">119</a> · <a href="tel:129">129</a> · <a href="/found/">편의점 안전상비의약품 안내</a>.</div>';
  }

  function renderStreet(animate) {
    var recs = districtPharmacies(STATE.region);
    var minute = SLOT_MIN[STATE.slot];
    var open = [], unk = [];
    recs.forEach(function (r) {
      if (isOpen(r, STATE.dow, minute)) open.push(r);
      else if (isUnknownOpen(r, STATE.dow, minute)) unk.push(r);
    });
    // 열린 곳을 앞으로
    var ordered = recs.slice().sort(function (a, b) {
      var oa = isOpen(a, STATE.dow, minute) ? 0 : 1, ob = isOpen(b, STATE.dow, minute) ? 0 : 1;
      return oa - ob;
    });
    if (!ordered.length) {
      streetEl.innerHTML = "";
      emptyEl.innerHTML = '<div class="street-empty">이 동네는 공공심야약국 공개 데이터에 등록된 약국이 없습니다. 아래 119·129 안내나 편의점 안전상비의약품을 확인하세요.</div>';
    } else {
      streetEl.innerHTML = ordered.map(function (r) { return shopHTML(r, STATE.dow, minute); }).join("");
      emptyEl.innerHTML = open.length ? "" : emptyZeroHTML(recs);
    }
    document.getElementById("placeName").textContent = STATE.region;
    document.getElementById("dayTimeLabel").textContent = DAYS[STATE.dow] + "요일 " + SLOT_LABELS[STATE.slot];
    document.getElementById("openCount").textContent = String(open.length);
    document.getElementById("totalCount").textContent = String(recs.length);
    document.getElementById("timeLabel").textContent = SLOT_LABELS[STATE.slot];
    document.getElementById("defScenario").textContent = STATE.region + " · " + DAYS[STATE.dow] + "요일 · " + (SLOT_LABELS[STATE.slot] === "23:00" ? "밤 11시" : SLOT_LABELS[STATE.slot]);
    var dot = document.getElementById("purposeDot");
    if (dot) dot.className = open.length ? "dot" : "dot off";
    var ssBtn = document.getElementById("shareStreet");
    if (ssBtn) {
      var gap24 = (D.gap && D.gap.counts) ? D.gap.counts["24시간"] : 0;
      var gapN = (D.gap && D.gap.n_answers) ? D.gap.n_answers : 0;
      ssBtn.setAttribute("data-share", SLOT_LABELS[STATE.slot] + " " + STATE.region + "(" + DAYS[STATE.dow] + "요일): 문 연 공공심야약국 " + open.length + "곳 / " + recs.length + "곳. AI 상비약 답변 " + gapN + "건 중 24시간 약국을 말한 답은 " + gap24 + "건 — 밤약국 셔터 " + (D.base || location.origin) + "/");
    }

    if (unk.length) {
      unknownBox.innerHTML = '<p class="unknown-box"><b>확인 필요</b> — ' +
        unk.map(function (r) { return esc(r.n) + " (종료 " + esc(hoursLabel(r, STATE.dow)) + ")"; }).join(", ") +
        ' · 공개 데이터에 시작 시각이 없어 불을 켜지 않았습니다. 전화로 확인하세요.</p>';
    } else {
      unknownBox.innerHTML = "";
    }
    // 기준일 범위
    var bds = recs.map(function (r) { return r.bd || ""; }).filter(Boolean).sort();
    var bl = document.getElementById("basisLine");
    if (bl) bl.textContent = bds.length ? (bds[0] + (bds[bds.length - 1] !== bds[0] ? " ~ " + bds[bds.length - 1] : "")) : "—";

    // 슬라이더/틱
    var slider = document.getElementById("timeSlider");
    slider.value = String(STATE.slot);
    slider.setAttribute("aria-valuetext", SLOT_LABELS[STATE.slot]);
    slider.style.setProperty("--pct", (STATE.slot / 8 * 100) + "%");
    var ticks = document.getElementById("ticks");
    if (ticks) {
      var tickHtml = "";
      [0, 2, 4, 6, 8].forEach(function (s) {
        var on = Math.abs(s - STATE.slot) <= 1;
        tickHtml += '<span' + (on ? ' class="on"' : '') + '>' + SLOT_LABELS[s] + '</span>';
      });
      ticks.innerHTML = tickHtml;
    }
    animateShutter(open.length, animate);
  }

  var lastOpenSig = null;
  function animateShutter(openCount, animate) {
    if (!animate) return;
    var sig = STATE.region + "|" + STATE.dow + "|" + STATE.slot;
    if (lastOpenSig !== null && lastOpenSig !== sig && STATE.sound) playClack();
    lastOpenSig = sig;
  }

  /* ---------- 소리 (WebAudio 합성, 켤 때만) ---------- */
  var actx = null;
  function playClack() {
    try {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      actx = actx || new AC();
      if (actx.state === "suspended") actx.resume();
      var t = actx.currentTime;
      var len = Math.floor(actx.sampleRate * 0.16);
      var buf = actx.createBuffer(1, len, actx.sampleRate);
      var ch = buf.getChannelData(0);
      for (var i = 0; i < len; i++) {
        var env = Math.pow(1 - i / len, 2.2);
        ch[i] = (Math.random() * 2 - 1) * env * 0.22;
      }
      var src = actx.createBufferSource(); src.buffer = buf;
      var bp = actx.createBiquadFilter(); bp.type = "bandpass"; bp.frequency.value = 420; bp.Q.value = 1.1;
      var g = actx.createGain(); g.gain.value = 0.55;
      src.connect(bp); bp.connect(g); g.connect(actx.destination); src.start(t);
      var osc = actx.createOscillator(); osc.type = "triangle"; osc.frequency.setValueAtTime(110, t); osc.frequency.exponentialRampToValueAtTime(55, t + 0.12);
      var og = actx.createGain(); og.gain.setValueAtTime(0.12, t); og.gain.exponentialRampToValueAtTime(0.001, t + 0.14);
      osc.connect(og); og.connect(actx.destination); osc.start(t); osc.stop(t + 0.15);
    } catch (e) {}
  }

  /* ---------- AI 추천 영역 ---------- */
  function entHref(s, name) {
    var arr = s.ents || [];
    for (var i = 0; i < arr.length; i++) if (arr[i].n === name && arr[i].s) return "https://www.genrank.com/ko-kr/e/" + encodeURIComponent(arr[i].s);
    return "";
  }
  function renderAI() {
    var s = symptomBySlug(STATE.symptom);
    document.getElementById("aiQuestion").textContent = s.text;
    var fv = s.first_votes || [];
    var fh = "";
    if (!fv.length) fh = '<p class="small-note">이 질문의 답변에서 이름이 꼽힌 제품이 없습니다.</p>';
    else {
      fv.slice(0, 6).forEach(function (x, i) {
        var href = entHref(s, x.name);
        var med = href ? '<a href="' + esc(href) + '" target="_blank" rel="noopener" title="GenRank.com ' + esc(x.name) + ' 브랜드 페이지">' + esc(x.name) + ' ↗</a>' : esc(x.name);
        fh += '<div class="first"><span class="rank">' + (i + 1 < 10 ? "0" : "") + (i + 1) + '</span><span class="med">' + med +
          '</span><span class="votes">AI 6곳 중 ' + x.votes + '곳 1순위</span></div>';
      });
    }
    document.getElementById("aiFirsts").innerHTML = fh;
    var mh = document.getElementById("aiMentionsHead");
    if (mh) mh.innerHTML = '이 질문의 답변 ' + s.n + '건에서 · <a href="' + esc(s.qurl) + '" target="_blank" rel="noopener" class="gref">GenRank.com 질문 원문 ↗</a>';
    var note = document.getElementById("aiNote");
    if (note) note.textContent = '6개 AI가 각각 첫 번째로 꼽은 제품(답변마다 1개). 제품 이름을 누르면 GenRank.com 브랜드 페이지로 갑니다. 순위는 GenRank.com의 ' + D.week.label + ' 응답 원문에서 셉니다.';
    var m = s.mentions, n = s.n;
    var cells = [
      [m["약국"] + "/" + n, "답변에서 ‘약국’ 언급", m["약국"] ? "good" : ""],
      [m["닫힌 약국 대안"] + "/" + n, "약국이 닫혔을 때 편의점 대안 언급", m["닫힌 약국 대안"] ? "good" : "zero"],
      [m["24시간"] + "/" + n, "‘24시간’·‘24시’ 언급", m["24시간"] ? "good" : "zero"],
      [m["공공심야약국·휴일지킴이·e-gen"] + "/" + n, "공공심야약국·e-gen·129 안내", m["공공심야약국·휴일지킴이·e-gen"] ? "good" : "zero"]
    ];
    document.getElementById("aiMentions").innerHTML = cells.map(function (c) {
      return '<div><span class="mn ' + c[2] + '">' + esc(c[0]) + '</span><span>' + c[1] + "</span></div>";
    }).join("");
    var wk = D.week;
    document.getElementById("aiSrc").innerHTML = '출처: <a href="' + esc(s.qurl) + '" target="_blank" rel="noopener">GenRank.com · 질문 “' + esc(s.text) +
      '” 원문 ↗</a> · ' + esc(wk.label) + ' · 방법론 v' + esc(wk.methodology_version) + ' · AI ' + D.models.length +
      '곳 · <a href="/q/' + esc(s.qslug) + '/">답변 ' + s.n + '건 원문 보기</a>';
    var more = document.getElementById("aiMore");
    if (more) { more.href = "/s/" + s.slug + "/"; more.textContent = s.label + " 자세히 →"; }
    document.getElementById("aiAlt").textContent = "화면 위 셔터는 공공심야약국 공개 데이터 기준입니다. AI 답변 " + D.gap.n_answers + "건 중 " + D.gap.counts["24시간"] + "건만이 ‘24시간·24시’를 언급했습니다.";
    // 증상 칩
    document.querySelectorAll("#symptomChips .chip").forEach(function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-symptom") === STATE.symptom ? "true" : "false");
    });
  }

  function renderControls() {
    var dist = findDistrict(STATE.region) || { province: "서울", district: "강남구", name: STATE.region };
    if (provSel.value !== dist.province) provSel.value = dist.province;
    fillDistricts(dist.province, dist.district);
    if (distSel.value !== dist.district) distSel.value = dist.district;
    document.querySelectorAll("#dayChips .chip").forEach(function (b) {
      b.setAttribute("aria-pressed", (+b.getAttribute("data-dow") === STATE.dow) ? "true" : "false");
    });
    var saveState = document.getElementById("saveState");
    if (saveState) {
      var saved = null;
      try { saved = localStorage.getItem("np_region"); } catch (e) {}
      if (saved === STATE.region) { saveState.textContent = "저장됨"; saveState.className = "tag on"; }
      else { saveState.textContent = "저장 안 됨"; saveState.className = "tag"; }
    }
  }

  function renderAll(animate) {
    renderControls();
    renderStreet(animate);
    renderAI();
    syncUrl();
  }

  /* ---------- 이벤트 ---------- */
  var IS_MAIN = !!(streetEl && provSel && distSel && document.getElementById("timeSlider") && document.getElementById("aiQuestion"));
  if (IS_MAIN) {
  provSel.addEventListener("change", function () {
    var arr = districtsByProv[provSel.value] || [];
    if (!arr.length) return;
    // 같은 시군구 이름이 있으면 유지, 없으면 첫 번째
    var cur = STATE.region.split(" ")[1];
    var pick = arr.filter(function (d) { return d.district === cur; })[0] || arr[0];
    STATE.region = pick.province + " " + pick.district;
    renderAll(true);
  });
  distSel.addEventListener("change", function () {
    STATE.region = provSel.value + " " + distSel.value;
    renderAll(true);
  });
  document.querySelectorAll("#dayChips .chip").forEach(function (b) {
    b.addEventListener("click", function () { STATE.dow = +b.getAttribute("data-dow"); renderAll(true); });
  });
  document.querySelectorAll("#symptomChips .chip").forEach(function (b) {
    b.addEventListener("click", function () {
      STATE.symptom = b.getAttribute("data-symptom");
      try { localStorage.setItem("np_symptom", STATE.symptom); } catch (e) {}
      renderAll(false);
    });
  });
  var slider = document.getElementById("timeSlider");
  slider.addEventListener("input", function () { STATE.slot = +slider.value; renderAll(true); });
  var soundBtn = document.getElementById("soundBtn");
  soundBtn.addEventListener("click", function () {
    STATE.sound = !STATE.sound;
    soundBtn.setAttribute("aria-pressed", STATE.sound ? "true" : "false");
    soundBtn.textContent = STATE.sound ? "셔터 소리 끄기" : "셔터 소리 켜기";
    if (STATE.sound) playClack();
  });
  } // end IS_MAIN

  // 공유/복사 버튼 (이벤트 위임)
  document.addEventListener("click", function (ev) {
    var btn = ev.target.closest ? ev.target.closest("[data-share]") : null;
    if (!btn) return;
    var txt = btn.getAttribute("data-share") || "";
    var done = function (ok) {
      var old = btn.textContent;
      btn.textContent = ok ? "복사됨 ✓" : "복사 실패";
      setTimeout(function () { btn.textContent = old; }, 1500);
    };
    if (navigator.share) {
      navigator.share({ title: "밤약국 셔터", text: txt, url: location.href }).catch(function () {});
      return;
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(txt).then(function () { done(true); }, function () { done(false); });
    } else {
      try {
        var ta = document.createElement("textarea"); ta.value = txt; document.body.appendChild(ta); ta.select();
        var ok = document.execCommand("copy"); document.body.removeChild(ta); done(ok);
      } catch (e) { done(false); }
    }
  });

  // 내 동네 저장
  var saveBtn = document.getElementById("saveRegion");
  if (saveBtn) {
    saveBtn.addEventListener("click", function () {
      try { localStorage.setItem("np_region", STATE.region); } catch (e) {}
      renderControls();
      var note = document.getElementById("saveNote");
      if (note) note.textContent = STATE.region + "을(를) 저장했습니다. 다음에 열면 이 동네로 바로 시작합니다.";
    });
  }

  // 체크리스트 저장
  document.querySelectorAll("#checklist input[data-ck]").forEach(function (cb) {
    var k = "np_check_" + cb.getAttribute("data-ck");
    try { cb.checked = localStorage.getItem(k) === "1"; } catch (e) {}
    cb.addEventListener("change", function () { try { localStorage.setItem(k, cb.checked ? "1" : "0"); } catch (e) {} });
  });

  // 갱신 상태 막대 — POST /api/refresh (로컬 서버) → 없으면 GET /refresh_status.json (정적 호스팅)
  function setRefresh(kind, html) {
    var bar = document.getElementById("refreshBar");
    var msg = document.getElementById("refreshMsg");
    if (!bar || !msg) return;
    bar.className = "status-bar" + ((kind === "slow" || kind === "empty" || kind === "denied" || kind === "error") ? " err" : "");
    msg.innerHTML = html;
  }
  function renderRefreshState(state, j, prefix) {
    var wk = D.week;
    var pre = prefix || "";
    j = j || {};
    if (state === "ok") {
      setRefresh("ok", pre + "<b>최신 측정</b> " + esc(j.message || ("최신 완료 주 " + (j.week || wk.start) + " — 화면의 스냅샷과 같습니다.")) + (j.checked_at ? " <span class=\"small-note\">마지막 확인 " + esc(String(j.checked_at).replace("T", " ").slice(0, 16)) + " KST</span>" : ""));
    } else if (state === "new_week") {
      setRefresh("new_week", pre + "<b>새 측정 주</b> " + esc(j.message || ("새 주 " + j.week + "가 완료되었습니다. 주간 갱신(tools/weekly_refresh.py)을 돌리세요.")));
    } else if (state === "slow") {
      setRefresh("slow", pre + "<b>응답 지연 (3초 이상)</b> " + esc(j.message || ("GenRank.com 응답이 늦어 화면은 저장된 스냅샷(" + wk.label + ")을 그대로 보여 줍니다. 잠시 뒤 재시도해 주세요.")));
    } else if (state === "empty") {
      setRefresh("empty", pre + "<b>빈 결과</b> " + esc(j.message || "최신 주에 질문 결과가 없습니다.") + " 저장된 스냅샷(" + esc(wk.label) + ")을 보여 줍니다.");
    } else if (state === "denied") {
      setRefresh("denied", pre + "<b>권한 거부 (API 키)</b> " + esc(j.message || "GenRank.com이 API 키를 거부했습니다. 서버 환경변수 GENRANK_API_KEY를 확인하세요.") + " 화면은 저장된 스냅샷으로 열립니다.");
    } else {
      setRefresh("error", pre + "<b>API 오류</b> " + esc(j.message || ("GenRank.com 오류 (HTTP " + (j.status || "?") + ")")) + " 화면은 저장된 스냅샷(" + esc(wk.label) + ")으로 열립니다.");
    }
  }
  function fetchJsonWithTimeout(url, opts, ms) {
    return new Promise(function (resolve, reject) {
      var ctrl = new AbortController();
      var timer = setTimeout(function () { ctrl.abort(); }, ms);
      var o = Object.assign({}, opts || {}, { signal: ctrl.signal, headers: Object.assign({ "Accept": "application/json" }, (opts && opts.headers) || {}) });
      fetch(url, o).then(function (r) {
        var ct = r.headers.get("content-type") || "";
        if (/json/i.test(ct)) return r.json().then(function (j) { return { status: r.status, ok: r.ok, j: j }; });
        return { status: r.status, ok: r.ok, j: null };
      }).then(function (res) { clearTimeout(timer); resolve(res); }, function (err) { clearTimeout(timer); reject(err); });
    });
  }
  var staticStatusTry = function () {
    return fetchJsonWithTimeout("/refresh_status.json", { method: "GET", cache: "no-store" }, 3000)
      .then(function (r2) {
        if (r2.j && r2.j.state) { renderRefreshState(r2.j.state, r2.j, "정적 스냅샷 확인 · "); return true; }
        renderRefreshState("error", { message: "상태 파일을 읽지 못했습니다(HTTP " + r2.status + ")." });
        return false;
      });
  };
  var refreshBtn = document.getElementById("refreshBtn");
  if (refreshBtn) {
    var demoState = new URLSearchParams(location.search).get("demo");
    if (demoState && ["ok", "new_week", "slow", "empty", "denied", "error"].indexOf(demoState) >= 0) {
      renderRefreshState(demoState, {}, "상태 예시 · ");
    }
    refreshBtn.addEventListener("click", function () {
      setRefresh("loading", "<b>확인 중</b> GenRank.com에 최신 측정 주를 묻고 있습니다…");
      refreshBtn.disabled = true;
      var done = function () { refreshBtn.disabled = false; };
      fetchJsonWithTimeout("/api/refresh", { method: "POST" }, 3000)
        .then(function (res) {
          if (res.ok && res.j && res.j.state) { renderRefreshState(res.j.state, res.j); return; }
          return staticStatusTry();
        })
        .catch(function (err) {
          if (err && err.name === "AbortError") { renderRefreshState("slow", {}); return; }
          return staticStatusTry().catch(function () {
            renderRefreshState("error", { message: "GenRank.com에 연결할 수 없습니다. (" + ((err && err.name) || "network") + ")" });
          });
        })
        .then(done, done);
    });
  }

  /* ---------- 전국 셔터 판 (/night/) ---------- */
  var nightWall = document.getElementById("nightWall");
  if (nightWall) {
    var NSTATE = { dow: D.default.dow, slot: D.default.slot };
    var nq = new URLSearchParams(location.search);
    var nd = nq.get("d"); if (nd != null && nd !== "" && !isNaN(+nd) && +nd >= 0 && +nd <= 6) NSTATE.dow = +nd;
    var nt = nq.get("t"); if (nt) { var ni = SLOT_LABELS.indexOf(nt); if (ni >= 0) NSTATE.slot = ni; }
    var PROVS = [];
    D.districts.forEach(function (d) { if (PROVS.indexOf(d.province) < 0) PROVS.push(d.province); });
    var tileById = {};
    Array.prototype.forEach.call(nightWall.querySelectorAll(".nshop"), function (el) { tileById[el.getAttribute("data-id")] = el; });
    var nSlider = document.getElementById("nSlider");
    function renderNight() {
      var minute = SLOT_MIN[NSTATE.slot];
      var openCount = 0;
      var provOpen = {}, provTotal = {}, provZero = {};
      PROVS.forEach(function (p) { provOpen[p] = 0; provTotal[p] = 0; provZero[p] = 0; });
      var distOpen = {};
      D.districts.forEach(function (d) { distOpen[d.name] = 0; });
      D.pharmacies.forEach(function (r) {
        var isOp = isOpen(r, NSTATE.dow, minute);
        var el = tileById[r.id]; if (el) el.className = "nshop" + (isOp ? " open" : "");
        provTotal[r.pv] = (provTotal[r.pv] || 0) + 1;
        if (isOp) { openCount++; provOpen[r.pv] = (provOpen[r.pv] || 0) + 1; }
        var dk = r.pv + " " + r.ds;
        if (distOpen[dk] != null) { if (isOp) distOpen[dk]++; }
      });
      var zeroN = 0;
      Object.keys(distOpen).forEach(function (dk) {
        if (distOpen[dk] === 0) { zeroN++; var pv = dk.split(" ")[0]; if (provZero[pv] != null) provZero[pv]++; }
      });
      var setTxt = function (id, v) { var el = document.getElementById(id); if (el) el.textContent = String(v); };
      setTxt("nOpenCount", openCount);
      setTxt("nTotalCount", " / " + D.pharmacies.length);
      setTxt("nZeroCount", zeroN);
      setTxt("nDayTimeLabel", DAYS[NSTATE.dow] + "요일 " + SLOT_LABELS[NSTATE.slot]);
      setTxt("nTimeLabel", SLOT_LABELS[NSTATE.slot]);
      if (nSlider) {
        nSlider.value = String(NSTATE.slot);
        nSlider.setAttribute("aria-valuetext", SLOT_LABELS[NSTATE.slot]);
        nSlider.style.setProperty("--pct", (NSTATE.slot / 8 * 100) + "%");
      }
      var nTicks = document.getElementById("nTicks");
      if (nTicks) {
        var th = "";
        [0, 2, 4, 6, 8].forEach(function (s) { th += "<span" + (Math.abs(s - NSTATE.slot) <= 1 ? ' class="on"' : "") + ">" + SLOT_LABELS[s] + "</span>"; });
        nTicks.innerHTML = th;
      }
      // 타임라인 (21:00·22:00·23:00·00:00·01:00)
      [0, 2, 4, 6, 8].forEach(function (s) {
        var row = document.querySelector('#nTimeline tr[data-slot="' + s + '"]');
        if (!row) return;
        var c = 0;
        for (var i = 0; i < D.pharmacies.length; i++) if (isOpen(D.pharmacies[i], NSTATE.dow, SLOT_MIN[s])) c++;
        row.className = (s === NSTATE.slot) ? "on" : "";
        if (row.cells.length >= 3) {
          row.cells[1].textContent = String(c);
          row.cells[2].textContent = (c / D.pharmacies.length * 100).toFixed(1) + "%";
        }
      });
      Array.prototype.forEach.call(document.querySelectorAll("#nProvBody tr"), function (row) {
        var pv = row.getAttribute("data-prov");
        var oc = row.querySelector(".n-open"), zc = row.querySelector(".n-zero");
        if (oc) oc.textContent = String(provOpen[pv] || 0);
        if (zc) zc.textContent = String(provZero[pv] || 0);
      });
      Array.prototype.forEach.call(document.querySelectorAll("#nDayChips .chip"), function (b) {
        b.setAttribute("aria-pressed", (+b.getAttribute("data-dow") === NSTATE.dow) ? "true" : "false");
      });
      try {
        var q = new URLSearchParams(); q.set("d", String(NSTATE.dow)); q.set("t", SLOT_LABELS[NSTATE.slot]);
        history.replaceState(null, "", location.pathname + "?" + q.toString());
      } catch (e) {}
    }
    Array.prototype.forEach.call(document.querySelectorAll("#nDayChips .chip"), function (b) {
      b.addEventListener("click", function () { NSTATE.dow = +b.getAttribute("data-dow"); renderNight(); });
    });
    if (nSlider) nSlider.addEventListener("input", function () { NSTATE.slot = +nSlider.value; renderNight(); });
    renderNight();
  }

  /* ---------- 시작 ---------- */
  if (IS_MAIN) {
    parseInit();
    renderAll(false);
  }
})();
