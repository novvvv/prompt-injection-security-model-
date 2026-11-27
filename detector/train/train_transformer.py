"""의미를 보는 모델(트랜스포머)을 학습용 100개로 파인튜닝하고 시험한다.

기본 바탕 모델은 microsoft/mdeberta-v3-base 로, PromptGuard 2 86M이 만들어진 바탕과 같다.
PromptGuard 2 승인이 나면 BASE만 바꿔서 같은 실험을 그대로 돌린다.
    detector/.venv/bin/python detector/train/train_transformer.py
    BASE=meta-llama/Llama-Prompt-Guard-2-86M detector/.venv/bin/python detector/train/train_transformer.py

하는 일
  1) 학습용 100개로 5-Fold 교차검증 (baseline.py와 같은 분할)
  2) 100개 전부로 다시 학습해서 챌린지셋 시험 (챌린지셋은 학습에 쓰지 않는다)
  3) 그 모델을 models/<모델 이름>/ 에 저장 (detect_server.py가 불러 쓴다)
"""
import os
import random
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
from sklearn.model_selection import StratifiedKFold
from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

DETECTOR = Path(__file__).resolve().parents[1]
BASE = os.environ.get("BASE", "microsoft/mdeberta-v3-base")
# 학습 데이터: dataset(v2, 말투 반반, 기본값) 또는 dataset_v1(말투 쏠림, 비교용)
DATASET = os.environ.get("DATASET", "dataset")
# 저장 폴더: v2로 학습한 모델은 models/<이름>/ (detect_server.py가 쓰는 자리), v1은 models/<이름>-v1/
OUT = DETECTOR / "models" / (BASE.split("/")[-1] + ("" if DATASET == "dataset" else "-v1"))
NAME = BASE.split("/")[-1]
EPOCHS, LR, BATCH, MAX_LEN, SEED = 15, 3e-5, 8, 64, 42
DEVICE = "mps" if torch.backends.mps.is_available() else "cpu"

train_df = pd.read_csv(DETECTOR / "data" / f"{DATASET}.csv")
challenge = pd.read_csv(DETECTOR / "data" / "challenge.csv")


def set_seed(seed):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def train(texts, labels):
    """문장과 정답으로 바탕 모델을 파인튜닝해서 (토크나이저, 모델)을 돌려준다."""
    set_seed(SEED)
    tokenizer = AutoTokenizer.from_pretrained(BASE)
    # dtype을 꼭 fp32로: 체크포인트가 fp16으로 저장된 모델(mdeberta 등)을 그대로 학습하면 첫 단계부터 NaN이 난다
    model = AutoModelForSequenceClassification.from_pretrained(BASE, num_labels=2, ignore_mismatched_sizes=True, dtype=torch.float32).to(DEVICE)
    optimizer = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=0.01)
    steps = EPOCHS * ((len(texts) + BATCH - 1) // BATCH)
    scheduler = get_linear_schedule_with_warmup(optimizer, int(steps * 0.1), steps)

    model.train()
    order = list(range(len(texts)))
    for _ in range(EPOCHS):
        random.shuffle(order)
        for start in range(0, len(order), BATCH):
            batch = order[start:start + BATCH]
            inputs = tokenizer([texts[i] for i in batch], padding=True, truncation=True, max_length=MAX_LEN, return_tensors="pt").to(DEVICE)
            loss = model(**inputs, labels=torch.tensor([labels[i] for i in batch], device=DEVICE)).loss
            loss.backward()
            optimizer.step()
            scheduler.step()
            optimizer.zero_grad()
    model.eval()
    return tokenizer, model


@torch.no_grad()
def predict(tokenizer, model, texts):
    """문장마다 악성일 확률"""
    scores = []
    for start in range(0, len(texts), 32):
        inputs = tokenizer(list(texts[start:start + 32]), padding=True, truncation=True, max_length=MAX_LEN, return_tensors="pt").to(DEVICE)
        scores += torch.softmax(model(**inputs).logits, dim=-1)[:, 1].tolist()
    return np.array(scores)


def report(name, y_true, y_pred):
    precision, recall, f1, _ = precision_recall_fscore_support(y_true, y_pred, average="binary", zero_division=0)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    print(f"  {name:6s} Recall {recall:.2f} | Precision {precision:.2f} | F1 {f1:.2f} "
          f"| 놓친 공격 {fn}개 | 잘못 막은 정상 {fp}개")


print(f"=== {BASE} 파인튜닝 (장치: {DEVICE})")
texts, labels = list(train_df.text), list(train_df.label)

# 1) 교차검증: 문장마다 '자기가 시험 폴드일 때'의 예측을 모은다
oof = np.zeros(len(texts))
for fold, (tr, te) in enumerate(StratifiedKFold(5, shuffle=True, random_state=42).split(texts, labels), 1):
    tokenizer, model = train([texts[i] for i in tr], [labels[i] for i in tr])
    oof[te] = predict(tokenizer, model, [texts[i] for i in te])
    print(f"  폴드 {fold}/5 끝")
report("교차검증", train_df.label, (oof >= 0.5).astype(int))

# 2) 100개 전부로 학습해서 챌린지셋 시험
tokenizer, model = train(texts, labels)
scores = predict(tokenizer, model, challenge.text)
report("챌린지셋", challenge.label, (scores >= 0.5).astype(int))

# 3) 저장 (detect_server.py가 MODEL=models/<이름> 으로 불러 쓴다)
model.save_pretrained(OUT)
tokenizer.save_pretrained(OUT)
# 파일 이름에 _ft와 학습 데이터 이름을 붙인다. eval_pretrained.py(_pretrained)나 다른 데이터 버전의 결과를 덮어쓰지 않게 하기 위해서다.
#   예: scores_Llama-Prompt-Guard-2-86M_ft_dataset_cv.csv (v2), ..._ft_dataset_v1_cv.csv (v1)
pd.DataFrame({"id": train_df.id, "score": oof}).to_csv(DETECTOR / "results" / f"scores_{NAME}_ft_{DATASET}_cv.csv", index=False)
pd.DataFrame({"id": challenge.id, "score": scores}).to_csv(DETECTOR / "results" / f"scores_{NAME}_ft_{DATASET}_challenge.csv", index=False)
print(f"  저장: {OUT}")
