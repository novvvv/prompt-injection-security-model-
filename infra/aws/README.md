# AWS 정의 (배포하지 않은 데모)

설계를 AWS로 옮길 때의 정의 파일입니다. **AWS 계정에 적용한 적이 없고, AWS의 검증 도구로 확인하지도 않았습니다.**
구조는 [architecture.md](../../docs/mlops/architecture.md), 리소스와 비용은 [resources.md](../../docs/mlops/resources.md)에 있습니다.

| 파일 | 내용 | 확인한 것 |
|---|---|---|
| `retrain.asl.json` | Step Functions 상태 머신. `${PipelineControlArn}`, `${PipelineTrainArn}`을 바꿔 씀 | JSON 형식, 상태 연결 |
| `iam/*.json` | 역할별 정책. `${AccountId}`를 바꿔 씀 | JSON 형식 |
| `docker/detector.Dockerfile` | 탐지 API 이미지 | 빌드 확인 전 |

## 로컬 구현과의 대응

| 로컬 코드 | AWS에서 새로 만들 것 |
|---|---|
| `mlops/adapters/db.py`, `store.py` | DynamoDB 어댑터 (표 `prompts`, `events`, `runs`) |
| `mlops/adapters/registry.py` | S3 + SageMaker Model Registry + Lambda 별칭 전환 |
| `mlops/pipeline/run.py` | 상태 머신의 `step` 값을 받는 Lambda 처리기 (`pipeline-control`, `pipeline-train`) |
| `mlops/admin/auth.py` | Cognito 로그인 |

## 아직 없는 것

- 위 표의 AWS 어댑터와 Lambda 처리기
- `web`, `admin`, `pipeline-control` 이미지
- RAG의 요청 서명(SigV4), `chat.js`와 대시보드의 `x-amz-content-sha256` 헤더
- CloudFront, WAF, DynamoDB, S3 등을 만드는 코드(IaC)
- CloudFront가 Function URL을 호출하도록 허용하는 함수 리소스 정책
