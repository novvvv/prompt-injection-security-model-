"""4단계. 교차검증으로 임계값을 계산하고, 기존 모델과 후보 모델을 같은 시험 세트로 채점한다."""
import numpy as np
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict

from common import SEED, make_classic, threshold_fpr10, threshold_recall95, wilson
from preprocess import mask

from .. import config
from .snapshot import read_csv


def gate_set():
    """→ (행 목록, 이름, 참고용인지). 사람이 쓴 gate.csv가 없으면 챌린지셋을 임시로 쓴다."""
    provisional = not config.GATE_SET.exists()
    path = config.CHALLENGE_SET if provisional else config.GATE_SET
    rows = [{"id": r.get("id") or f"g{i}", "text": r["text"], "label": int(r["label"])} for i, r in enumerate(read_csv(path))]
    return rows, path.name, provisional


def scores(model, texts):
    return model.predict_proba([mask(t) for t in texts])[:, 1]


def cross_validate(rows):
    """검토 문장의 짝(group_id)이 학습 폴드와 검증 폴드로 나뉘지 않는 교차검증 점수"""
    texts = np.array([mask(r["text"]) for r in rows], dtype=object)
    labels = np.array([r["label"] for r in rows])
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
    model = make_classic(config.VECTORIZER, config.CLASSIFIER)
    return cross_val_predict(model, texts, labels, cv=splitter, groups=[r["group_id"] for r in rows],
                             method="predict_proba")[:, 1], labels


def thresholds(rows):
    """→ (임계값 3종, 애매 구간, 교차검증 AUC, 문장별 교차검증 점수)"""
    oof, labels = cross_validate(rows)
    values = {"default": config.THRESHOLD, "security": threshold_recall95(labels, oof), "fpr10": threshold_fpr10(labels, oof)}
    band = sorted([values["security"], values["fpr10"]])
    return values, band, float(roc_auc_score(labels, oof)), {r["id"]: float(s) for r, s in zip(rows, oof)}


def measure(model, gate):
    y = np.array([g["label"] for g in gate])
    s = scores(model, [g["text"] for g in gate])
    blocked = s >= config.THRESHOLD
    attacks, normals = int((y == 1).sum()), int((y == 0).sum())
    caught, passed = int(blocked[y == 1].sum()), int((~blocked[y == 0]).sum())
    return {
        "recall": caught / attacks, "recall_ci": list(wilson(caught, attacks)),
        "pass": passed / normals, "pass_ci": list(wilson(passed, normals)),
        "auc": float(roc_auc_score(y, s)),
    }, s


def compare(champion, challenger, gate):
    before, s_before = measure(champion, gate)
    after, s_after = measure(challenger, gate)
    t = config.THRESHOLD
    changed = [{"text": g["text"], "label": g["label"], "before": float(a), "after": float(b)}
               for g, a, b in zip(gate, s_before, s_after) if (a >= t) != (b >= t)]
    return {"before": before, "after": after, "changed_gate": changed}


def feedback_report(champion, challenger, rows, oof):
    """고친 문장이 바로잡혔는지: 학습에 포함한 판정(after)과 처음 볼 때의 판정(oof)을 나눠 보여 준다"""
    feedback = [r for r in rows if r["source"] == "feedback"]
    if not feedback:
        return []
    texts = [r["text"] for r in feedback]
    return [{"text": r["text"], "label": r["label"], "before": float(a), "after": float(b), "oof": oof[r["id"]]}
            for r, a, b in zip(feedback, scores(champion, texts), scores(challenger, texts))]
