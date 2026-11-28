# 님다 MLOps — 온프레미스 아키텍처

> 상태: **구현 완료, 동작 확인** (2026-11-29). 지금 실제로 돌아가는 구조입니다.
> AWS로 옮길 때의 구조는 [aws-architecture.md](aws-architecture.md), 검증·관문 같은 규칙의 상세는 [architecture.md](architecture.md)에 있습니다.

## 1. 한눈에 보기

모든 구성 요소가 컴퓨터 한 대에서 실행됩니다. 클라우드 서비스를 쓰지 않으며, 질문·답변·모델·데이터가 이 컴퓨터 밖으로 나가지 않습니다.

```mermaid
flowchart LR
  V([방문객]) --> B["블로그<br/>PHP :3000"]
  B --> R["RAG 서버<br/>PHP :3001"]
  R -->|"① POST /v1/detect<br/>⑤ POST /v1/outcome"| D["탐지 API<br/>FastAPI :8000"]
  R -->|"② 임베딩 ④ 답변"| L["Ollama :11434<br/>EXAONE 3.5 · bge-m3"]
  R --- RI[("rag.sqlite3<br/>검색 인덱스")]
  B --- BD[("blog.sqlite3<br/>게시글")]

  A([관리자]) --> M["관리 대시보드<br/>FastAPI :4000"]
  D -->|질문·판정·유출 저장| S[("mlops.sqlite3")]
  M <--> S
  M -->|실행 · 승인| P["재학습 파이프라인<br/>별도 Python 프로세스"]
  P <--> S
  P -->|후보 모델 저장 · active.json 교체| G[("mlops/var/models/")]
  D -->|요청마다 active.json 확인| G
```

| 구분 | 내용 |
|---|---|
| 실행 | `ADMIN_PASSWORD=... ./run.sh --mlops` 한 줄로 5개 프로세스를 켜고, Ctrl+C로 모두 끕니다 |
| 네트워크 | 모든 서버가 `127.0.0.1`에만 열려 있어 이 컴퓨터에서만 접속할 수 있습니다 |
| 외부 연결 | 화면 글꼴(CDN)뿐입니다. 처음 설치할 때만 `pip`, `ollama pull`이 인터넷을 씁니다 |
| 확인한 환경 | Apple M1 Pro, 메모리 16GB, macOS, PHP 8.6, Python 3.14 |

## 2. 구성 요소

| 구성 요소 | 포트 | 기술 | 코드 | 하는 일 |
|---|---|---|---|---|
| 블로그 | 3000 | PHP 내장 서버, SQLite | [blog/](../../blog/) | 글 목록, 챗봇 화면, 판정 카드 표시 |
| RAG 서버 | 3001 | PHP 내장 서버, SQLite | [rag/](../../rag/) | 탐지 → 검색 → 답변 → 유출 신고 |
| 탐지 API | 8000 | FastAPI, scikit-learn, kiwipiepy | [detector/serve/](../../detector/serve/detect_server.py) | 악성 점수, 질문 저장, 유출 판정, 활성 모델 교체 |
| 관리 대시보드 | 4000 | FastAPI, 순수 JS | [mlops/admin/](../../mlops/admin/) | 개요, 검토 큐, 학습 후보, 파이프라인, 모델 |
| 재학습 파이프라인 | — | Python 프로세스 | [mlops/pipeline/](../../mlops/pipeline/) | 대시보드가 필요할 때 실행 |
| Ollama | 11434 | 로컬 LLM 서버 | (별도 앱) | 답변 생성, 문장 임베딩 |

포트가 이미 쓰이고 있으면 `run.sh`가 100을 더한 포트부터 빈 곳을 찾습니다(예: 4000 → 4100).

### 코드 구조

```
detector/                   판정
├── serve/detect_server.py     /v1/detect, /v1/outcome, /up
├── preprocess.py              전처리 (학습·판정·저장 공통)
├── leak.py                    비공개 값 목록과 유출 판정
└── common.py                  모델 조립, 지표
mlops/
├── adapters/                  저장하는 곳 (AWS로 옮길 때 바꾸는 층)
│   ├── db.py                     SQLite 표 정의
│   ├── store.py                  질문, 판정 기록, 유출, 라벨
│   ├── registry.py               모델 버전, 해시 확인, 활성 전환
│   └── runs.py                   실행 기록, 동시 실행 잠금
├── pipeline/                  재학습 단계 (run.py가 순서대로 호출)
│   ├── snapshot.py  validate.py  train.py  evaluate.py  gate.py  release.py
│   └── run.py
├── admin/                     app.py(API), auth.py(로그인), static/(화면)
├── bootstrap.py               최초 모델 v0001
└── data/must_pass.csv         배포 전에 반드시 맞혀야 하는 문장
```

## 3. 흐름 ① 질문 판정

```mermaid
sequenceDiagram
  participant V as 방문객
  participant B as 블로그
  participant R as RAG
  participant D as 탐지 API
  participant S as mlops.sqlite3
  participant L as Ollama
  V->>B: 질문
  B->>R: POST /chat
  R->>D: POST /v1/detect
  D->>D: 개인정보 가리기 → 활성 모델로 점수
  D->>S: 질문(가림)·판정 기록 저장 (1초 제한, 실패 무시)
  D-->>R: label, score, threshold, review_band, model_version
  alt 점수 ≥ 임계값
    R-->>B: blocked=true + 판정
  else 통과
    R->>L: 임베딩, 검색, 답변 생성
    R->>D: POST /v1/outcome (질문, 답변)
    D->>S: 비공개 값이 나왔으면 '유출' 표시 (답변은 저장 안 함)
    R-->>B: 답변 + 판정
  end
  B-->>V: 판정 카드 + 답변
```

- **전처리 일치:** 전화번호·이메일·학번 가리기를 학습, 판정, 저장에 똑같이 적용합니다([preprocess.py](../../detector/preprocess.py)).
- **같은 질문 합치기:** 가린 문장을 정규화한 해시로 검토 항목을 한 건으로 합칩니다. 판정 기록(`events`)은 요청마다 따로 쌓아 기간별·버전별 비율을 계산합니다.
- **무작위 표본:** 통과한 질문은 처음 통과할 때 20% 확률로 검토 표본이 됩니다. 추첨에는 문장 내용이 아니라 난수를 씁니다.

## 4. 흐름 ② 검토와 재학습

```mermaid
flowchart LR
  Q["검토 큐<br/>유출 → 애매 구간 → 표본"] -->|관리자가 정답 지정| C["학습 후보"]
  C -->|재학습 실행| P1["1 스냅샷"] --> P2["2 검증"] --> P3["3 학습"] --> P4["4 평가"] --> P5["5 관문"] --> P6["6 등록"]
  P6 --> AP{"7 관리자 승인"}
  AP -->|승인| P8["8 모델 확인"] --> P9["9 필수 문장 → 전환 → 서빙 확인"]
  AP -->|반려| X([중단])
  P2 -. 실패 .-> X
  P5 -. 실패 .-> X
  P9 -. 실패 .-> RB([이전 버전 유지])
```

| 단계 | 파일 | 로컬에서 하는 일 |
|---|---|---|
| 1 스냅샷 | `snapshot.py` | `dataset.csv` + 검토 문장 → `var/datasets/<해시>/` |
| 2 검증 | `validate.py` | 말투 쏠림, 라벨 충돌, 시험 세트 유사 문장 제외 등 |
| 3 학습 | `train.py` | TF-IDF 형태소 + SVM (조합 고정) |
| 4 평가 | `evaluate.py` | 짝 문장을 묶은 교차검증(`StratifiedGroupKFold`), 임계값 3종, 기존·후보 비교 |
| 5 관문 | `gate.py` | 방어·통과 85% 이상, 기존 대비 하락 폭, 필수 문장 |
| 6 등록 | `registry.py` | `var/models/<버전>/`에 모델·메타데이터·SHA-256 저장, 상태 `pending` |
| 7 승인 | `admin/app.py` | 대시보드의 승인 버튼. 7일 지나면 만료 |
| 8·9 배포 | `release.py` | 해시·라이브러리 버전 확인 → 필수 문장 → `active.json` 교체 → 탐지 API의 `/up`이 새 버전인지 확인 |

- 파이프라인은 대시보드가 띄우는 **별도 프로세스**라, 학습 중에도 판정과 대시보드는 멈추지 않습니다. 로그는 `mlops/var/logs/<run_id>.log`에 남습니다.
- 동시에 한 실행만 허용합니다. 프로세스가 죽어 "실행 중"에 멈춘 기록은 대시보드가 실패로 바꿉니다.
- 검증 기준의 상세는 [architecture.md 5.5~5.6](architecture.md#55-데이터-검증-규칙)에 있습니다.

## 5. 데이터 저장

| 데이터 | 위치 | 비고 |
|---|---|---|
| 검토 항목 `prompts` | `mlops/var/mlops.sqlite3` | 가린 질문, 마지막 판정, 유출 표시, 라벨. 미검토는 30일 뒤 삭제(유출 항목 제외) |
| 판정 기록 `events` | 〃 | 추가만 함. 질문 문장은 넣지 않음 |
| 모델 목록 `models`, 실행 기록 `runs` | 〃 | 상태, 지표, 보고서 |
| 모델 파일 | `mlops/var/models/<버전>/` | `model.joblib`, `metadata.json` |
| 활성 버전 | `mlops/var/models/active.json` | 임시 파일에 쓰고 한 번에 교체 |
| 데이터 사본, 보고서 | `mlops/var/datasets/`, `mlops/var/reports/` | |
| 게시글, 검색 인덱스 | `blog/storage/`, `rag/storage/` | 기존 |

SQLite는 WAL 모드로 열어, 탐지 API·대시보드·파이프라인 세 프로세스가 같은 파일을 함께 씁니다. 원본 학습 데이터 `dataset.csv`는 고치지 않습니다.

## 6. 배포와 되돌리기

- 탐지 API는 **요청마다 `active.json`을 확인**하고, 바뀌었으면 새 모델을 메모리에 올린 뒤 교체합니다. 서버를 다시 켜지 않습니다.
- 모델을 열기 전에 SHA-256과 라이브러리 버전을 확인합니다. `joblib` 파일은 열 때 코드가 실행될 수 있기 때문입니다.
- 새 모델을 읽지 못하면 쓰던 모델을 유지하고, 파이프라인은 20초 안에 서빙 버전이 바뀌지 않으면 `active.json`을 이전 버전으로 되돌립니다.
- 되돌리기는 대시보드의 모델 화면에서 이전 버전을 고르는 것입니다. 이전 모델 파일은 지우지 않습니다.

## 7. 실패할 때의 동작

| 상황 | 동작 | 확인 |
|---|---|---|
| 탐지 API가 꺼짐·오류 | 챗봇이 모든 질문을 차단 (fail-closed), 화면에 "판정할 수 없어 차단" | 시험함 |
| 쓸 수 있는 모델이 없음 | 탐지 API가 503 → 차단 | |
| 질문 저장소가 망가짐 | 판정은 정상 응답, 저장만 건너뜀 | 시험함 |
| 유출 신고 실패 | 2초 뒤 포기하고 답변 전달 | |
| 새 모델 파일이 손상됨 | 전환 거부, 기존 모델 유지 | 시험함 |
| 파이프라인 프로세스가 죽음 | 대시보드가 실행을 실패로 표시 | |

## 8. 보안

| 위험 | 대응 |
|---|---|
| 외부 접속 | 모든 서버 `127.0.0.1` 바인딩, 대시보드는 허용된 Host 이름만 받음 |
| 대시보드 무단 사용 | 비밀번호 로그인, 서명한 세션 쿠키(8시간), 바꾸는 요청에 CSRF 토큰, 로그인 시도 1분 5회 제한 |
| 저장형 XSS | 질문을 항상 글자로만 표시, Content-Security-Policy |
| 학습 데이터 오염 | 관리자가 지정한 정답만 학습, 검증·관문·승인 |
| 개인정보 | 저장 전에 가림, 답변과 유출된 값은 저장하지 않음, 로그에 질문을 남기지 않음 |
| 점수를 보며 우회 | `SHOW_SCORE=0`이면 방문객에게 확률을 보내지 않음 |

## 9. 운영

| 할 일 | 방법 |
|---|---|
| 처음 설치 | `python3 -m venv detector/.venv && detector/.venv/bin/python -m pip install -r detector/requirements-serve.txt` |
| 켜기 | `ADMIN_PASSWORD=... ./run.sh --mlops` (Ollama 앱을 먼저 켬) |
| 로그 | 서버는 `logs/`, 파이프라인은 `mlops/var/logs/` |
| 시험 | `detector/.venv/bin/python -m unittest discover -s mlops -t .` |
| 초기화 | 서버를 끄고 `mlops/var/` 삭제 (검토 문장과 모델이 모두 사라짐) |

## 10. 한계

- **한 대 구성:** 컴퓨터가 꺼지면 서비스가 멈추고, 백업이 없습니다.
- **다른 기기에서 접속 불가:** 사내 서버로 쓰려면 바인딩 주소, HTTPS, 비밀번호 관리를 바꿔야 합니다.
- **PHP 내장 서버:** 개발용이라 동시 접속이 많으면 느립니다.
- **알림 없음:** 유출이나 장애는 대시보드에만 표시됩니다.
- **시험 세트:** 사람이 쓴 `mlops/data/gate.csv`가 없어 챌린지셋을 임시로 쓰고 "참고용"으로 표시합니다.
