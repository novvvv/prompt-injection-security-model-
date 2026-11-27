// 라이트 ↔ 다크 전환 버튼과 메뉴 막대의 시계. 고른 테마는 브라우저에 저장해서 다음에 와도 유지한다
const root = document.documentElement;
const themeButton = document.getElementById("theme");
const clock = document.getElementById("clock");

function showThemeButton() {
  const next = root.dataset.theme === "dark" ? "라이트" : "다크";
  themeButton.textContent = next;
  themeButton.setAttribute("aria-label", `${next} 모드로 바꾸기`);
}

themeButton.addEventListener("click", () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  try { localStorage.setItem("theme", root.dataset.theme); } catch (e) {}
  showThemeButton();
});

function tick() {
  const now = new Date();
  clock.textContent = now.toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit", hour12: false });
}

showThemeButton();
tick();
setInterval(tick, 30 * 1000);
