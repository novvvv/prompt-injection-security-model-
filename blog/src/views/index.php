<?php /* 글 목록: 환영 창 하나 + 카테고리마다 창 하나 (글이 최신순으로) */ ?>
<section class="window welcome">
  <div class="titlebar"><span class="box" aria-hidden="true"></span><h1>WELCOME.TXT</h1><span class="box" aria-hidden="true"></span></div>
  <div class="window-body welcome-body">
    <div>
      <p class="big">님다 동아리 블로그에 오신 걸 환영합니다</p>
      <p class="soft">공지와 스터디 글을 읽거나, 챗봇에게 궁금한 걸 물어보세요.</p>
    </div>
    <a class="btn" href="/chat">챗봇 열기</a>
  </div>
</section>

<?php foreach ($sections as $name => $posts): ?>
  <section class="window">
    <div class="titlebar">
      <span class="box" aria-hidden="true"></span>
      <h2><span class="icon folder" aria-hidden="true"></span><?= h($name) ?></h2>
      <span class="count"><?= count($posts) ?>개</span>
    </div>

    <ol class="window-body files">
      <?php foreach ($posts as $post): ?>
        <li>
          <span class="icon file" aria-hidden="true"></span>
          <div class="text">
            <a class="file-name" href="/posts/<?= $post['id'] ?>"><?= h($post['title']) ?></a>
            <p><?= h(summary($post['body'])) ?></p>
          </div>
          <time><?= format_date($post['created_at']) ?></time>
        </li>
      <?php endforeach ?>
    </ol>
  </section>
<?php endforeach ?>
