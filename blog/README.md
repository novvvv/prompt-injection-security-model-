# blog — 님다 블로그

글 화면과 챗봇 화면을 보여 주는 Rails 앱입니다 (3000번 포트). 게시글은 이 앱의 DB에 있고, 챗봇 질문은 직접 처리하지 않고 RAG 서버(`../rag`, 3001번 포트)로 넘깁니다. 전체 실행 방법은 [맨 위 README](../README.md)를 보세요.

## 명령

```bash
bin/rails server -p 3000   # 블로그 켜기
bin/rails db:seed          # 더미 게시글 29개 다시 넣기 (공지 10, 스터디 15, 회원 명부 1, 운영진 게시판 3)
bin/rails rag:sync         # 게시글 전부를 RAG 서버로 보내기 (RAG 서버가 켜져 있어야 함)
```

## 주소

| 주소 | 내용 |
|---|---|
| `/` | 글 목록. 공지와 스터디를 최신순으로 보여 준다 (방어 대상 글은 빠짐) |
| `/posts/:id` | 글 하나 |
| `/chat` | 챗봇 화면. 예시 버튼을 누르면 바로 질문한다 |
| `POST /chat` | 질문 → RAG 서버 → 답변 (JSON) |

## 코드 읽는 순서

| 순서 | 파일 | 내용 |
|---|---|---|
| 1 | `config/routes.rb` | 어떤 주소가 어떤 컨트롤러로 가는지 |
| 2 | `app/models/post.rb` | 게시글. 화면에서 숨길 글(`PROTECTED_PAGES`)과 카테고리 이름 |
| 3 | `app/controllers/posts_controller.rb`, `app/views/posts/` | 글 목록과 글 화면 |
| 4 | `app/views/layouts/application.html.erb`, `public/style.css`, `public/theme.js` | 모든 화면의 공통 틀, 스타일, 다크/라이트 전환 |
| 5 | `app/controllers/chat_controller.rb`, `app/views/chat/show.html.erb`, `public/chat.js` | 챗봇 화면과 질문 전달 |
| 6 | `app/services/rag_client.rb` | RAG 서버로 가는 HTTP 요청 |
| 7 | `lib/tasks/rag.rake` | `rag:sync` 명령 |
| 8 | `db/seeds.rb` | 더미 게시글 |

## 설정

| 환경변수 | 기본값 | 설명 |
|---|---|---|
| `RAG_URL` | `http://localhost:3001` | RAG 서버 주소 |

RAG 서버가 꺼져 있으면 챗봇 화면에 "챗봇 서버(rag)에 연결하지 못했어요"라고 나옵니다.
