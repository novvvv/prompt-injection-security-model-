<?php /* 모든 화면이 공유하는 틀: 위쪽 메뉴 막대 + 데스크톱. 각 화면의 내용은 $content 자리에 들어간다 (app.php의 render) */ ?>
<!DOCTYPE html>
<html lang="ko" data-theme="light">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title><?= h($title) ?></title>
    <link rel="icon" href="data:,">
    <script>
      // 저장해 둔 테마를 화면이 그려지기 전에 적용한다 (깜빡임 방지). 저장된 게 없으면 라이트
      try { document.documentElement.dataset.theme = localStorage.getItem("theme") || "light"; } catch (e) {}
    </script>
    <!-- 한글 픽셀 글꼴 (Galmuri, SIL OFL) -->
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/galmuri@2.40.3/dist/galmuri.css">
    <link rel="stylesheet" href="/style.css">
  </head>
  <body>
    <header class="menubar">
      <a class="logo" href="/"><span class="icon lock" aria-hidden="true"></span>님다 OS</a>
      <nav>
        <a href="/"<?= $current === 'posts' ? ' class="current"' : '' ?>>글</a>
        <a href="/chat"<?= $current === 'chat' ? ' class="current"' : '' ?>>챗봇</a>
      </nav>
      <button id="theme" class="theme" type="button">다크</button>
      <time id="clock" class="clock"></time>
    </header>

    <main class="desktop">
<?= $content ?>
    </main>

    <script src="/theme.js"></script>
  </body>
</html>
