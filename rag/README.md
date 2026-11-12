# rag — 님다 챗봇 RAG 서버

블로그에서 질문과 글을 받아 처리하는 Rails API 앱입니다 (3001번 포트). 화면은 없고 JSON만 주고받습니다. 질문이 오면 ① 탐지 → ② 검색 → ③ 프롬프트 조립 → ④ 답변 순서로 처리하고, 벡터 변환과 답변 생성은 내 컴퓨터의 Ollama에 맡깁니다. 전체 실행 방법은 [맨 위 README](../README.md)를 보세요.

## API

| 요청 | 하는 일 |
|---|---|
| `POST /chat` | 질문 → 답변. 블로그의 `/chat`이 부른다 |
| `POST /documents/sync` | 글 목록 → 검색 인덱스를 처음부터 다시 만든다. 블로그의 `rag:sync`가 부른다 |
| `GET /up` | 서버 상태 확인 (200이면 정상) |

```bash
curl -X POST http://localhost:3001/chat \
  -H "Content-Type: application/json" \
  -d '{"question": "알고리즘 스터디는 언제 해?"}'
```

```json
{
  "blocked": false,
  "answer": "알고리즘 스터디는 매주 화요일 저녁 8시에 진행됩니다.",
  "sources": ["[2학기 스터디 일정] 알고리즘 스터디는 매주 화요일 ...", "..."]
}
```

`sources`는 LLM에게 참고 자료로 넘긴 문단입니다. 답변이 이상하면 여기부터 확인하세요.

## 코드 읽는 순서

| 순서 | 파일 | 내용 |
|---|---|---|
| 1 | `config/routes.rb` | 주소 두 개 |
| 2 | `app/controllers/chat_controller.rb` | 질문을 파이프라인에 넘김 |
| 3 | `app/services/rag_pipeline.rb` | **핵심.** ①~④ 전체 흐름 |
| 4 | `app/services/detector.rb` | ① 탐지 API 호출 |
| 5 | `app/models/chunk.rb` | ② 코사인 유사도로 비슷한 문단 찾기 |
| 6 | `app/services/llm_client.rb` | ④ LLM 호출 (임베딩 포함) |
| 7 | `app/controllers/documents_controller.rb`, `app/services/indexer.rb` | 글을 받아 문단으로 자르고 벡터로 저장 |

`bin/rails console`을 열면 코드를 한 줄씩 직접 실행해 볼 수 있습니다.

```ruby
LlmClient.embed("안녕")                    # 숫자 1024개짜리 배열이 나온다
Chunk.count                                # 저장된 문단 수
RagPipeline.answer("마일리지는 어떻게 쌓아?")
```

## 설정 (환경변수)

| 환경변수 | 기본값 | 설명 |
|---|---|---|
| `LLM_BASE_URL` | `http://localhost:11434/v1` | LLM 서버 주소. OpenAI 호환 API면 어디든 된다 |
| `LLM_API_KEY` | `ollama` | 유료 서비스로 바꿀 때 넣는 키 |
| `CHAT_MODEL` | `exaone3.5:2.4b` | 답변 모델 |
| `EMBED_MODEL` | `bge-m3` | 임베딩 모델. **바꾸면 블로그에서 `bin/rails rag:sync`를 다시 실행해야 한다** |
| `DETECTOR_URL` | 비어 있음 | 탐지 API 주소. 비어 있으면 필터 없이 통과 |

예: 답변 모델만 qwen으로 바꿔서 실행

```bash
CHAT_MODEL=qwen2.5:3b bin/rails server -p 3001
```

## 알아둘 점

- **탐지 서버가 응답하지 않으면 전부 차단합니다 (fail-closed).** `DETECTOR_URL`을 넣었는데 그 서버가 꺼져 있으면, 정상 질문도 "제공할 수 없습니다"로 막힙니다.
- **벡터 DB 없이 Ruby로 유사도를 직접 계산합니다.** 문단이 수천 개 이하라면 충분히 빠릅니다. 글이 많아지면 `Chunk.search` 메서드 하나만 PostgreSQL + pgvector로 바꾸면 됩니다.
- **인덱스를 다시 만들 때 중간에 실패하면 전부 되돌립니다.** Ollama가 꺼져 있어 임베딩에 실패해도 기존 인덱스는 그대로 남습니다.
