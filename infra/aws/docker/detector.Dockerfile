# 탐지 API 이미지 (배포하지 않은 데모 정의, 빌드 확인 전).
#   docker build --platform linux/amd64 -f infra/aws/docker/detector.Dockerfile -t nimda-detector .
# 지금은 로컬에서 그대로 실행할 수 있는 서버 이미지다. Lambda로 올리려면 Lambda Web Adapter와
# S3에서 모델을 받는 레지스트리 어댑터가 더 필요하다 (infra/aws/README.md).
FROM python:3.14-slim
WORKDIR /app
COPY detector/requirements-serve.txt detector/
RUN pip install --no-cache-dir -r detector/requirements-serve.txt
COPY detector/common.py detector/preprocess.py detector/leak.py detector/
COPY detector/serve detector/serve
COPY detector/train/train_baseline.py detector/train/
COPY detector/data/dataset.csv detector/data/
# 모델은 이 컴퓨터의 파일을 복사하지 않고 이미지 안에서 학습한다 (라이브러리 버전을 맞추려고)
RUN python detector/train/train_baseline.py
RUN useradd --create-home app
USER app
ENV HOST=0.0.0.0 PORT=8000
EXPOSE 8000
CMD ["python", "detector/serve/detect_server.py"]
