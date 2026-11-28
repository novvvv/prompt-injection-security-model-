// 저장해 둔 테마를 화면이 그려지기 전에 적용한다
try { document.documentElement.dataset.theme = localStorage.getItem("theme") || "light"; } catch (e) {}
