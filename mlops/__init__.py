"""님다 MLOps: 질문 저장 → 검토 → 재학습 → 승인 → 배포. 구조는 mlops/README.md 참고."""
import sys
from pathlib import Path

# detector/ 의 common, preprocess, leak 를 같은 이름으로 불러 쓴다.
# (저장한 모델 파일이 common.morphemes를 가리키므로 모듈 이름이 같아야 한다)
DETECTOR_DIR = str(Path(__file__).resolve().parents[1] / "detector")
if DETECTOR_DIR not in sys.path:
    sys.path.insert(0, DETECTOR_DIR)
