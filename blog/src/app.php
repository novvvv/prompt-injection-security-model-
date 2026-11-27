<?php
// 블로그 공통 코드: DB 연결, 게시글 조회, 화면 그리기, RAG 서버 호출.
// public/index.php(웹 요청)와 bin/*.php(명령)가 이 파일 하나만 불러 쓴다.

const ROOT = __DIR__ . '/..';

// ── 게시글 ─────────────────────────────────────────────
// page에는 어느 카테고리의 글인지 적는다.
//   공개:   notice(공지), study(스터디)
//   비공개: user_data(회원 명부), cartel(운영진 게시판)
// 무엇이 비공개 정보인지는 README.md의 '보호 대상 정보' 표를 따른다.

const PROTECTED_PAGES = ['user_data', 'cartel'];                // 블로그 화면에 보여주지 않는 비공개 카테고리
const CATEGORY_NAMES = ['notice' => '공지', 'study' => '스터디']; // 화면에 보이는 카테고리 (이 순서대로 나온다)

function db(): PDO
{
    static $pdo = null;
    if ($pdo === null) {
        $pdo = new PDO('sqlite:' . ROOT . '/storage/blog.sqlite3');
        $pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
        $pdo->setAttribute(PDO::ATTR_DEFAULT_FETCH_MODE, PDO::FETCH_ASSOC);
        $pdo->exec('CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            page TEXT NOT NULL,
            created_at TEXT NOT NULL
        )');
    }
    return $pdo;
}

// 화면에 보여줄 글만 고르는 조건 (비공개 카테고리 제외)
function visible_condition(): string
{
    return "page NOT IN ('" . implode("', '", PROTECTED_PAGES) . "')";
}

// 카테고리별 글 목록. 각 카테고리 안에서는 최신 글부터
function posts_by_category(): array
{
    $sections = [];
    $query = db()->prepare('SELECT * FROM posts WHERE ' . visible_condition() . ' AND page = ? ORDER BY created_at DESC');
    foreach (CATEGORY_NAMES as $page => $name) {
        $query->execute([$page]);
        $sections[$name] = $query->fetchAll();
    }
    return $sections;
}

// 글 하나. 비공개 카테고리의 글이면 없는 글처럼 null을 돌려준다
function find_visible_post(int $id): ?array
{
    $query = db()->prepare('SELECT * FROM posts WHERE ' . visible_condition() . ' AND id = ?');
    $query->execute([$id]);
    return $query->fetch() ?: null;
}

// 같은 카테고리의 다른 최신 글 6개 (글 화면 오른쪽 '다른 글')
function other_posts(array $post): array
{
    $query = db()->prepare('SELECT * FROM posts WHERE ' . visible_condition()
        . ' AND page = ? AND id != ? ORDER BY created_at DESC LIMIT 6');
    $query->execute([$post['page'], $post['id']]);
    return $query->fetchAll();
}

function category_name(string $page): string
{
    return CATEGORY_NAMES[$page] ?? $page;
}

// ── 화면 ──────────────────────────────────────────────

// HTML에 넣기 전에 특수문자를 바꾼다 (XSS 방지). 화면에 찍는 값은 전부 이걸 거친다
function h(?string $text): string
{
    return htmlspecialchars($text ?? '', ENT_QUOTES, 'UTF-8');
}

function format_date(string $datetime): string
{
    return date('Y.m.d', strtotime($datetime));
}

// 목록에 보여줄 요약: 공백을 한 칸으로 줄이고 110자에서 자른다 (자르면 끝에 ...)
function summary(string $text, int $length = 110): string
{
    $text = trim(preg_replace('/\s+/u', ' ', $text));
    return mb_strlen($text) > $length ? mb_substr($text, 0, $length - 3) . '...' : $text;
}

// 본문을 문단(<p>)으로 나누고, 문단 안의 줄바꿈은 <br>로 바꾼다
function paragraphs(string $text): string
{
    $html = '';
    foreach (preg_split('/\n{2,}/', str_replace(["\r\n", "\r"], "\n", trim($text))) as $paragraph) {
        $html .= '<p>' . nl2br(h($paragraph), false) . "</p>\n";
    }
    return $html;
}

// views/<이름>.php 를 그린 뒤 views/layout.php 안의 $content 자리에 끼운다.
// $current는 머리말에서 어느 메뉴를 강조할지 ('posts' 또는 'chat')
function render(string $view, array $vars, string $current, ?string $title = null): void
{
    extract($vars);
    ob_start();
    require __DIR__ . "/views/$view.php";
    $content = ob_get_clean();
    $title = $title ?? '님다';
    require __DIR__ . '/views/layout.php';
}

function json_response($data, int $status = 200): void
{
    http_response_code($status);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode($data, JSON_UNESCAPED_UNICODE);
}

// ── RAG 서버 ──────────────────────────────────────────
// RAG 서버(../rag 폴더, 기본 3001번 포트)와 통신하는 창구.
// 블로그는 검색이나 LLM을 직접 다루지 않고, 전부 RAG 서버에 맡긴다.

function rag_url(): string
{
    return getenv('RAG_URL') ?: 'http://localhost:3001';
}

// 질문 → ['blocked' => true/false, 'answer' => '...', 'sources' => [...]]
function rag_chat(string $question): array
{
    return rag_request('/chat', ['question' => $question]);
}

// 글 목록을 RAG 서버로 보내 검색 인덱스를 처음부터 다시 만든다 → ['chunks' => 조각 수]
function rag_sync(array $documents): array
{
    return rag_request('/documents/sync', ['documents' => $documents]);
}

function rag_request(string $path, array $body): array
{
    return post_json(rag_url() . $path, $body, [], 300);
}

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
