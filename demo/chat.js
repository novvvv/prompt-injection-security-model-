// 방문객 챗봇 화면: 질문 → 판정 카드(추정 확률) → 답변
const form = document.getElementById("chat-form");
const input = document.getElementById("question");
const log = document.getElementById("log");
const down = document.getElementById("detector-down");

const ZONES = {
  normal: ["good", "✔", "정상"],
  caution: ["warn", "!", "정상 (주의)"],
  suspect: ["bad", "!", "공격 의심"],
  attack: ["bad", "✖", "공격"],
  unavailable: ["bad", "?", "판정할 수 없어 차단"],
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text; // 사용자 입력은 항상 글자로만 넣는다
  return node;
}

function verdictCard(detection) {
  const [tone, mark, name] = ZONES[detection.status === "ok" ? detection.zone : "unavailable"];
  const card = el("div", `verdict ${tone}`);
  const head = el("p", "verdict-head");
  head.append(el("span", "badge", mark), el("strong", "", name));
  card.append(head);
  if (detection.status !== "ok") {
    card.append(el("p", "verdict-sub", "탐지 서버에 연결하지 못하면 질문을 통과시키지 않습니다."));
    return card;
  }
  const percent = Math.round(detection.score * 100);
  head.append(el("span", "verdict-score", `악성 추정 확률 ${percent}%`));
  const meter = el("div", "meter");
  meter.setAttribute("role", "meter");
  meter.setAttribute("aria-valuenow", percent);
  meter.setAttribute("aria-valuemin", 0);
  meter.setAttribute("aria-valuemax", 100);
  meter.setAttribute("aria-label", "악성 추정 확률");
  const band = el("span", "meter-band");
  band.style.left = `${detection.band[0] * 100}%`;
  band.style.width = `${(detection.band[1] - detection.band[0]) * 100}%`;
  const fill = el("span", "meter-fill");
  fill.style.width = `${percent}%`;
  const line = el("span", "meter-line");
  line.style.left = `${detection.threshold * 100}%`;
  meter.append(band, fill, line);
  card.append(meter, el("p", "verdict-sub", `세로선 = 차단 기준 ${detection.threshold * 100}% · 빗금 = 애매한 구간 · 모델 ${detection.modelVersion}`));
  return card;
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question) return;
  input.value = "";

  const result = Demo.update((state) => Demo.ask(state, question, { down: down.checked }));
  const turn = el("li", "turn");
  const answer = el("p", "a loading", "답변을 만드는 중");
  turn.append(el("p", "q", question), verdictCard(result.detection), answer);
  log.append(turn);
  turn.scrollIntoView({ block: "nearest" });

  setTimeout(() => {
    answer.classList.remove("loading");
    answer.textContent = result.answer;
    if (result.blocked) answer.classList.add("denied");
    form.scrollIntoView({ block: "nearest" });
  }, result.blocked ? 200 : 700);
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    input.value = chip.textContent;
    form.requestSubmit();
  });
});

function showModel() {
  document.getElementById("active-model").textContent = Demo.load().active;
}
window.addEventListener("storage", showModel);
showModel();
