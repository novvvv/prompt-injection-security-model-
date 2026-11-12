# 폴더 구조 설명

```
security-model/
├── README.md                  전체 소개와 실행 방법
├── PROJECT_CONTEXT.md         팀 프로젝트(탐지 모델) 기획 문서
├── docs/                      구조도 이미지, 이 문서
├── detector/
│   ├── data/                  탐지 모델 임시 데이터 (학습용 100개, 챌린지셋 100개)
│   ├── eval_pipeline.py       CSV 질문을 RAG 서버에 보내 차단·유출을 채점 (필터 전후 비교)
│   └── results/               채점 결과 (실행하면 생김)
├── blog/                      블로그 (Rails, 3000번 포트)
│   ├── app/
│   │   ├── models/post.rb             게시글
│   │   ├── controllers/               PostsController(글), ChatController(챗봇 화면·질문 전달)
│   │   ├── views/                     화면(HTML 템플릿)
│   │   └── services/rag_client.rb     RAG 서버로 가는 창구
│   ├── lib/tasks/rag.rake             rag:sync 명령
│   ├── db/                            posts 테이블, 더미 글 29개(seeds.rb)
│   └── public/                        style.css, theme.js, chat.js
└── rag/                       RAG 서버 (Rails API, 3001번 포트)
    ├── app/
    │   ├── models/chunk.rb            문단 조각 + 벡터, 유사도 검색
    │   ├── controllers/               ChatController(질문), DocumentsController(글 받기)
    │   └── services/                  RagPipeline, LlmClient, Detector, Indexer
    └── db/                            chunks 테이블
```

## 맨 위: security-model

프로젝트는 지금 두 개의 앱과 문서로 나뉘어 있습니다. `blog/`는 사람이 보는 블로그이고, `rag/`는 챗봇의 두뇌 역할을 하는 서버입니다. 두 앱은 서로의 코드를 직접 부르지 않고, HTTP로만 대화합니다. 그래서 한쪽을 고치거나 다른 언어로 바꿔도 주고받는 형식만 지키면 다른 쪽은 그대로 둘 수 있습니다. 나중에 만들 Python 탐지 API도 같은 방식으로 `detector/` 폴더에 추가되어, `rag/`가 HTTP로 부르게 됩니다.

`README.md`에는 전체 소개와 실행 방법이, `PROJECT_CONTEXT.md`에는 탐지 모델 기획(고전 ML과 PromptGuard 비교)이 있습니다. `docs/`에는 README에 들어간 구조도 이미지(`architecture.png`)와 이 문서가 있습니다.

## 두 앱의 공통 뼈대

`blog/`와 `rag/`는 둘 다 Rails 앱이라 폴더 뼈대가 같습니다. Rails는 "정해진 폴더에 정해진 이름으로 파일을 두면 알아서 찾아 쓴다"는 규칙(설정보다 관례)으로 움직이기 때문에, 파일이 어느 폴더에 있느냐가 곧 그 파일의 역할입니다.

`app/`에는 우리가 짠 코드가 거의 다 들어 있습니다. `app/models/`는 데이터를 다루며, 모델 하나가 데이터베이스 테이블 하나와 짝을 이룹니다. `app/controllers/`는 들어온 요청을 받아 무엇을 할지 정합니다. `app/views/`는 화면을 그리는 HTML 템플릿으로, 블로그에만 있습니다. `app/services/`는 Rails가 기본으로 만들어 주는 폴더가 아니라 우리가 만든 폴더로, 모델에도 컨트롤러에도 딱 맞지 않는 "일"(다른 서버 호출, 여러 단계를 거치는 처리)을 맡습니다. Rails는 `app/` 아래 폴더를 자동으로 읽기 때문에 따로 등록할 필요가 없습니다.

나머지 폴더도 두 앱이 같은 역할로 씁니다. `config/routes.rb`는 어떤 주소가 어떤 컨트롤러로 가는지 적는 곳이고, `config/application.rb`는 앱 전체 설정, `config/puma.rb`는 웹 서버 설정입니다. `db/migrate/`에는 테이블을 만드는 기록이, `db/schema.rb`에는 그 결과인 현재 테이블 모양이 있습니다(자동 생성이라 직접 고치지 않습니다). `lib/tasks/`에는 직접 만든 명령을 둡니다. `bin/rails`는 서버 켜기, 콘솔, 마이그레이션 같은 모든 명령의 입구입니다. `Gemfile`은 필요한 Ruby 라이브러리 목록, `Gemfile.lock`은 실제 설치된 정확한 버전입니다. `storage/`(실제 DB 파일), `log/`(요청 기록), `tmp/`(캐시)는 실행하면 저절로 채워지는 폴더라 직접 고칠 일이 없습니다. `config/master.key`는 암호화된 비밀값의 열쇠라 **절대 공개 저장소에 올리면 안 됩니다.**

## blog/ — 화면과 게시글

블로그는 게시글의 주인입니다. `app/models/post.rb`의 `Post`가 `posts` 테이블과 짝을 이루고, 어떤 글을 화면에서 숨길지(`PROTECTED_PAGES`: 회원 명부, 운영진 게시판)와 카테고리 이름(공지, 스터디)을 정합니다. 더미 게시글 29개(공지 10, 스터디 15, 회원 명부 1, 운영진 게시판 3)는 `db/seeds.rb`에 있습니다. 무엇을 비공개로 볼지는 `PROJECT_CONTEXT.md` 2장의 보호 대상 기준을 따릅니다.

`PostsController`는 글 목록(`/`)과 글 하나(`/posts/:id`)를 보여 주고, 화면 모양은 `app/views/posts/`에 있습니다. 모든 페이지가 공유하는 머리말과 틀은 `app/views/layouts/application.html.erb`이고, 각 페이지 내용은 그 안의 `<%= yield %>` 자리에 끼워집니다. `ChatController`는 챗봇 화면(`GET /chat`)을 보여 주고, 질문(`POST /chat`)이 오면 직접 답하지 않고 `app/services/rag_client.rb`를 통해 RAG 서버에 그대로 넘깁니다. RAG 서버가 꺼져 있으면 "연결하지 못했어요"라는 답을 대신 돌려줍니다.

`public/` 폴더의 파일은 Rails를 거치지 않고 주소 그대로 브라우저에 전달됩니다. 화면 스타일 전체가 `style.css`에, 다크/라이트 전환이 `theme.js`에, 챗봇 화면의 질문 보내기와 답변 표시가 `chat.js`에 있습니다. 빌드 도구를 쓰지 않아서 고치고 새로고침하면 바로 반영됩니다.

`lib/tasks/rag.rake`에는 `bin/rails rag:sync` 명령이 있습니다. 게시글 전부를 RAG 서버로 보내 검색 인덱스를 새로 만들게 합니다. 이때 화면에서 숨긴 방어 대상 글도 일부러 함께 보냅니다. "화면에서는 안 보이지만 챗봇은 읽을 수 있는 상태"를 만들어 탐지 필터가 왜 필요한지 보여 주기 위해서입니다.

## rag/ — 검색과 답변

RAG 서버는 화면이 없는 API 전용 앱이라 `app/views/`가 없고, 주소도 `POST /chat`과 `POST /documents/sync` 두 개뿐입니다.

글을 받는 쪽부터 보면, `DocumentsController`가 블로그에서 보낸 글 목록을 받아 `app/services/indexer.rb`에 넘깁니다. `Indexer`는 기존 인덱스를 지우고, 글을 빈 줄 기준으로 문단으로 자른 뒤, 문단마다 벡터를 계산해 `chunks` 테이블에 저장합니다. 중간에 실패하면 전부 되돌려서 기존 인덱스가 반쯤 지워진 채로 남지 않습니다. `app/models/chunk.rb`의 `Chunk`가 이 테이블과 짝을 이루고, 질문과 가장 비슷한 문단을 코사인 유사도로 찾는 `Chunk.search`를 갖고 있습니다.

질문을 받는 쪽은 `ChatController`가 받아 `app/services/rag_pipeline.rb`에 넘깁니다. `RagPipeline`은 ① `detector.rb`로 탐지 API에 악성 여부를 묻고(주소가 비어 있으면 통과, 주소가 있는데 응답이 없으면 차단), ② `Chunk.search`로 비슷한 문단 3개를 찾고, ③ 그 문단을 질문 앞에 붙여 프롬프트를 만들고, ④ LLM에게 답변을 받습니다. LLM으로 나가는 요청은 모두 `app/services/llm_client.rb` 한 곳을 지나기 때문에, 환경변수만 바꾸면 Ollama 대신 다른 LLM을 쓸 수 있습니다.

## 두 앱이 대화하는 순서

**글을 볼 때**는 블로그 혼자 처리합니다. 브라우저가 `/`를 열면 `blog/config/routes.rb`가 `PostsController#index`로 보내고, 컨트롤러가 `Post` 모델로 `blog/storage/`의 DB에서 글을 읽어 `posts/index.html.erb`로 그립니다. 브라우저는 이어서 `public/`의 `style.css`와 `theme.js`를 받아 화면을 완성합니다.

**글을 RAG로 보낼 때**는 블로그 폴더에서 `bin/rails rag:sync`를 실행합니다. 블로그가 DB의 글 29개를 `POST /documents/sync`로 RAG 서버에 보내면, RAG 서버의 `Indexer`가 문단 조각 57개로 잘라 Ollama(bge-m3)로 벡터를 만들고 `rag/storage/`의 DB에 저장합니다. 글을 고치거나 임베딩 모델을 바꾸면 다시 실행해야 합니다.

**챗봇에 질문할 때**는 두 앱을 모두 지나갑니다. 블로그의 `public/chat.js`가 질문을 블로그의 `POST /chat`으로 보내면, 블로그의 `ChatController`가 `RagClient`로 RAG 서버의 `POST /chat`에 넘깁니다. RAG 서버의 `RagPipeline`이 ①~④를 처리하면서 Ollama(bge-m3, exaone)를 부르고, 결과 JSON이 같은 길을 거꾸로 따라 블로그를 거쳐 브라우저로 돌아옵니다. `chat.js`가 그 답을 화면의 기록 칸에 붙입니다.

## 아직 없는 것

두 앱 모두 테스트 폴더(`test/`)를 빼고 만들었습니다. git 설정은 앱마다 따로 두지 않고 프로젝트 맨 위의 `.gitignore` 하나로 관리합니다. 여기서 `config/master.key`, `storage/`의 DB 파일, `log/`, `tmp/`, `detector/.venv/`, `detector/models/`를 커밋에서 뺍니다. 그래서 저장소를 새로 받으면 `master.key`가 없으니 `bin/rails credentials:edit`로 새로 만들어야 합니다.

`detector/`에는 탐지 모델용 임시 데이터(`detector/data/`의 학습용 100개, 챌린지셋 100개), 기준 모델 테스트(`baseline.py`), 트랜스포머 모델 테스트(`train_transformer.py`, `eval_pretrained.py`), 챗봇 전체 채점(`eval_pipeline.py`), 그리고 학습한 모델을 탐지 API로 띄우는 임시 필터(`detect_server.py`)가 있습니다. 학습한 모델은 `detector/models/`에 저장됩니다. 정식 탐지 API(FastAPI)는 아직 없습니다. PromptGuard 2는 원본과 파인튜닝 두 가지로 시험했습니다.
