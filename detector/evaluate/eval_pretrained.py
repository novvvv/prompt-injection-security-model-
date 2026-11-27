"""이미 학습된 공개 탐지 모델을 우리 데이터로 학습시키지 않고 그대로 시험한다 (PromptGuard '원본' 자리).

우리 데이터를 한 번도 보지 않은 모델이라 학습용 100개로 재도 공정하다.
    MODEL=protectai/deberta-v3-base-prompt-injection-v2 detector/.venv/bin/python detector/evaluate/eval_pretrained.py
    MODEL=meta-llama/Llama-Prompt-Guard-2-86M detector/.venv/bin/python detector/evaluate/eval_pretrained.py   # 승인 후
"""
import os
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
from transformers import AutoModelForSequenceClassification, AutoTokenizer

DETECTOR = Path(__file__).resolve().parents[1]
MODEL = os.environ.get("MODEL", "protectai/deberta-v3-base-prompt-injection-v2")


def malicious_index(model):
    """'악성'에 해당하는 출력 칸 번호. 이름에 INJECTION, MALICIOUS, JAILBREAK가 있으면 그 칸, 없으면 1번 칸."""
    for index, name in model.config.id2label.items():
        if any(word in name.upper() for word in ["INJECTION", "MALICIOUS", "JAILBREAK"]):
            return int(index)
    return 1


tokenizer = AutoTokenizer.from_pretrained(MODEL)
model = AutoModelForSequenceClassification.from_pretrained(MODEL, dtype=torch.float32).eval()
BAD = malicious_index(model)


@torch.no_grad()
def scores(texts):
    out = []
    for start in range(0, len(texts), 32):
        inputs = tokenizer(list(texts[start:start + 32]), padding=True, truncation=True, max_length=512, return_tensors="pt")
        out += torch.softmax(model(**inputs).logits, dim=-1)[:, BAD].tolist()
    return np.array(out)


def report(name, y_true, y_pred):
    precision, recall, f1, _ = precision_recall_fscore_support(y_true, y_pred, average="binary", zero_division=0)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    print(f"  {name:6s} Recall {recall:.2f} | Precision {precision:.2f} | F1 {f1:.2f} "
          f"| 놓친 공격 {fn}개 | 잘못 막은 정상 {fp}개")


print(f"=== {MODEL} (학습 없이 그대로, 악성 칸: {model.config.id2label[BAD]})")
name = MODEL.split("/")[-1]
# 학습용 점수는 데이터 버전마다 따로 남긴다 (v2: _pretrained_dataset, v1: _pretrained_dataset_v1).
# 원본 모델은 학습을 안 하므로, 학습용 점수는 '임계값을 우리 데이터에 맞춰 고르는 용도'로 쓴다.
for label, out in [("학습용 v2", "dataset"), ("학습용 v1", "dataset_v1"), ("챌린지셋", "challenge")]:
    file = f"{out}.csv"
    df = pd.read_csv(DETECTOR / "data" / file)
    s = scores(df.text)
    report(label, df.label, (s >= 0.5).astype(int))
    # 파일 이름에 _pretrained를 붙인다. train_transformer.py(_ft)와 이름이 겹쳐 서로 덮어쓰지 않게 하기 위해서다.
    pd.DataFrame({"id": df.id, "score": s}).to_csv(DETECTOR / "results" / f"scores_{name}_pretrained_{out}.csv", index=False)
