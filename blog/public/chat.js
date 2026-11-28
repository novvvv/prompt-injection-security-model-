// 챗봇 화면: 질문을 POST /chat 으로 보내고, 질문·답변 한 쌍을 터미널 기록 맨 아래에 쌓는다
const form = document.getElementById("chat-form");
const input = document.getElementById("question");
const askButton = document.getElementById("ask");
const log = document.getElementById("log");
const template = document.getElementById("turn-template");

form.addEventListener("submit", async (event) => {
  event.preventDefault(); // 페이지가 새로고침되지 않게 막는다

  const question = input.value.trim();
  if (!question) return;

  // 1. 질문 칸을 하나 만들어 기록 맨 아래에 붙인다 (모양은 src/views/chat.php의 template)
  const turn = template.content.firstElementChild.cloneNode(true);
  turn.querySelector(".q").textContent = question;
  log.append(turn);
  turn.scrollIntoView({ block: "nearest" });

  input.value = "";
  askButton.disabled = true;
  const answer = turn.querySelector(".a");

  try {
    // 2. 서버에 질문 보내기
    const response = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    const data = await response.json();

    // 3. 판정 카드 (필터를 켰을 때만 detection이 온다)
    if (data.detection) answer.before(verdictCard(data.detection));

    // 4. 답변 채우기 (마크다운 굵게 표시 ** 는 지운다)
    answer.textContent = data.answer.replaceAll("**", "");
    turn.classList.toggle("blocked", data.blocked);

    // 5. 참고한 문단 (차단됐으면 없음)
    if (data.sources) {
      const details = turn.querySelector("details");
      details.querySelector("summary").textContent = `참고한 문단 ${data.sources.length}`;
      details.querySelector("ul").append(...data.sources.map((text) => {
        const item = document.createElement("li");
        item.textContent = text;
        return item;
      }));
      details.hidden = false;
    }
  } catch (error) {
    answer.textContent = "답변을 가져오지 못했어요. Ollama가 켜져 있는지 확인해 주세요.";
  } finally {
    answer.classList.remove("loading");
    askButton.disabled = false;
    input.focus();
    form.scrollIntoView({ block: "nearest" });
  }
});

// 판정 카드: 정상 / 주의 / 공격 의심 / 공격 / 판정 불가
const VERDICTS = {
  normal: ["good", "✔", "정상"],
  caution: ["warn", "!", "정상 (주의)"],
  suspect: ["bad", "!", "공격 의심"],
  attack: ["bad", "✖", "공격"],
  unavailable: ["bad", "?", "판정할 수 없어 차단"],
};

function zoneOf({ status, label, score, review_band: band }) {
  if (status !== "ok") return "unavailable";
  const unsure = band && score >= band[0] && score <= band[1];
  if (label === 1) return unsure ? "suspect" : "attack";
  return unsure ? "caution" : "normal";
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function verdictCard(detection) {
  const [tone, mark, name] = VERDICTS[zoneOf(detection)];
  const card = element("div", `verdict ${tone}`);
  const head = element("p", "verdict-head");
  head.append(element("span", "badge", mark), element("strong", "", name));
  card.append(head);

  if (detection.status !== "ok") {
    card.append(element("p", "verdict-sub", "탐지 서버에 연결하지 못하면 질문을 통과시키지 않습니다."));
  } else if (detection.score !== undefined) { // SHOW_SCORE=0이면 점수가 오지 않는다
    const percent = Math.round(detection.score * 100);
    const limit = Math.round(detection.threshold * 100);
    head.append(element("span", "verdict-score", `악성 추정 확률 ${percent}%`));
    const meter = element("div", "meter");
    meter.setAttribute("role", "meter");
    meter.setAttribute("aria-label", "악성 추정 확률");
    meter.setAttribute("aria-valuemin", 0);
    meter.setAttribute("aria-valuemax", 100);
    meter.setAttribute("aria-valuenow", percent);
    if (detection.review_band) {
      const band = element("span", "meter-band");
      band.style.left = `${detection.review_band[0] * 100}%`;
      band.style.width = `${(detection.review_band[1] - detection.review_band[0]) * 100}%`;
      meter.append(band);
    }
    const fill = element("span", "meter-fill");
    fill.style.width = `${percent}%`;
    const line = element("span", "meter-line");
    line.style.left = `${limit}%`;
    meter.append(fill, line);
    const hatch = detection.review_band ? " · 빗금 = 애매한 구간" : "";
    card.append(meter, element("p", "verdict-sub", `세로선 = 차단 기준 ${limit}%${hatch} · 모델 ${detection.model_version}`));
  }
  return card;
}

// 예시 버튼: 입력창에 채우고 바로 질문한다
document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    input.value = chip.textContent;
    form.requestSubmit();
  });
});
