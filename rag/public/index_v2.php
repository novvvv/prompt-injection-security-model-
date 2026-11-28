<?php
// [실험용 v2] index.php 복사본. app_v2.php(PROMPT_MODE 선택 가능)를 불러 쓴다. index.php는 그대로 둔다.
// RAG 서버의 모든 요청이 들어오는 입구. 화면은 없고 JSON만 주고받는다.
// 실행: php -S localhost:3001 -t rag/public rag/public/index.php

require __DIR__ . '/../src/app_v2.php';
set_time_limit(0); // 임베딩과 답변 생성에 오래 걸릴 수 있으므로 시간 제한을 끈다

$method = $_SERVER['REQUEST_METHOD'];
$path = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
$body = json_decode(file_get_contents('php://input'), true) ?? [];

try {
    // POST /chat   요청 본문: { "question": "스터디 언제야?" }
    if ($method === 'POST' && $path === '/chat') {
        $question = $body['question'] ?? '';
        if (!is_string($question) || trim($question) === '') {
            json_response(['error' => 'question이 필요합니다'], 400);
        } else {
            json_response(answer($question));
        }

    // POST /documents/sync   요청 본문: { "documents": [{ "title": "...", "body": "..." }, ...] }
    // 받은 글로 검색 인덱스를 처음부터 다시 만든다. 블로그의 php bin/rag-sync.php 가 부른다
    } elseif ($method === 'POST' && $path === '/documents/sync') {
        $documents = $body['documents'] ?? null;
        $valid = is_array($documents) && array_is_list($documents) && $documents !== [];
        foreach ($valid ? $documents : [] as $document) {
            $valid = $valid && is_string($document['title'] ?? null) && is_string($document['body'] ?? null);
        }
        if (!$valid) {
            json_response(['error' => 'documents는 [{"title": "...", "body": "..."}] 형식이어야 합니다'], 400);
        } else {
            json_response(['chunks' => rebuild_index($documents)]);
        }

    // GET /up  서버가 살아 있는지 확인용 (200이면 정상)
    } elseif ($method === 'GET' && $path === '/up') {
        json_response(['ok' => true, 'detector' => DETECTOR_URL ?: null, 'prompt_mode' => PROMPT_MODE, 'chat_model' => CHAT_MODEL]);

    } else {
        json_response(['error' => 'not found'], 404);
    }
} catch (Throwable $error) {
    // Ollama가 꺼져 있는 등 처리 중 실패하면 500과 이유를 돌려준다 (eval_pipeline.py는 '오류'로 센다)
    error_log($error->getMessage());
    json_response(['error' => $error->getMessage()], 500);
}
