"""저장하는 곳을 감추는 층. 지금 구현은 로컬(SQLite와 폴더)뿐이다.

AWS로 옮길 때 바꾸는 곳이 여기다: store → DynamoDB, registry → S3 + Model Registry + Lambda 별칭,
runs → DynamoDB + Step Functions. 대응표는 docs/mlops/architecture.md 3.3.
"""
