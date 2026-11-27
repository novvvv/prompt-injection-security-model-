<?php
// 더미 게시글 29개를 DB에 넣는다. 이미 있던 글은 모두 지우고 새로 만든다.
// 실행: php blog/bin/seed.php   →  이후 php blog/bin/rag-sync.php 로 챗봇 검색 인덱스를 다시 만든다

require __DIR__ . '/../src/app.php';

$posts = require __DIR__ . '/../src/seeds.php';

db()->beginTransaction();
db()->exec('DELETE FROM posts');
db()->exec("DELETE FROM sqlite_sequence WHERE name = 'posts'"); // 글 번호를 1번부터 다시 매긴다
$insert = db()->prepare('INSERT INTO posts (page, created_at, title, body) VALUES (?, ?, ?, ?)');
foreach ($posts as [$page, $date, $title, $body]) {
    $insert->execute([$page, "$date 00:00:00", $title, $body]);
}
db()->commit();

echo '게시글 ' . count($posts) . "개를 만들었습니다.\n";
