"""파이프라인 실행. 대시보드가 별도 프로세스로 부른다.

    python -m mlops.pipeline.run <run_id>            # 1~6단계. 통과하면 승인 대기에서 멈춘다
    python -m mlops.pipeline.run <run_id> --deploy   # 승인 뒤 8~9단계
"""
import json
import sys
import traceback

from .. import config
from ..adapters import registry, runs
from . import evaluate, gate, release, snapshot, train, validate


class Stop(Exception):
    pass


class Progress:
    def __init__(self, run_id, notes=None):
        self.run_id, self.notes = run_id, dict(notes or {})

    def at(self, stage):
        runs.update(self.run_id, stage=stage)

    def note(self, stage, text, **detail):
        self.notes[str(stage)] = text
        runs.update(self.run_id, detail={"notes": self.notes, **detail})


def build(progress):
    run_id = progress.run_id
    progress.at(0)
    active = registry.active()
    if not active:
        raise Stop("활성 모델이 없습니다. 먼저 python -m mlops.bootstrap 을 실행하세요")
    dataset_id, base, feedback = snapshot.take()
    progress.note(0, f"기본 {len(base)}개 + 검토한 문장 {len(feedback)}개 · {dataset_id}", champion=active["version"], dataset_id=dataset_id)

    progress.at(1)
    gate_rows, gate_name, provisional = evaluate.gate_set()
    result = validate.validate(base, feedback, gate_rows)
    progress.note(1, "검증 완료", validation=result["checks"], excluded=result["excluded"])
    failed = [f"{c['name']}: {c['value']}" for c in result["checks"] if not c["ok"] and not c["warn_only"]]
    if failed:
        raise Stop(", ".join(failed))
    rows = result["rows"]
    snapshot.write_csv(config.DATASETS_DIR / dataset_id / "train.csv", rows)

    progress.at(2)
    model = train.fit(rows)
    progress.note(2, f"학습 데이터 {len(rows)}개 · TF-IDF {config.VECTORIZER} + {config.CLASSIFIER}")

    progress.at(3)
    champion = registry.load(active["version"], active["sha256"])[0]
    values, band, cv_auc, oof = evaluate.thresholds(rows)
    report = evaluate.compare(champion, model, gate_rows)
    report.update(
        thresholds=values, review_band=band, cv_auc=cv_auc, gate_set=gate_name, provisional=provisional,
        gate_size=len(gate_rows), feedback=evaluate.feedback_report(champion, model, rows, oof),
    )
    progress.note(3, f"시험 세트 {gate_name} {len(gate_rows)}문장" + (" (참고용)" if provisional else ""), report=report)
    folder = config.REPORTS_DIR / run_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    progress.at(4)
    reasons = gate.judge(report["before"], report["after"], gate.must_pass_failures(model))
    if reasons:
        raise Stop(", ".join(reasons))
    progress.note(4, "퇴보 없음")

    progress.at(5)
    version = registry.save_candidate(model, {
        "dataset_id": dataset_id, "dataset_size": len(rows), "item_ids": result["included_ids"],
        "thresholds": values, "review_band": band, "cv_auc": cv_auc,
        "metrics": report["after"], "gate_set": gate_name, "provisional": provisional, "run_id": run_id,
    })
    progress.note(5, f"{version} 승인 대기", candidate=version)
    runs.update(run_id, stage=6, status="waiting_approval")


def deploy(progress):
    version = runs.get(progress.run_id)["detail"]["candidate"]
    progress.at(7)
    model = release.prepare(version)
    progress.note(7, f"{version} 모델 확인 (해시, 라이브러리 버전)")
    progress.at(8)
    previous, message = release.switch(version, model)
    progress.note(8, message, previous=previous)
    runs.update(progress.run_id, stage=9, status="deployed")


def main(argv):
    run_id, deploying = argv[0], "--deploy" in argv
    progress = Progress(run_id, runs.get(run_id)["detail"].get("notes"))
    try:
        (deploy if deploying else build)(progress)
    except Exception as error:
        if not isinstance(error, (Stop, release.DeployError)):
            traceback.print_exc()
        if deploying:  # 배포에 실패한 후보는 다시 전환하지 못하게 한다
            candidate = runs.get(run_id)["detail"].get("candidate")
            if candidate and (registry.active() or {}).get("version") != candidate:
                registry.set_status(candidate, "rejected")
        runs.update(run_id, status="deploy_failed" if deploying else "failed",
                    reason=str(error) if isinstance(error, (Stop, release.DeployError)) else f"{type(error).__name__}: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
