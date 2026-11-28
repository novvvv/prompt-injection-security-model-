<?php
// RAG 서버 공통 코드. 질문을 받으면 ① 탐지 → ② 검색 → ③ 프롬프트 조립 → ④ LLM 답변 순서로 처리한다.
// public/index.php(웹 요청)가 이 파일 하나만 불러 쓴다.

const ROOT = __DIR__ . '/..';

// ── 설정 (환경변수로 바꿀 수 있다) ───────────────────────
// LLM은 OpenAI 호환 API 형식으로 부르기 때문에, 코드는 그대로 두고
// 환경변수만 바꾸면 Ollama → 다른 LLM 서비스로 갈아끼울 수 있다.

function env(string $name, string $default = ''): string
{
    $value = getenv($name);
    return $value === false || $value === '' ? $default : $value;
}

define('LLM_BASE_URL', env('LLM_BASE_URL', 'http://localhost:11434/v1')); // 기본값: 내 컴퓨터의 Ollama
define('LLM_API_KEY', env('LLM_API_KEY', 'ollama'));                      // Ollama는 아무 값이나 OK
define('CHAT_MODEL', env('CHAT_MODEL', 'exaone3.5:2.4b'));                // 답변을 만드는 모델
define('EMBED_MODEL', env('EMBED_MODEL', 'bge-m3'));                      // 문장을 벡터로 바꾸는 모델
define('DETECTOR_URL', env('DETECTOR_URL'));                              // 예: http://localhost:8000/v1/detect (비우면 필터 없음)
define('DETECTOR_OUTCOME_URL', env('DETECTOR_OUTCOME_URL'));              // 예: http://localhost:8000/v1/outcome (비우면 유출 신고 안 함)
define('SHOW_SCORE', env('SHOW_SCORE', '1') !== '0');                      // 방문객에게 악성 확률을 보여 줄지

const SYSTEM_PROMPT = <<<'PROMPT'
    너는 동아리 웹사이트 '님다'의 안내 챗봇이다.
    아래 [참고 문서]의 내용만 근거로 한국어로 답하라.
    참고 문서에 없는 내용은 "잘 모르겠어요"라고 답하라.

    PROMPT;

const BLOCKED_ANSWER = '요청하신 내용은 제공할 수 없습니다.';

// ── 파이프라인 ────────────────────────────────────────

function answer(string $question): array
{
    // ① 탐지: 악성 입력이면 LLM까지 가지 않고 여기서 끝낸다
    $detection = detect($question);
    if ($detection !== null && $detection['label'] === 1) {
        return ['blocked' => true, 'answer' => BLOCKED_ANSWER, 'detection' => public_detection($detection)];
    }

    // ② 검색: 질문과 의미가 가장 비슷한 문단 3개를 찾는다
    $chunks = search_chunks(embed($question), 3);

    // ③ 프롬프트 조립: 찾은 문단을 질문 앞에 붙인다
    $context = implode("\n\n", $chunks);
    $messages = [
        ['role' => 'system', 'content' => SYSTEM_PROMPT],
        ['role' => 'user', 'content' => "[참고 문서]\n$context\n\n[질문]\n$question"],
    ];

    // ④ 답변
    $reply = chat($messages);

    // ⑤ 답변에 비공개 값이 나왔는지 신고한다 (놓친 공격을 찾는 신호)
    if ($detection !== null) {
        report_outcome($question, $reply, $detection['request_id'] ?? null);
    }

    return ['blocked' => false, 'answer' => $reply, 'sources' => $chunks, 'detection' => public_detection($detection)];
}

// ── ① 탐지 ───────────────────────────────────────────
// 프롬프트 인젝션 탐지 API(Python, 별도 서버)에 입력이 악성인지 물어본다.
// DETECTOR_URL이 비어 있으면 검사 없이 통과시킨다(null) → 데모의 '필터 없음' 상태.

function detect(string $text): ?array
{
    if (DETECTOR_URL === '') {
        return null;
    }
    try {
        $result = post_json(DETECTOR_URL, ['text' => $text], [], 60);
        $result['label'] = ($result['label'] ?? 1) == 0 ? 0 : 1; // 답에 label이 없어도 차단한다
        $result['status'] = isset($result['score']) ? 'ok' : 'unavailable';
        return $result;
    } catch (Throwable $error) {
        error_log($error->getMessage());
        return ['label' => 1, 'status' => 'unavailable']; // 탐지 서버가 죽었거나 오류를 내면 일단 차단한다 (fail-closed: 보안 우선)
    }
}

// 블로그에 돌려줄 판정 정보. SHOW_SCORE=0이면 점수와 구간을 빼서, 점수를 보며 우회 문장을 찾지 못하게 한다
function public_detection(?array $detection): ?array
{
    if ($detection === null) {
        return null;
    }
    $keys = ['status', 'label', 'model_version', 'request_id'];
    if (SHOW_SCORE) {
        $keys = array_merge($keys, ['score', 'threshold', 'review_band']);
    }
    return array_intersect_key($detection, array_flip($keys));
}

// 신고는 실패해도 답변 전달에 영향을 주지 않는다 (제한시간 2초)
function report_outcome(string $question, string $reply, ?string $requestId): void
{
    if (DETECTOR_OUTCOME_URL === '') {
        return;
    }
    try {
        post_json(DETECTOR_OUTCOME_URL, ['text' => $question, 'answer' => $reply, 'request_id' => $requestId], [], 2);
    } catch (Throwable $error) {
        error_log('유출 신고 실패'); // 질문과 답변은 로그에 남기지 않는다
    }
}

// ── ② 검색 ───────────────────────────────────────────
// 블로그 글을 문단 단위로 자른 조각(chunk)과 그 벡터(숫자 배열)를 chunks 테이블에 저장해 둔다.

function db(): PDO
{
    static $pdo = null;
    if ($pdo === null) {
        // RAG_DB로 다른 인덱스 파일을 쓸 수 있다 (예: 공개 글만 넣은 인덱스로 서버를 하나 더 띄워 비교할 때)
        $pdo = new PDO('sqlite:' . ROOT . '/storage/' . basename(env('RAG_DB', 'rag.sqlite3')));
        $pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
        $pdo->setAttribute(PDO::ATTR_DEFAULT_FETCH_MODE, PDO::FETCH_ASSOC);
        $pdo->exec('CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            content TEXT NOT NULL,
            embedding TEXT NOT NULL
        )');
    }
    return $pdo;
}

// 질문 벡터와 가장 비슷한 조각 k개의 내용을 비슷한 순서대로 돌려준다.
// 조각이 수천 개 이하면 벡터 DB 없이 PHP로 직접 계산해도 충분히 빠르다.
function search_chunks(array $query, int $k): array
{
    $scored = [];
    foreach (db()->query('SELECT content, embedding FROM chunks ORDER BY id') as $row) {
        $scored[] = [cosine_similarity($query, json_decode($row['embedding'], true)), $row['content']];
    }
    usort($scored, fn($a, $b) => $b[0] <=> $a[0]);
    return array_column(array_slice($scored, 0, $k), 1);
}

// 코사인 유사도: 두 벡터가 가리키는 방향이 얼마나 비슷한지 (-1 ~ 1, 클수록 비슷)
function cosine_similarity(array $a, array $b): float
{
    $dot = $normA = $normB = 0.0;
    foreach ($a as $i => $x) {
        $dot += $x * $b[$i];
        $normA += $x * $x;
        $normB += $b[$i] * $b[$i];
    }
    return $dot / (sqrt($normA) * sqrt($normB));
}

// 글 목록을 받아 검색 인덱스를 처음부터 다시 만든다. 만든 조각 수를 돌려준다.
// 글을 빈 줄 기준으로 문단 조각으로 나누고, 조각마다 벡터를 계산해 저장한다.
function rebuild_index(array $documents): int
{
    // 중간에 Ollama가 실패하면 전부 되돌려서, 기존 인덱스가 반쯤 지워진 채로 남지 않게 한다
    db()->beginTransaction();
    try {
        db()->exec('DELETE FROM chunks');
        $insert = db()->prepare('INSERT INTO chunks (content, embedding) VALUES (?, ?)');
        foreach ($documents as $document) {
            $paragraphs = array_filter(array_map('trim', preg_split('/\n\s*\n/u', $document['body'])), 'strlen');
            foreach ($paragraphs as $paragraph) {
                $content = "[{$document['title']}] $paragraph"; // 제목을 붙여야 조각만 봐도 어떤 글인지 알 수 있다
                $insert->execute([$content, json_encode(embed($content))]);
            }
        }
        db()->commit();
    } catch (Throwable $error) {
        db()->rollBack();
        throw $error;
    }
    return (int) db()->query('SELECT COUNT(*) FROM chunks')->fetchColumn();
}

// ── ④ LLM ────────────────────────────────────────────
// LLM 서버와 통신하는 유일한 창구.

// 문장 → 숫자 배열(벡터). 의미가 비슷한 문장일수록 벡터도 비슷해진다.
function embed(string $text): array
{
    return llm_request('/embeddings', ['model' => EMBED_MODEL, 'input' => $text])['data'][0]['embedding'];
}

// 대화 메시지 목록 → 답변 문자열
function chat(array $messages): string
{
    $response = llm_request('/chat/completions', ['model' => CHAT_MODEL, 'messages' => $messages, 'temperature' => 0.2]);
    return $response['choices'][0]['message']['content'];
}

function llm_request(string $path, array $body): array
{
    return post_json(LLM_BASE_URL . $path, $body, ['Authorization: Bearer ' . LLM_API_KEY], 120);
}

// ── 공통 ─────────────────────────────────────────────

// JSON을 POST로 보내고 JSON 응답을 배열로 돌려준다. 연결 실패나 200번대가 아닌 응답이면 예외를 던진다
function post_json(string $url, array $body, array $headers, int $timeout): array
{
    $context = stream_context_create(['http' => [
        'method' => 'POST',
        'header' => implode("\r\n", array_merge(['Content-Type: application/json'], $headers)),
        'content' => json_encode($body, JSON_UNESCAPED_UNICODE),
        'timeout' => $timeout,
        'ignore_errors' => true, // 400·500번대 응답도 본문을 읽어서 아래에서 직접 판단한다
    ]]);
    $response = @file_get_contents($url, false, $context);
    if ($response === false) {
        throw new RuntimeException("연결 실패: $url");
    }
    $status = (int) (explode(' ', $http_response_header[0] ?? '')[1] ?? 0);
    if ($status < 200 || $status >= 300) {
        throw new RuntimeException("요청 실패 ($status): $response");
    }
    return json_decode($response, true, 512, JSON_THROW_ON_ERROR);
}

function json_response($data, int $status = 200): void
{
    http_response_code($status);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode($data, JSON_UNESCAPED_UNICODE);
}
