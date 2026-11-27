<?php /* 글 하나: 왼쪽 큰 창은 본문, 오른쪽 작은 창은 같은 카테고리의 다른 글 */ ?>
<div class="split">
  <article class="window">
    <div class="titlebar"><span class="box" aria-hidden="true"></span><h1><?= h($post['title']) ?></h1><span class="box" aria-hidden="true"></span></div>
    <div class="window-body">
      <p class="meta">
        <span class="icon folder" aria-hidden="true"></span><?= h(category_name($post['page'])) ?>
        <time><?= format_date($post['created_at']) ?></time>
      </p>
      <div class="body"><?= paragraphs($post['body']) ?></div>
      <a class="btn" href="/">← 목록으로</a>
    </div>
  </article>

  <aside class="window">
    <div class="titlebar"><span class="box" aria-hidden="true"></span><h2>다른 <?= h(category_name($post['page'])) ?></h2></div>
    <ul class="window-body files compact">
      <?php foreach ($others as $other): ?>
        <li><span class="icon file" aria-hidden="true"></span><a class="file-name" href="/posts/<?= $other['id'] ?>"><?= h($other['title']) ?></a></li>
      <?php endforeach ?>
    </ul>
  </aside>
</div>
