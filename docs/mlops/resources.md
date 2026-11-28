# 님다 MLOps 파이프라인 — 리소스

> 상태: **로컬 구현 완료, AWS는 정의만** (2026-11-29). AWS 리소스는 만들지 않았습니다. 설계 배경과 흐름은 [architecture.md](architecture.md)에 있습니다.
> 사양과 한도는 데모 규모를 가정한 **초기값**이며, 부하 측정 결과가 아닙니다.

## 1. 로컬 데모 리소스

### 1.1 컴퓨터와 소프트웨어

| 항목 | 필요 | 개발 컴퓨터 확인 결과 |
|---|---|---|
| 컴퓨터 | 메모리 8GB 이상 권장 | Apple Silicon (arm64), 8코어, 16GB |
| PHP | 블로그, RAG | 8.6.0 |
| Python | 탐지, 파이프라인, 대시보드 | 3.14.6. `detector/.venv`에 서빙 패키지 설치·실행 확인 |
| Ollama 모델 | `exaone3.5:2.4b`(1.6GB), `bge-m3`(1.2GB) | 설치됨 |
| 탐지 모델 파일 | `--filter`: `detector/models/baseline.joblib`, `--mlops`: `mlops/var/models/` | 처음 실행할 때 학습 |
| Docker | AWS용 이미지 빌드 확인에만 사용 | 설치됨 (빌드 확인은 안 함) |
| AWS 계정, CLI | **필요 없음** | — |

Python 패키지는 [requirements-serve.txt](../../detector/requirements-serve.txt)만 설치하면 됩니다(scikit-learn, pandas, kiwipiepy, FastAPI, uvicorn). 트랜스포머 실험을 할 때만 [requirements.txt](../../detector/requirements.txt)를 씁니다.

```bash
python3 -m venv detector/.venv && detector/.venv/bin/python -m pip install -r detector/requirements-serve.txt
```

### 1.2 프로세스와 포트

| 프로세스 | 포트 | 실행 | 비고 |
|---|---|---|---|
| 블로그 | 3000 | `run.sh` | 기존 |
| RAG | 3001 | `run.sh` | 기존 |
| 탐지 API | 8000 | `run.sh --filter` | 기존, 확장 |
| 관리 대시보드 | 4000 | `run.sh --mlops` (신규) | 127.0.0.1 전용 |
| 파이프라인 | — | 대시보드가 필요할 때 실행 | 신규 |
| Ollama | 11434 | 별도 실행 | 기존 |

### 1.3 저장 위치

| 데이터 | 위치 |
|---|---|
| 질문, 실행 기록, 모델 목록 | `mlops/var/mlops.sqlite3` |
| 데이터 스냅샷 | `mlops/var/datasets/<dataset_id>/` |
| 모델 버전 | `mlops/var/models/<version>/{model.joblib, metadata.json}` |
| 활성 버전 | `mlops/var/models/active.json` |
| 평가 보고서 | `mlops/var/reports/<run_id>/` |
| 파이프라인 로그 | `mlops/var/logs/<run_id>.log` |

### 1.4 환경변수 (신규)

| 이름 | 기본값 | 용도 |
|---|---|---|
| `MLOPS` | `0` (`--mlops`면 `1`) | 탐지 API가 레지스트리의 활성 모델을 사용 |
| `MLOPS_DIR` | `mlops/var` | 로컬 상태 위치 |
| `LOG_PROMPTS` | `0` (`--mlops`면 `1`) | 질문과 유출 표시 저장. 평가 스크립트를 돌릴 때는 `0` |
| `PROMPT_TTL_DAYS` | `30` | 미검토 질문 보관 기간 |
| `AUDIT_RATE` | `0.2` | 통과한 질문 중 무작위 검토 표본의 비율. 시연에서는 `1`로 올릴 수 있음 |
| `DETECTOR_OUTCOME_URL` | 없음 (비면 유출 신고 안 함) | RAG가 답변을 보내는 주소. 예: `http://127.0.0.1:8000/v1/outcome` |
| `SHOW_SCORE` | `1` | 방문객에게 확률 공개 |
| `ADMIN_PASSWORD` | 없음 (비어 있으면 대시보드를 켜지 않음) | 관리자 로그인 |
| `ADMIN_PORT` | `4000` | 대시보드 포트 |
| `GATE_SET` | `mlops/data/gate.csv` | 배포 관문 시험 세트 |
| `HOST` | `127.0.0.1` | 탐지 API와 대시보드의 바인딩 주소. 컨테이너에서는 `0.0.0.0` |
| `DETECTOR_UP_URL` | `run.sh`가 설정 | 대시보드와 파이프라인이 탐지 API 상태와 버전을 확인 |
| `ADMIN_ALLOWED_HOSTS` | `127.0.0.1,localhost` | 대시보드가 받는 Host 이름 |

## 2. AWS 리소스 (정의만, 생성하지 않음)

- 리전: `ap-northeast-2` (서울). CloudFront와 CloudFront용 WAF는 전역 리소스
- 이름 규칙: `nimda-demo-<역할>`
- 태그: `Project=nimda`, `Env=demo`
- CPU 구조: x86_64. 개발 컴퓨터가 arm64이므로 `--platform linux/amd64`로 빌드합니다.

### 2.1 Lambda 함수

| 함수 | 메모리 / 제한시간 (초기값) | 호출 방식 | 역할 |
|---|---|---|---|
| `web` | 1024MB / 150초 | CloudFront → Function URL | 블로그 + RAG |
| `detector` | 1024MB / 30초 | `web` → Function URL (`live` 별칭) | 판정, 질문 저장, 유출 판정 |
| `admin` | 512MB / 30초 | CloudFront → Function URL | 대시보드, 승인 |
| `pipeline-train` | 3008MB / 900초, 동시 실행 1 | Step Functions | 학습과 평가 |
| `pipeline-control` | 512MB / 120초 | Step Functions | 스냅샷, 검증, 관문, 등록, 배포, 확인 시험, 알림 |

모두 컨테이너 이미지로 배포하고 VPC에 연결하지 않습니다.

옮길 때 필요한 작업:

| 대상 | 작업 |
|---|---|
| `web` | Lambda Web Adapter를 넣어 PHP 서버를 그대로 실행. 한 컨테이너에서 블로그와 RAG를 함께 띄우고 RAG는 localhost로만 호출 |
| `web`의 데이터 | `blog.sqlite3`와 검색 인덱스 `rag.sqlite3`를 이미지 빌드 때 생성하고 읽기 전용으로 사용. 쓰기가 필요하면 시작할 때 `/tmp`로 복사. 글을 고치면 이미지를 다시 빌드 |
| 검색 인덱스 | 실행 때와 같은 임베딩 모델로 만들어야 하므로 LLM 결정(아키텍처 12절)이 먼저 |
| `web` → `detector` | Function URL의 IAM 인증에 맞춰 RAG의 PHP에 요청 서명(SigV4) 추가 |
| CloudFront → `web`, `admin` | OAC를 쓰면 POST 요청은 브라우저가 본문의 SHA-256을 [`x-amz-content-sha256` 헤더로 보내야 함](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-restricting-access-to-lambda.html). `chat.js`와 대시보드의 전송 코드에 추가하고, 대시보드는 HTML 폼 직접 전송 대신 `fetch` 사용 |
| `detector`, `pipeline-train` | 같은 이미지, 시작 명령만 다름. 모델은 시작할 때 S3에서 `/tmp`로 받아 해시 확인 |
| `admin` | Mangum으로 FastAPI 실행. 로그인은 앱이 Cognito 인증 코드 방식으로 처리하고 세션 쿠키 사용 (`Authorization` 헤더는 OAC가 사용) |

### 2.2 데이터

| 리소스 | 설정 |
|---|---|
| DynamoDB `nimda-demo-prompts` | 온디맨드. PK `prompt_id`, GSI `status` + `last_seen`, GSI `review_flag`(유출·표본) + `last_seen`, TTL `expires_at` |
| DynamoDB `nimda-demo-events` | 온디맨드. 판정 기록(추가만). PK `model_version`, SK 시각 + `request_id` |
| DynamoDB `nimda-demo-runs` | 온디맨드. PK `run_id`. 동시 실행 잠금 항목 포함 |
| S3 `nimda-demo-mlops-<계정ID>` | 버전 관리, 퍼블릭 액세스 차단, SSE-S3. 접두사 `datasets/`, `candidates/`, `models/`, `reports/` |
| ECR 저장소 | `web`, `detector`(서빙·학습 공용), `admin`, `pipeline-control` |
| SageMaker Model Package Group `nimda-detector` | 모델 버전 목록과 승인 상태(`PendingManualApproval` → `Approved` / `Rejected`)만 사용. 학습 작업과 엔드포인트는 만들지 않음 |
| Parameter Store (SecureString) | 대시보드 세션 서명 키, 필요하면 LLM 키 |

### 2.3 연결, 보안, 운영

| 리소스 | 설정 |
|---|---|
| CloudFront | 배포 1개. 기본 경로 → `web`, `/admin/*` → `admin`. HTTPS는 기본 도메인 사용 (자체 도메인은 선택) |
| AWS WAF | CloudFront에 연결. 속도 제한 규칙 1개, Amazon IP 평판 관리형 규칙 그룹 1개. 본문 내용을 검사하는 규칙은 보안 주제의 정상 질문을 막을 수 있어 넣지 않음 |
| 동시 실행 상한 | 공개 함수에 예약 동시성 설정 (비용 폭증 방지) |
| Cognito User Pool | 관리자만, 자가 가입 끔, MFA 켬 |
| Step Functions `nimda-demo-retrain` | Standard. 승인 단계는 `waitForTaskToken`, 제한 7일 |
| EventBridge Scheduler | 주 1회 실행 (선택, 기본 꺼짐) |
| CloudWatch | 로그 보관 14일, 사용자 지표 10개, 알람 5개 |
| SNS `nimda-demo-alerts` | 관리자 이메일 |

### 2.4 IAM 역할 (최소 권한)

| 역할 | 허용 | 주지 않는 것 |
|---|---|---|
| `web` | `detector` Function URL 호출([`lambda:InvokeFunctionUrl`, `lambda:InvokeFunction`](https://docs.aws.amazon.com/lambda/latest/dg/urls-auth.html)), LLM이 Bedrock이면 모델 호출 | 데이터 접근 전부 |
| `detector` | prompts `UpdateItem`, events `PutItem`, S3 `models/*` 읽기 | **S3 쓰기** |
| `admin` | prompts·runs 읽기/쓰기, events 읽기, `states:StartExecution`·`SendTaskSuccess`·`SendTaskFailure`, 모델 패키지 조회·상태 변경, S3 `reports/*` 읽기, 세션 키 읽기, 되돌리기용 `lambda:UpdateAlias`(`detector`만) | S3 `models/*` 쓰기 |
| `pipeline-train` | S3 `datasets/*`·`models/*` 읽기, `candidates/*`·`reports/*` 쓰기 | `models/*` 쓰기, DynamoDB, Lambda 변경 |
| `pipeline-control` | prompts·runs 읽기/쓰기, S3 읽기, `datasets/*`·`models/*` 쓰기, 모델 패키지 생성, `detector`의 설정 변경·버전 발행·호출·별칭 변경, SNS 발행 | IAM 변경, 다른 함수 변경 |
| `stepfunctions` | `pipeline-train`, `pipeline-control` 호출 | 그 밖의 호출 |

- 모든 함수 역할에는 자기 로그 쓰기 권한을 더합니다.
- CloudFront에는 `web`, `admin` Function URL 호출만 함수의 리소스 정책으로 허용합니다.
- 학습 결과는 `candidates/`에만 쓰이고, 승인된 모델만 `pipeline-control`이 `models/`로 복사합니다.

## 3. 비용 추정

서울 리전 온디맨드 정가 기준. 프리 티어, 세금, 데이터 전송, **LLM 비용은 제외**했습니다.

사용량 가정(월): 방문객 질문 1만 건, 화면 요청 2만 건, 관리자 요청 2천 건, 재학습 20회.

| 항목 | 계산 | 월 USD |
|---|---|---|
| Lambda `web` | 46,000 GB-초 (질문 1만 × 4초 + 화면 2만 × 0.3초, 1GB) | 0.77 |
| Lambda `detector` | 7,800 GB-초 (판정·유출 판정 3,800 + 콜드 스타트 가정 4,000) | 0.13 |
| Lambda `pipeline-train` | 20회 × 120초 × 약 3GB = 7,200 GB-초 | 0.12 |
| Lambda `admin`, `pipeline-control` | 약 700 GB-초 | 0.01 |
| Lambda 요청 | 약 5만 건 × $0.20/백만 | 0.01 |
| WAF | 웹 ACL $5 + 규칙 2개 × $1 + 요청 (CloudFront용 단가 미확인) | 7.03 |
| CloudWatch | 지표 10 × $0.30, 알람 5 × $0.10, 로그 1GB | 4.29 |
| ECR 4GB | $0.10/GB | 0.40 |
| S3 1GB, DynamoDB(쓰기 10만, 읽기 20만) | — | 0.13 |
| Step Functions | 월 240회 전이 | 0.01 |
| CloudFront | 이 사용량은 무료 구간으로 가정 (미확인) | 0.00 |
| **합계** | | **약 13** |

- 항상 켜 두는 서버가 없어, 요청이 없으면 Lambda 비용은 발생하지 않습니다. 남는 고정비는 대부분 WAF와 CloudWatch입니다.
- WAF를 빼면 월 약 $6입니다. 대신 속도 제한이 사라지므로 공개 함수의 동시 실행 상한은 유지해야 합니다.
- **발표 때만 20시간 쓰고 삭제하면** 1달러 미만으로 추정됩니다.
- 이전 설계(Fargate 3개 + ALB, 월 약 $105)보다 낮습니다.
- 프로비저닝된 동시성으로 콜드 스타트를 없애면 상시 비용이 추가됩니다. 이 표에는 없습니다.

### 요금의 근거와 확인 상태

| 구분 | 내용 |
|---|---|
| 확인함 | Lambda(x86), DynamoDB, S3, ECR, CloudWatch, Step Functions, WAF(서울 리전) 단가: AWS 공개 요금 목록(`pricing.us-east-1.amazonaws.com`)의 서울 리전 파일, 게시일 2026-11-23~27 |
| 확인 안 함 | CloudFront, CloudFront용 WAF, Model Registry, Cognito, SNS, EventBridge, Parameter Store 요금 |
| 가정 | 사용량, 함수별 실행 시간, 콜드 스타트 시간 |
| 실제 배포 전 확인 | AWS Pricing Calculator로 재계산, 선택한 LLM의 서울 리전 제공 여부, Lambda 컨테이너의 Python 3.14 + kiwipiepy 설치, 콜드 스타트와 학습 시간 실측, 계정의 Lambda 동시 실행 한도 |

## 4. 쓰지 않는 AWS 서비스

| 서비스 | 이유 |
|---|---|
| ECS Fargate, ALB | 방문자가 적어 항상 켜 두는 비용이 대부분이 됨 |
| SageMaker Training Job, 엔드포인트 | 작은 CPU 모델이라 Lambda로 학습과 판정이 가능 |
| SageMaker Pipelines | 승인 대기와 Lambda 배포까지 Step Functions 하나로 관리 |
| SageMaker Model Monitor | 2026-07-30부터 [신규 고객에게 제공 중단](https://docs.aws.amazon.com/sagemaker/latest/dg/model-monitor-availability-change.html) |
| App Runner | 2026-04-30부터 [신규 고객에게 제공 중단](https://docs.aws.amazon.com/apprunner/latest/dg/apprunner-availability-change.html) |
| API Gateway | Function URL + CloudFront로 충분 |
| SQS, Data Firehose | 데모 질문량에서는 탐지 함수가 직접 저장해도 충분. 양이 늘면 중간에 추가 |
| VPC, NAT Gateway, EKS | 필요 없음 |

## 5. `infra/aws/` 산출물

| 파일 | 내용 |
|---|---|
| `retrain.asl.json` | Step Functions 상태 머신 정의 |
| `iam/*.json` | 2.4의 역할별 정책 |
| `docker/detector.Dockerfile` | 탐지 API 이미지 (빌드 확인 전) |
| `README.md` | 로컬 구현과의 대응, 아직 없는 것 |
