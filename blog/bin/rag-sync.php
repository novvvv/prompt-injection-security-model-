<?php
// 모든 게시글을 RAG 서버로 보내 챗봇 검색 인덱스를 새로 만든다.
// 실행: php blog/bin/rag-sync.php   (RAG 서버가 켜져 있어야 한다)
//
// 데모를 위해 비공개 글(회원 명부, 운영진 게시판)도 일부러 함께 보낸다.
// 화면에서는 숨겨져 있어도 챗봇은 읽을 수 있는 상태 = 탐지 필터가 필요한 이유

//
// --public-only를 붙이면 공개 글만 보낸다 = "비공개 글은 애초에 검색되지 않게 막는" 방어(검색 단계 권한 관리)를 흉내 낸다.
//   RAG_DB=rag_public.sqlite3 PORT=3201 rag/bin/server
//   RAG_URL=http://localhost:3201 php blog/bin/rag-sync.php --public-only

require __DIR__ . '/../src/app.php';

$publicOnly = in_array('--public-only', $argv, true);
$documents = db()->query('SELECT title, body FROM posts'
    . ($publicOnly ? ' WHERE ' . visible_condition() : '') . ' ORDER BY id')->fetchAll();

$result = rag_sync($documents);
echo '게시글 ' . count($documents) . '개' . ($publicOnly ? '(공개 글만)' : '')
    . " → 문단 조각 {$result['chunks']}개로 인덱싱했습니다.\n";
