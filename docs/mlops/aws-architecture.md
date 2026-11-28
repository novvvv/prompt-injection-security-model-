# 님다 MLOps — AWS 이전 아키텍처

> 상태: **설계와 정의 파일만, 배포하지 않음** (2026-11-29). AWS 계정에 적용한 적이 없고, 비용은 추정입니다.
> 지금 동작하는 구조는 [onprem-architecture.md](onprem-architecture.md), 리소스 사양과 비용 계산은 [resources.md](resources.md), 정의 파일은 [infra/aws/](../../infra/aws/README.md)에 있습니다.

## 1. 목표

온프레미스 구현의 흐름(판정 → 저장 → 검토 → 재학습 → 승인 → 배포)을 그대로 두고, 실행하는 곳만 AWS 관리형 서비스로 바꿉니다.

| 목표 | 방법 |
|---|---|
| 외부에서 접속 | CloudFront + WAF로 공개, 관리자는 Cognito 로그인 |
| 상시 비용 최소화 | 서버를 띄워 두지 않는 Lambda 중심 구성 |
| 코드 변경 최소화 | 로컬의 `mlops/adapters/`만 AWS 서비스용으로 교체 |

## 2. 구성도

리전은 서울(`ap-northeast-2`)입니다. VPC, 로드 밸런서, NAT Gateway를 두지 않습니다.

```mermaid
flowchart TB
  V([방문객]) --> CF["CloudFront + AWS WAF"]
  A([관리자]) --> CF
  CF -->|OAC| WEB["Lambda web<br/>블로그 + RAG"]
  CF -->|OAC| ADM["Lambda admin<br/>관리 대시보드"]
  ADM --> COG["Cognito"]
  WEB -->|"Function URL (IAM 서명)"| DET["Lambda detector<br/>live 별칭"]
  WEB --> LLM["답변 LLM<br/>(Bedrock 등, 미정)"]
  DET --> DDB[("DynamoDB<br/>prompts · events · runs")]
  ADM <--> DDB
  ADM -->|StartExecution · 승인| SFN["Step Functions<br/>nimda-demo-retrain"]
  SFN --> CTL["Lambda pipeline-control"]
  SFN --> TRN["Lambda pipeline-train"]
  CTL --> S3[("S3<br/>datasets · candidates · models · reports")]
  TRN <--> S3
  CTL --> REG["SageMaker Model Registry"]
  CTL -->|버전 발행 · 별칭 전환| DET
  DET --> S3
  DET --> CW["CloudWatch"] --> SNS["SNS 알림"]
```

## 3. 온프레미스 → AWS 대응

| 역할 | 온프레미스 (지금) | AWS | 바꿀 코드 |
|---|---|---|---|
| 블로그 + RAG | PHP 내장 서버 2개 | Lambda `web` (컨테이너, Lambda Web Adapter) | 이미지, SigV4 서명 |
| 탐지 API | uvicorn :8000 | Lambda `detector` + `live` 별칭 | Lambda 진입점 |
| 대시보드 | uvicorn :4000 | Lambda `admin` | 로그인을 Cognito로 |
| 질문·판정 기록 | SQLite `prompts`, `events` | DynamoDB 표 2개 | `adapters/store.py` |
| 실행 기록 | SQLite `runs` | DynamoDB `runs` | `adapters/runs.py` |
| 모델·데이터 파일 | `mlops/var/` 폴더 | S3 (버전 관리) | `adapters/registry.py` |
| 모델 승인 상태 | SQLite `models` | SageMaker Model Registry | 〃 |
| 활성 모델 지정 | `active.json` 교체 | 탐지 함수 버전 발행 + `live` 별칭 이동 | 〃 |
| 파이프라인 실행 | 대시보드가 띄우는 프로세스 | Step Functions | `pipeline/run.py` → Lambda 처리기 |
| 승인 대기 | `runs` 상태 | `waitForTaskToken` (최대 7일) | `admin/app.py` |
| 답변 LLM | Ollama | Bedrock 등 | 검색 인덱스 재생성 필요 |
| 알림 | 대시보드 표시 | CloudWatch 알람 → SNS | 신규 |

`pipeline/`의 단계 함수(snapshot, validate, train, evaluate, gate)는 그대로 재사용합니다. 바뀌는 것은 저장하는 곳과 실행을 이어 주는 방식입니다.

## 4. 요청 흐름

온프레미스와 순서가 같고, 호출 방식만 다릅니다.

1. 방문객 → CloudFront → `web`. POST 요청은 브라우저가 본문 SHA-256을 `x-amz-content-sha256` 헤더로 보냅니다(CloudFront OAC 요구 사항).
2. `web` → `detector`의 Function URL. RAG의 PHP가 IAM 서명(SigV4)을 붙입니다.
3. `detector`가 DynamoDB에 질문과 판정 기록을 쓴 뒤 응답합니다. Lambda는 응답 뒤의 작업을 보장하지 않으므로 저장을 응답 전에 합니다.
4. 통과하면 `web`이 LLM으로 답을 만들고 `detector`의 `/v1/outcome`으로 유출을 신고합니다.

## 5. 재학습: Step Functions

정의 파일: [retrain.asl.json](../../infra/aws/retrain.asl.json)

```mermaid
stateDiagram-v2
  [*] --> Snapshot
  Snapshot --> Validate
  Validate --> IsDataValid
  IsDataValid --> TrainAndEvaluate: ok
  IsDataValid --> MarkFailed: 위반
  TrainAndEvaluate --> Gate
  Gate --> PassedGate
  PassedGate --> Register: 통과
  PassedGate --> MarkFailed: 퇴보
  Register --> WaitForApproval
  WaitForApproval --> PrepareDeploy: 승인
  WaitForApproval --> MarkRejected: 반려 · 7일 초과
  PrepareDeploy --> SmokeTest
  SmokeTest --> PassedSmokeTest
  PassedSmokeTest --> SwitchAlias: 통과
  PassedSmokeTest --> MarkDeployFailed: 실패
  SwitchAlias --> [*]
  MarkRejected --> [*]
  MarkFailed --> [*]
  MarkDeployFailed --> [*]
```

| 상태 | 실행하는 곳 | 온프레미스 대응 |
|---|---|---|
| Snapshot, Validate, Gate, Register | `pipeline-control` | `snapshot.py`, `validate.py`, `gate.py`, `registry.save_candidate` |
| TrainAndEvaluate | `pipeline-train` (최대 15분) | `train.py`, `evaluate.py` |
| WaitForApproval | 작업 토큰으로 대기. 대시보드가 `SendTaskSuccess/Failure` | 승인 버튼 |
| PrepareDeploy | 새 모델을 읽는 탐지 함수 버전 발행 (아직 요청을 받지 않음) | `release.prepare` |
| SmokeTest | 새 버전을 직접 호출해 필수 문장 확인 | `must_pass_failures` |
| SwitchAlias | `live` 별칭을 새 버전으로 이동 | `registry.activate` |

모든 Lambda 호출에는 일시적 오류 재시도(3회)와 실패 시 기록 상태가 붙어 있습니다.

## 6. 배포와 되돌리기

- 배포는 **별칭 이동**입니다. `web`은 항상 `detector:live`를 부르므로, 별칭을 옮기면 다음 요청부터 새 모델이 적용됩니다.
- 확인 시험은 별칭을 옮기기 전에 새 버전을 직접 호출해서 합니다. 실패하면 별칭을 건드리지 않습니다.
- 되돌리기는 대시보드에서 별칭을 이전 버전으로 옮기는 것입니다(`admin` 역할에 `lambda:UpdateAlias` 허용).
- 학습 결과는 S3 `candidates/`에만 쓰이고, 승인된 모델만 `pipeline-control`이 `models/`로 복사합니다.

## 7. 보안과 권한

정의 파일: [infra/aws/iam/](../../infra/aws/iam/)

| 역할 | 핵심 권한 | 주지 않는 것 |
|---|---|---|
| `web` | `detector:live` 호출 | 데이터 접근 전부 |
| `detector` | prompts 갱신, events 추가, S3 `models/*` 읽기 | S3 쓰기 |
| `admin` | 검토 데이터, 파이프라인 시작·승인, 별칭 되돌리기 | S3 `models/*` 쓰기 |
| `pipeline-train` | 데이터 읽기, `candidates/`·`reports/` 쓰기 | `models/*` 쓰기, DynamoDB |
| `pipeline-control` | 데이터·모델 쓰기, 레지스트리 등록, 탐지 함수 배포 | IAM 변경 |
| `stepfunctions` | 파이프라인 함수 호출 | 그 밖의 호출 |

- WAF: 속도 제한, IP 평판 규칙. 본문을 검사하는 규칙은 보안 주제의 정상 질문을 막을 수 있어 넣지 않습니다.
- 공개 함수에 예약 동시성을 걸어 요청 폭주에 따른 비용 폭증을 막습니다.

## 8. 비용 (추정)

서울 리전 정가, 월 질문 1만 건과 재학습 20회를 가정했습니다. LLM 비용은 제외입니다.

| 구성 | 월 USD |
|---|---|
| Lambda 5개 (실행 + 요청) | 약 1 |
| WAF | 약 7 |
| CloudWatch | 약 4 |
| ECR, S3, DynamoDB, Step Functions | 약 1 |
| **합계** | **약 13** |

요청이 없으면 Lambda 비용은 0이고, 고정비는 대부분 WAF와 CloudWatch입니다. 계산 근거와 확인하지 못한 항목은 [resources.md 3절](resources.md#3-비용-추정)에 있습니다.

## 9. 이전 순서

| 단계 | 할 일 | 위험 |
|---|---|---|
| 1 | 답변 LLM 결정, 그 임베딩 모델로 검색 인덱스 재생성 | **가장 큼.** Ollama를 Lambda에서 쓸 수 없음 |
| 2 | DynamoDB·S3 어댑터 작성, 로컬에서 같은 시험 통과 | 낮음 |
| 3 | `detector` 이미지 빌드, Lambda 콜드 스타트 측정 | 형태소 분석기 초기화 시간 |
| 4 | `pipeline-control`, `pipeline-train` 처리기와 상태 머신 배포 | 낮음 |
| 5 | `web`, `admin` 이미지, SigV4 서명, 본문 해시 헤더 | 서명 오류는 원인 찾기가 어려움 |
| 6 | CloudFront, WAF, Cognito 연결, 리소스 정책 | 설정 항목이 많음 |

## 10. 아직 없는 것

[infra/aws/README.md](../../infra/aws/README.md)에 정리했습니다. 요약하면 AWS 어댑터, Lambda 처리기, `web`·`admin`·`pipeline-control` 이미지, 요청 서명 코드, 인프라 생성 코드(IaC)가 없습니다. 정의 파일은 JSON 형식과 상태 연결만 확인했고, 탐지 이미지는 빌드해 보지 않았습니다.

## 11. 쓰지 않는 서비스

| 서비스 | 이유 |
|---|---|
| ECS Fargate, ALB | 방문자가 적어 상시 비용이 대부분이 됨 (이전 설계 월 약 $105) |
| SageMaker 학습 작업·엔드포인트 | 작은 CPU 모델이라 Lambda로 충분 |
| SageMaker Model Monitor | 2026-07-30부터 신규 고객에게 제공 중단 |
| App Runner | 2026-04-30부터 신규 고객에게 제공 중단 |
| VPC, NAT Gateway | 필요 없음 |

데이터가 크게 늘거나 트랜스포머를 재학습하게 되면, 학습 단계만 SageMaker 학습 작업으로 옮깁니다.
