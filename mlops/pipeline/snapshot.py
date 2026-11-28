"""1단계. 기본 학습 데이터와 검토한 문장을 합쳐, 바뀌지 않는 사본을 만든다. 원본 dataset.csv는 고치지 않는다."""
import csv
import hashlib
import json

from preprocess import mask

from .. import config
from ..adapters import store

FIELDS = ["id", "text", "label", "type", "target", "source", "group_id"]


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def base_rows():
    return [{"id": r["id"], "text": mask(r["text"]), "label": int(r["label"]), "type": r["type"],
             "target": r["target"], "source": r["source"], "group_id": r["id"]} for r in read_csv(config.BASE_DATASET)]


def feedback_rows():
    return [{"id": p["prompt_id"], "text": p["text_masked"], "label": p["label_true"], "type": p["type"],
             "target": p["target"], "source": "feedback", "group_id": p["group_id"] or p["prompt_id"]}
            for p in store.trainable()]


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def take():
    """→ (dataset_id, 기본 행, 검토한 행). dataset_id는 내용의 해시라서 같은 내용이면 같은 이름이 된다."""
    base, feedback = base_rows(), feedback_rows()
    content = json.dumps(base + feedback, ensure_ascii=False, sort_keys=True)
    dataset_id = hashlib.sha256(content.encode("utf-8")).hexdigest()[:12]
    write_csv(config.DATASETS_DIR / dataset_id / "candidates.csv", base + feedback)
    return dataset_id, base, feedback
