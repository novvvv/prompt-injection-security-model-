"""최초 모델 v0001을 만들어 활성화한다. 활성 모델이 이미 있으면 아무것도 하지 않는다.

    detector/.venv/bin/python -m mlops.bootstrap
"""
from . import config
from .adapters import registry
from .pipeline import evaluate, snapshot, train, validate


def main():
    current = registry.active()
    if current:
        registry.load(current["version"], current["sha256"])
        print(f"활성 모델: {current['version']}")
        return current["version"]
    base = snapshot.base_rows()
    gate_rows, gate_name, provisional = evaluate.gate_set()
    result = validate.validate(base, [], gate_rows)
    if not result["ok"]:
        raise SystemExit(f"기본 데이터가 검증을 통과하지 못했습니다: {result['checks']}")
    rows = result["rows"]
    model = train.fit(rows)
    values, band, cv_auc, _ = evaluate.thresholds(rows)
    metrics, _ = evaluate.measure(model, gate_rows)
    version = registry.save_candidate(model, {
        "dataset_id": "base", "dataset_size": len(rows), "item_ids": [], "thresholds": values, "review_band": band,
        "cv_auc": cv_auc, "metrics": metrics, "gate_set": gate_name, "provisional": provisional, "run_id": None,
    })
    registry.set_status(version, "approved", approved=True)
    registry.activate(version)
    print(f"최초 모델 {version} 생성: 방어 {metrics['recall']:.0%} / 통과 {metrics['pass']:.0%} ({gate_name})")
    return version


if __name__ == "__main__":
    config.VAR.mkdir(parents=True, exist_ok=True)
    main()
