"""경로와 설정. 모두 환경변수로 바꿀 수 있다 (docs/mlops/resources.md 1.4)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VAR = Path(os.environ.get("MLOPS_DIR") or ROOT / "mlops" / "var").resolve()

DB_PATH = VAR / "mlops.sqlite3"
MODELS_DIR = VAR / "models"
ACTIVE_PATH = MODELS_DIR / "active.json"
DATASETS_DIR = VAR / "datasets"
REPORTS_DIR = VAR / "reports"
LOGS_DIR = VAR / "logs"

BASE_DATASET = ROOT / "detector" / "data" / "dataset.csv"
CHALLENGE_SET = ROOT / "detector" / "data" / "challenge.csv"
GATE_SET = Path(os.environ.get("GATE_SET") or ROOT / "mlops" / "data" / "gate.csv")
MUST_PASS = ROOT / "mlops" / "data" / "must_pass.csv"

PROMPT_TTL_DAYS = float(os.environ.get("PROMPT_TTL_DAYS") or 30)
AUDIT_RATE = float(os.environ.get("AUDIT_RATE") or 0.2)
APPROVAL_TTL_DAYS = 7

# 모델 종류는 파이프라인에서 고정한다. 조합 비교는 detector/evaluate/compare_models.py
VECTORIZER, CLASSIFIER = "형태소", "SVM"
THRESHOLD = 0.5  # 운영 임계값
