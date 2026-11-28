"""필터 v2를 학습해서 파일로 저장한다 (기존 train_baseline.py / baseline.joblib은 그대로 둔다).

필터 v2의 구성은 detector/filter_v2.py 참고 (사이트 모델 + 범용 모델, 문장부호 제거, 창 채점, 최댓값으로 합침).
구성은 실험 5c~5e에서 '학습용 v2 교차검증 + 공개 데이터 검증 조각' 점수만 보고 골랐다.
챌린지셋과 외부 시험셋(external_llm.csv)은 시험 전용이라 여기서 읽지 않는다.

임계값도 학습용 v2의 5-Fold 교차검증 점수(out-of-fold)로만 고르고 models/filter_v2.json에 함께 저장한다.

    detector/.venv/bin/python detector/train/train_filter_v2.py
"""
import json
import math
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import CV, DATA, MODELS  # noqa: E402
from filter_v2 import FilterV2  # noqa: E402

MODEL_PATH = MODELS / "filter_v2.joblib"
META_PATH = MODELS / "filter_v2.json"


def load_open():
    reg = pd.read_json(DATA / "open" / "registers.jsonl", lines=True)
    reg = reg[reg.lang != "English"]
    kg = pd.read_json(DATA / "open" / "koreanguardrail_benchmark.jsonl", lines=True)
    return reg.text.tolist() + kg.text.tolist(), reg.label.tolist() + (kg.label == "attack").astype(int).tolist()


def thr_recall95(y, s):   # 공격을 95% 이상 막는 값 중 가장 높은 값 (보안 우선)
    a = np.sort(s[y == 1])
    return float(a[len(a) - math.ceil(0.95 * len(a))])


def thr_fpr10(y, s):      # 정상 질문을 10% 이하로만 막는 값 중 가장 낮은 값 (오차단 제한)
    n = np.sort(s[y == 0])[::-1]
    return float(np.nextafter(n[math.floor(0.10 * len(n))], 1))


def main():
    train = pd.read_csv(DATA / "dataset.csv")
    open_text, open_label = load_open()
    y = train.label.values
    # 범용 모델은 우리 문장을 보지 않으므로 공개 데이터 전체로 한 번만 학습해 두고, 사이트 모델만 조각마다 다시 학습한다
    oof = np.zeros(len(train))
    base = FilterV2().fit(train.text, train.label, open_text, open_label)
    for tr, te in CV.split(train.text, train.label):
        f = FilterV2()
        f.generic = base.generic
        f.site.fit(train.text.iloc[tr].tolist(), train.label.iloc[tr].tolist())
        oof[te] = f.score(train.text.iloc[te])
    meta = {"model": "filter_v2 (사이트 모델 + 범용 모델, 최댓값)",
            "train": f"사이트: dataset.csv {len(train)}문장 / 범용: 공개 데이터 {len(open_text)}문장",
            "교차검증 AUC": float(roc_auc_score(y, oof)),
            "thresholds": {"기본값": 0.5, "보안 우선(교차검증 방어 ≥95%)": thr_recall95(y, oof),
                           "오차단 제한(교차검증 오차단 ≤10%)": thr_fpr10(y, oof)}}
    MODELS.mkdir(exist_ok=True)
    joblib.dump(base, MODEL_PATH)
    META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"저장: {MODEL_PATH}, {META_PATH}")


if __name__ == "__main__":
    main()
