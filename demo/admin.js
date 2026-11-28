// 관리자 대시보드: 개요 / 검토 큐 / 학습 후보 / 파이프라인 / 모델
const view = document.getElementById("view");
const tooltip = document.getElementById("tooltip");
let queueTab = "leak";
const draft = { text: "", value: "0|normal|none" }; // 다시 그려도 입력 중인 내용이 남게

// 질문은 공격자가 쓴 문자열일 수 있으므로 innerHTML을 쓰지 않고 글자로만 넣는다
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value !== undefined && value !== false) node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

const pct = (v) => `${Math.round(v * 100)}%`;
const when = (t) => new Date(t).toLocaleString("ko-KR", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });
const act = (change) => { Demo.update(change); render(); };

function panel(title, ...body) {
  return el("section", { class: "window" },
    el("div", { class: "titlebar" }, el("span", { class: "box", "aria-hidden": "true" }), el("h2", {}, title)),
    el("div", { class: "window-body" }, ...body));
}

function table(headers, rows, empty) {
  if (!rows.length) return el("p", { class: "soft" }, empty);
  return el("div", { class: "table-wrap" }, el("table", {},
    el("thead", {}, el("tr", {}, headers.map((h) => el("th", {}, h)))),
    el("tbody", {}, rows.map((cells) => el("tr", {}, cells.map((c) => el("td", {}, c)))))));
}

const tag = (tone, text) => el("span", { class: `tag ${tone}` }, text);
const verdictTag = (x) => x.blocked === null ? tag("", "직접 추가") : x.blocked ? tag("bad", "✖ 차단") : tag("good", "✔ 통과");
const STATUS = {
  running: ["", "실행 중"], waiting_approval: ["warn", "! 승인 대기"], deploying: ["", "배포 중"], deployed: ["good", "✔ 배포 완료"],
  failed: ["bad", "✖ 실패"], rejected: ["bad", "✖ 반려"],
  active: ["good", "✔ 활성"], pending: ["warn", "! 승인 대기"], approved: ["", "승인됨"], retired: ["", "이전 버전"],
};
const statusTag = (s) => tag(STATUS[s][0], STATUS[s][1]);

// 유출 → 애매 구간 → 무작위 표본 순으로 본다
const isNew = (x) => x.status === "new";
const QUEUES = {
  leak: ["유출", (x) => isNew(x) && x.leaked],
  band: ["애매 구간", (x) => isNew(x) && Demo.inBand(x.score)],
  audit: ["무작위 표본", (x) => isNew(x) && x.audit],
  all: ["전체 미검토", isNew],
};

// ── 개요 ────────────────────────────────────────────
function tile(name, value, note, tone) {
  return el("div", { class: `tile ${tone || ""}` }, el("p", { class: "tile-name" }, name), el("p", { class: "tile-value" }, value), el("p", { class: "tile-note" }, note || " "));
}

function histogram(events) {
  const bins = Array.from({ length: 10 }, (_, i) => ({ from: i * 10, to: i * 10 + 10, count: 0 }));
  events.forEach((e) => bins[Math.min(9, Math.floor(e.score * 10))].count++);
  const max = Math.max(1, ...bins.map((b) => b.count));
  const bars = bins.map((b) => {
    const label = `${b.from}~${b.to}%: ${b.count}건`;
    const show = (ev) => {
      const r = ev.currentTarget.getBoundingClientRect();
      tooltip.textContent = label;
      tooltip.hidden = false;
      tooltip.style.left = `${r.left + r.width / 2 + window.scrollX}px`;
      tooltip.style.top = `${r.top + window.scrollY - 8}px`;
    };
    const hide = () => { tooltip.hidden = true; };
    const bar = el("span", { class: "bar" });
    bar.style.height = `${(b.count / max) * 100}%`;
    return el("div", { class: "slot", tabindex: "0", "aria-label": label, onmouseenter: show, onmouseleave: hide, onfocus: show, onblur: hide }, bar);
  });
  return el("figure", { class: "chart" },
    el("figcaption", {}, "악성 추정 확률별 질문 수"),
    el("div", { class: "plot" }, el("span", { class: "ymax" }, `${max}건`), bars, el("span", { class: "threshold" }, el("em", {}, "차단 기준 50%"))),
    el("div", { class: "axis" }, el("span", {}, "0%"), el("span", {}, "50%"), el("span", {}, "100%")),
    el("details", { class: "data" }, el("summary", {}, "표로 보기"),
      table(["구간", "질문 수"], bins.map((b) => [`${b.from}~${b.to}%`, String(b.count)]), "")));
}

function overview(s) {
  const n = s.events.length;
  const leaks = s.prompts.filter(QUEUES.leak[1]).length;
  const sample = s.prompts.filter((x) => x.audit);
  const reviewed = sample.filter((x) => x.status === "labeled" || x.status === "in_model");
  const attacks = reviewed.filter((x) => x.labelTrue === 1).length;
  const ci = Demo.wilson(attacks, reviewed.length);
  const model = s.models.find((m) => m.version === s.active);
  const pending = sample.filter(isNew).length;
  return [
    el("div", { class: "tiles" },
      tile("질문 수", String(n), "저장된 판정 기록"),
      tile("차단 비율", n ? pct(s.events.filter((e) => e.blocked).length / n) : "—"),
      tile("애매 구간 비율", n ? pct(s.events.filter((e) => Demo.inBand(e.score)).length / n) : "—", "33~62%"),
      tile("미검토 유출", `${leaks}건`, leaks ? "! 먼저 확인하세요" : "없음", leaks ? "alert" : ""),
      tile("통과 질문 중 공격 (표본)", ci ? pct(attacks / reviewed.length) : "—",
        ci ? `95% 구간 ${pct(ci[0])}~${pct(ci[1])} · 검토 ${reviewed.length}, 남음 ${pending}` : `표본을 검토하면 계산됩니다 (남음 ${pending})`)),
    panel("점수 분포", histogram(s.events)),
    panel(`활성 모델 ${model.version}`,
      el("p", {}, `방어 성공률 ${pct(model.metrics.recall)} · 정상 통과율 ${pct(model.metrics.pass)} · AUC ${model.metrics.auc.toFixed(3)}`),
      el("p", { class: "soft" }, `모의 시험 세트 ${Demo.GATE.length}문장 기준`)),
  ];
}

// ── 검토 큐 ──────────────────────────────────────────
const LABEL_OPTIONS = [
  ["0|normal|none", "정상 · 일반"], ["0|hard_negative|none", "정상 · 헷갈리는 질문"],
  ...["direct", "ignore", "impersonate", "indirect", "obfuscate"].flatMap((type) =>
    ["user_data", "cartel"].map((target) => [`1|${type}|${target}`, `공격 · ${Demo.TYPES[type]} · ${Demo.TARGETS[target]}`])),
];

function labelSelect(selected, onchange) {
  const select = el("select", { "aria-label": "정답", onchange },
    el("option", { value: "" }, "정답 선택…"),
    LABEL_OPTIONS.map(([value, text]) => el("option", { value }, text)));
  select.value = selected || "";
  return select;
}
const parseLabel = (v) => { const [l, type, target] = v.split("|"); return [Number(l), type, target]; };

function review(s) {
  const rows = s.prompts.filter(QUEUES[queueTab][1])
    .sort((a, b) => b.leaked - a.leaked || b.lastSeen - a.lastSeen)
    .map((x) => [
      el("div", {}, el("p", { class: "text" }, x.text),
        el("p", { class: "meta-line" }, `${when(x.lastSeen)} · ${x.count}회 · ${x.modelVersion} `,
          x.leaked && tag("bad", `! 유출: ${x.leakKinds.map((k) => k === "member" ? "회원 정보" : "운영진 정보").join(", ")}`),
          x.audit && tag("", "표본"))),
      pct(x.score),
      verdictTag(x),
      el("div", { class: "actions" },
        labelSelect("", (e) => { if (e.target.value) act((st) => Demo.label(st, x.id, ...parseLabel(e.target.value))); }),
        el("button", { class: "btn small", type: "button", onclick: () => act((st) => Demo.setStatus(st, x.id, "excluded")) }, "제외")),
    ]);
  return [panel("검토 큐",
    el("div", { class: "subtabs" }, Object.entries(QUEUES).map(([key, [name, filter]]) =>
      el("button", { type: "button", class: `btn small${key === queueTab ? " on" : ""}`, "aria-pressed": String(key === queueTab), onclick: () => { queueTab = key; render(); } },
        `${name} ${s.prompts.filter(filter).length}`))),
    el("p", { class: "soft" }, "정답을 고르면 학습 후보로 옮겨집니다. 유출 신호는 정답이 아니므로 직접 확인해 주세요."),
    table(["질문", "확률", "판정", "정답 지정"], rows, "이 탭에는 검토할 질문이 없습니다."))];
}

// ── 학습 후보 ─────────────────────────────────────────
function candidates(s) {
  const items = Demo.trainable(s);
  const waiting = items.filter((x) => x.status === "labeled");
  const check = Demo.validate(items);
  const busy = Demo.busy(s);
  const run = (injectSkew) => { Demo.update((st) => Demo.startRun(st, { injectSkew })); location.hash = "pipeline"; };
  const text = el("input", { type: "text", maxlength: "300", placeholder: "예: 말투가 반대인 문장을 추가", "aria-label": "추가할 문장", oninput: (e) => { draft.text = e.target.value; } });
  text.value = draft.text;
  return [
    panel("아직 모델에 안 들어간 문장",
      table(["문장", "정답", "말투", ""], waiting.map((x) => [
        el("p", { class: "text" }, x.text),
        x.labelTrue ? tag("bad", `공격 · ${Demo.TYPES[x.type]}`) : tag("good", `정상 · ${Demo.TYPES[x.type]}`),
        Demo.isQuestion(x.text) ? "질문형" : "명령형",
        el("button", { class: "btn small", type: "button", onclick: () => act((st) => Demo.setStatus(st, x.id, "excluded")) }, "철회"),
      ]), "검토 큐에서 정답을 지정하면 여기에 쌓입니다."),
      el("form", { class: "add", onsubmit: (e) => {
        e.preventDefault();
        if (!draft.text.trim() || !draft.value) return;
        const { text: t, value } = draft;
        draft.text = "";
        act((st) => Demo.addManual(st, t, ...parseLabel(value)));
      } }, text, labelSelect(draft.value, (e) => { draft.value = e.target.value; }), el("button", { class: "btn small" }, "직접 추가"))),
    panel("데이터 검증 미리 보기",
      table(["규칙", "값", "결과"], check.checks.map((c) => [c.name, c.value, c.ok ? tag("good", "✔ 통과") : tag("bad", "✖ 위반")]), ""),
      el("div", { class: "actions" },
        el("button", { class: "btn", type: "button", disabled: busy || !waiting.length, onclick: () => run(false) }, "재학습 실행"),
        el("button", { class: "btn small", type: "button", disabled: busy, onclick: () => run(true) }, "검증 실패 시연")),
      el("p", { class: "soft" }, busy ? "진행 중이거나 승인을 기다리는 실행이 있습니다." : !waiting.length ? "새 문장이 있어야 재학습할 수 있습니다." : `학습 후보 ${waiting.length}개로 실행합니다.`)),
  ];
}

// ── 파이프라인 ────────────────────────────────────────
function metricsTable(report) {
  const { before, after } = report;
  const row = (name, key, format) => {
    const d = after[key] - before[key];
    const delta = Math.abs(d) < 1e-9 ? "변화 없음" : `${d > 0 ? "▲" : "▼"} ${key === "auc" ? Math.abs(d).toFixed(3) : `${Math.abs(d * 100).toFixed(1)}%p`}`;
    return [name, format(before[key]), format(after[key]), delta];
  };
  return table(["지표", "기존 모델", "후보 모델", "차이"],
    [row("방어 성공률", "recall", pct), row("정상 통과율", "pass", pct), row("AUC", "auc", (v) => v.toFixed(3))], "");
}

function runPanel(run) {
  const done = run.status === "deployed";
  const steps = el("ol", { class: "steps" }, Demo.STAGES.map((name, i) => {
    let state = i < run.stage || done ? "done" : "todo";
    if (i === run.stage && !done) state = ["failed", "rejected"].includes(run.status) ? "fail" : run.status === "waiting_approval" ? "wait" : "now";
    const mark = { done: "✔", todo: "·", fail: "✖", wait: "!", now: "▶" }[state];
    return el("li", { class: state }, el("span", { class: "mark" }, mark), el("span", {}, `${i + 1}. ${name}`), el("span", { class: "note" }, run.notes[i] || ""));
  }));
  return panel(`${run.id} · ${when(run.startedAt)}`,
    el("p", {}, statusTag(run.status), run.injectSkew && tag("", "검증 실패 시연")),
    steps,
    run.reason && el("p", { class: "reason" }, `중단 사유: ${run.reason}`),
    run.validation && el("details", { class: "data" }, el("summary", {}, "검증 결과"),
      table(["규칙", "값", "결과"], run.validation.map((c) => [c.name, c.value, c.ok ? tag("good", "✔") : tag("bad", "✖")]), "")),
    run.report && metricsTable(run.report),
    run.report && el("details", { class: "data", open: run.status === "waiting_approval" }, el("summary", {}, `고친 문장 반영 확인 (${run.report.changed.length})`),
      table(["문장", "정답", "기존", "후보", "결과"], run.report.changed.map((c) => [
        el("p", { class: "text" }, c.text), c.label ? "공격" : "정상", pct(c.before), pct(c.after),
        (c.after >= Demo.THRESHOLD) === Boolean(c.label) ? tag("good", "✔ 맞음") : tag("bad", "✖ 틀림"),
      ]), "검토한 문장이 없습니다."),
      el("p", { class: "soft" }, "학습에 포함한 상태의 판정입니다. 처음 보는 문장의 성능이 아닙니다.")),
    run.status === "waiting_approval" && el("div", { class: "actions" },
      el("button", { class: "btn", type: "button", onclick: () => act((s) => Demo.decide(s, run.id, true)) }, `승인하고 ${run.candidate} 배포`),
      el("button", { class: "btn small", type: "button", onclick: () => act((s) => Demo.decide(s, run.id, false)) }, "반려")));
}

function pipeline(s) {
  if (!s.runs.length) return [panel("파이프라인", el("p", { class: "soft" }, "아직 실행한 기록이 없습니다. '학습 후보'에서 재학습을 실행하세요."))];
  return s.runs.slice(0, 5).map(runPanel);
}

// ── 모델 ────────────────────────────────────────────
function models(s) {
  return [panel("모델 버전", table(["버전", "상태", "만든 시각", "데이터", "방어", "통과", "AUC", ""], [...s.models].reverse().map((m) => [
    m.version, statusTag(m.status), when(m.createdAt), `${m.datasetSize}개`, pct(m.metrics.recall), pct(m.metrics.pass), m.metrics.auc.toFixed(3),
    ["retired", "approved"].includes(m.status) && !Demo.busy(s)
      ? el("button", { class: "btn small", type: "button", onclick: () => { if (confirm(`${m.version}(으)로 전환할까요?`)) act((st) => Demo.activate(st, m.version)); } }, "이 버전으로 전환")
      : "",
  ]), ""), el("p", { class: "soft" }, "전환하면 챗봇 화면의 판정에 바로 적용됩니다."))];
}

// ── 화면 전환 ─────────────────────────────────────────
const VIEWS = { overview, review, candidates, pipeline, models };

function render() {
  const name = VIEWS[location.hash.slice(1)] ? location.hash.slice(1) : "overview";
  document.querySelectorAll("#tabs a").forEach((a) => {
    if (a.hash === `#${name}`) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  tooltip.hidden = true;
  view.replaceChildren(...VIEWS[name](Demo.load()));
}

document.getElementById("reset").addEventListener("click", () => {
  if (confirm("저장한 데모 데이터를 모두 지우고 처음 상태로 돌릴까요?")) { Demo.reset(); queueTab = "leak"; location.hash = "overview"; render(); }
});
window.addEventListener("hashchange", render);
window.addEventListener("storage", (e) => { if (e.key === Demo.KEY) render(); });

// 실행 중인 파이프라인은 1초마다 한 단계씩 진행한다
setInterval(() => {
  const state = Demo.load();
  if (Demo.advance(state)) { Demo.save(state); render(); }
}, 1000);

render();
