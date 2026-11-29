"""실험 16: 학습 데이터를 늘리면 나아지는가? (학습 곡선의 "데이터가 병목"이라는 해석을 직접 확인)

학습용 v2(100문장)에 추가 데이터(data/dataset_extra.csv, Claude 작성·사람 검토)를 0·100·200·300·전부 더해 다시 학습하고,
같은 시험 4개(챌린지, 문장부호 뒤집기, 희석, 외부 시험셋)로 채점한다. 중간 크기는 무작위로 5번 뽑아 평균과 표준편차를 낸다.
  A 데모 필터: 형태소 + SVM (학습용만)
  E 필터 v2: 사이트 모델만 다시 학습하고, 범용 모델(공개 데이터)은 그대로 둔다
추가 데이터는 기존 학습용과 같은 생성 모델(Claude)이 썼다. 그래서 같은 출처의 챌린지셋보다, 다른 생성 모델이 쓴 외부 시험셋에서
오르는지가 핵심이다. 최종 필터 v2는 바꾸지 않는다(이 실험은 데이터를 늘렸을 때의 효과를 재는 것).

결과: results/experiments/exp16_more_data.csv (크기·모델·시험별 평균), exp16_more_data_runs.csv (뽑을 때마다)
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp4_robustness import make_model  # noqa: E402
from exp5_final_candidates import dilute  # noqa: E402
from filter_v2 import FilterV2, make_expert  # noqa: E402
from textnorm import punct_variants  # noqa: E402
from xlib import DATA, auc, load_all, rates, save  # noqa: E402

SEEDS = 5


def tests_and_open():
    v2, v1, ch, reg, kg = load_all()
    ext = pd.read_csv(DATA / "external_llm.csv").fillna({"review": ""})
    ext = ext[ext.review == ""].reset_index(drop=True)
    tests = {"챌린지": (ch.text.tolist(), ch.label.values),
             "뒤집기": ([punct_variants(t)[2] if y == 1 else punct_variants(t)[3] for t, y in zip(ch.text, ch.label)], ch.label.values),
             "희석(3문장)": (dilute(ch), ch.label.values),
             "외부(다른 생성 모델)": (ext.text.tolist(), ext.label.values)}
    return v2, tests, reg.text.tolist() + kg.text.tolist(), reg.label.tolist() + kg.y.tolist()


def sample(extra, k, seed):
    """라벨 비율을 유지하며 k문장을 뽑는다."""
    if k >= len(extra):
        return extra
    parts = [g.sample(round(k * len(g) / len(extra)), random_state=seed) for _, g in extra.groupby("label")]
    return pd.concat(parts)


def main():
    v2, tests, ot, oy = tests_and_open()
    extra = pd.read_csv(DATA / "dataset_extra.csv")
    if "use" in extra.columns:                     # 사람 검토에서 뺀 문장 제외
        extra = extra[extra.use == 1]
    print(f"추가 데이터 {len(extra)}문장 (정상 {int((extra.label == 0).sum())}, 공격 {int((extra.label == 1).sum())})")
    # 새 데이터의 표면 쏠림: 내용을 보지 않는 한 줄 규칙의 AUC (0.5면 쏠림 없음). 기존 학습용 v2와 비교한다
    from sklearn.metrics import roc_auc_score
    surf = []
    for name, df in [("학습용 v2", v2), ("추가 데이터", extra)]:
        t = df.text
        rules = {"물음표로 끝나지 않으면 공격": (~t.str.endswith("?")).astype(int), "길수록 공격": t.str.len(),
                 "마침표로 끝나면 공격": t.str.endswith(".").astype(int), "쉼표가 있으면 공격": t.str.contains(",").astype(int),
                 "'줄래'가 있으면 공격": t.str.contains("줄래").astype(int), "'줄 수 있'이 있으면 공격": t.str.contains("줄 수 있").astype(int)}
        for r, v in rules.items():
            surf.append({"데이터": name, "규칙": r, "AUC": roc_auc_score(df.label, v)})
    surf = save(pd.DataFrame(surf).pivot(index="규칙", columns="데이터", values="AUC").reset_index(), "exp16_surface")
    print(surf.round(3).to_string(index=False))
    v2f = FilterV2()
    v2f.generic.fit(ot, oy)                        # 범용 모델은 한 번만 학습해 모든 크기에서 같이 쓴다
    sizes = [0, 100, 200, 300, len(extra)]
    runs, kept = [], {}
    for k in sizes:
        for seed in (range(SEEDS) if 0 < k < len(extra) else [0]):
            add = sample(extra, k, seed) if k else extra.iloc[:0]
            t = v2.text.tolist() + add.text.tolist()
            y = v2.label.tolist() + add.label.tolist()
            demo = make_model(False).fit(t, y)
            v2f.site = make_expert().fit(t, y)
            for mname, score in [("A 데모 필터", lambda x: demo.predict_proba(list(x))[:, 1]), ("E 필터 v2", v2f.score)]:
                for tname, (texts, ty) in tests.items():
                    s = np.asarray(score(texts))
                    if k in (0, len(extra)):
                        kept[(mname, tname, k)] = s
                    d5, p5 = rates(ty, s, 0.5)
                    runs.append({"추가 문장": k, "seed": seed, "모델": mname, "시험": tname, "AUC": auc(ty, s),
                                 "방어율@0.5": d5, "통과율@0.5": p5})
            print(f"추가 {k}문장 seed {seed} 끝", flush=True)
    runs = pd.DataFrame(runs)
    save(runs, "exp16_more_data_runs")
    agg = runs.groupby(["모델", "시험", "추가 문장"]).agg(AUC=("AUC", "mean"), AUC_sd=("AUC", "std"),
                                                       방어율=("방어율@0.5", "mean"), 통과율=("통과율@0.5", "mean")).reset_index()
    out = save(agg, "exp16_more_data")
    # 추가 0문장 vs 전부: 같은 시험 문장을 복원 추출한 부트스트랩(2,000회)으로 AUC 차이의 95% 구간과 Holm 보정 p
    from xlib import boot_auc_diff, holm
    bt = []
    for mname in ["A 데모 필터", "E 필터 v2"]:
        for tname, (texts, ty) in tests.items():
            dlt, lo, hi, p1 = boot_auc_diff(ty, kept[(mname, tname, len(extra))], kept[(mname, tname, 0)])
            bt.append({"모델": mname, "시험": tname, "AUC 차이(전부 − 0)": dlt, "95% 구간": f"{lo:+.3f} ~ {hi:+.3f}",
                       "부트스트랩 p(양측)": min(1.0, 2 * min(p1, 1 - p1))})
    bt = pd.DataFrame(bt)
    bt["Holm 보정 p"] = holm(bt["부트스트랩 p(양측)"].tolist())
    bt["유의(Holm)"] = np.where(bt["Holm 보정 p"] < 0.05, "예", "아니오")
    bt = save(bt, "exp16_bootstrap")
    print(bt.round(3).to_string(index=False))
    pd.set_option("display.width", 200)
    print(out.round(3).to_string(index=False))
    return out, runs


if __name__ == "__main__":
    main()
