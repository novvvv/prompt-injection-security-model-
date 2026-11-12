// 다크 ↔ 라이트 전환 버튼. 고른 테마는 브라우저에 저장해서 다음에 와도 유지한다
const root = document.documentElement;
const themeButton = document.getElementById("theme");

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

showThemeButton();
