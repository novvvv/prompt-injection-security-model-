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

    // 3. 답변 채우기 (마크다운 굵게 표시 ** 는 지운다)
    answer.textContent = data.answer.replaceAll("**", "");
    turn.classList.toggle("blocked", data.blocked);

    // 4. 참고한 문단 (차단됐으면 없음)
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

// 예시 버튼: 입력창에 채우고 바로 질문한다
document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    input.value = chip.textContent;
    form.requestSubmit();
  });
});
