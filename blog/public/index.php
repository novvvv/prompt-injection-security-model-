<?php
// 블로그의 모든 요청이 들어오는 입구. 주소를 보고 어떤 화면을 그릴지 정한다.
// 실행: php -S localhost:3000 -t blog/public blog/public/index.php

require __DIR__ . '/../src/app.php';
set_time_limit(0); // RAG 서버가 답을 만드는 데 오래 걸릴 수 있으므로 시간 제한을 끈다

$method = $_SERVER['REQUEST_METHOD'];
$path = rawurldecode(parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH));

// style.css, chat.js 같은 파일은 PHP를 거치지 않고 그대로 보낸다 (php -S 내장 서버 전용 규칙)
if (PHP_SAPI === 'cli-server' && $path !== '/' && is_file(__DIR__ . $path)) {
    return false;
}

// GET /  글 목록. 카테고리별로 묶고, 각 카테고리 안에서는 최신 글부터
if ($method === 'GET' && $path === '/') {
    render('index', ['sections' => posts_by_category()], 'posts');

// GET /posts/:id  글 하나. 비공개 카테고리의 글은 없는 글(404)로 처리한다
} elseif ($method === 'GET' && preg_match('#^/posts/(\d+)$#', $path, $match)) {
    $post = find_visible_post((int) $match[1]);
    if ($post === null) {
        http_response_code(404);
        render('not_found', [], 'posts', '찾을 수 없음 · 님다');
    } else {
        render('show', ['post' => $post, 'others' => other_posts($post)], 'posts', $post['title']);
    }

// GET /chat  챗봇 화면
} elseif ($method === 'GET' && $path === '/chat') {
    render('chat', [], 'chat', '챗봇 · 님다');

// POST /chat  요청 본문: { "question": "스터디 언제야?" }
// 질문을 RAG 서버에 그대로 넘기고, 받은 답을 화면(chat.js)에 돌려준다
} elseif ($method === 'POST' && $path === '/chat') {
    $question = json_decode(file_get_contents('php://input'), true)['question'] ?? '';
    if (!is_string($question) || trim($question) === '') {
        json_response(['error' => 'question이 필요합니다'], 400);
    } else {
        try {
            json_response(rag_chat($question));
        } catch (Throwable $error) {
            error_log($error->getMessage());
            json_response([
                'blocked' => false,
                'answer' => '챗봇 서버(rag)에 연결하지 못했어요. rag 서버가 켜져 있는지 확인해 주세요.',
            ], 503);
        }
    }

// GET /up  서버가 살아 있는지 확인용 (200이면 정상)
} elseif ($method === 'GET' && $path === '/up') {
    echo 'OK';

} else {
    http_response_code(404);
    render('not_found', [], 'posts', '찾을 수 없음 · 님다');
}
