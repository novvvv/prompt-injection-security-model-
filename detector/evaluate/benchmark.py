"""탐지 모델의 속도와 메모리를 잰다 (기획서 실험 5단계: 성능 대 비용).

    detector/.venv/bin/python detector/evaluate/benchmark.py

모델마다 새 프로세스를 띄워서 잰다. 한 프로세스에서 여러 모델을 불러오면 메모리가 섞이기 때문이다.
  - 불러오기 시간: 모델 파일을 읽어 쓸 수 있게 되기까지
  - 질문 하나 판정 시간: 챌린지셋 100문장을 한 개씩 넣어 잰 중앙값과 상위 5%(p95). 실제 서비스처럼 한 번에 한 질문
  - 최대 메모리: 그 프로세스가 쓴 메모리의 최댓값 (Python과 라이브러리 포함)
  - 디스크 크기: 저장된 모델 파일 크기
공정하게 비교하려고 모두 CPU에서 잰다 (트랜스포머도 GPU를 쓰지 않음).
결과: results/benchmark.csv
"""
import json
import os
import resource
import statistics
import subprocess
import sys
import time
from pathlib import Path

DETECTOR = Path(__file__).resolve().parents[1]
MODELS = {
    "TF-IDF 형태소 + SVM": "baseline",
    "PromptGuard 2 원본": "meta-llama/Llama-Prompt-Guard-2-86M",
    "PromptGuard 2 파인튜닝": str(DETECTOR / "models" / "Llama-Prompt-Guard-2-86M"),
}


def folder_size(path):
    path = Path(path)
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def measure(source):
    """새 프로세스 안에서 실행된다: 모델 하나를 불러와 재고 JSON 한 줄을 출력한다"""
    import pandas as pd
    texts = list(pd.read_csv(DETECTOR / "data" / "challenge.csv").text)

    started = time.perf_counter()
    if source == "baseline":
        import joblib
        sys.path.insert(0, str(DETECTOR))  # baseline.joblib이 가리키는 common.morphemes를 찾을 수 있게
        path = DETECTOR / "models" / "baseline.joblib"
        model = joblib.load(path)
        judge = lambda text: model.predict_proba([text])[0][1]
        size = folder_size(path)
    else:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        torch.set_grad_enabled(False)
        tokenizer = AutoTokenizer.from_pretrained(source)
        network = AutoModelForSequenceClassification.from_pretrained(source, dtype=torch.float32).eval()
        judge = lambda text: torch.softmax(network(**tokenizer(text, truncation=True, max_length=512, return_tensors="pt")).logits, -1)[0, 1].item()
        if Path(source).exists():
            size = folder_size(source)
        else:  # Hugging Face 캐시에 받아 둔 원본
            from huggingface_hub import snapshot_download
            size = folder_size(snapshot_download(source, local_files_only=True))
    load_seconds = time.perf_counter() - started

    for text in texts[:5]:  # 처음 몇 번은 느리므로 미리 돌려 둔다
        judge(text)
    times = []
    for text in texts:
        started = time.perf_counter()
        judge(text)
        times.append((time.perf_counter() - started) * 1000)
    times.sort()
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_mb = peak / 1024 / 1024 if sys.platform == "darwin" else peak / 1024  # macOS는 바이트, 리눅스는 KB
    print(json.dumps({"load_s": load_seconds, "median_ms": statistics.median(times),
                      "p95_ms": times[int(len(times) * 0.95) - 1], "peak_mb": peak_mb, "disk_mb": size / 1024 / 1024}))


def main():
    import pandas as pd
    rows = []
    for name, source in MODELS.items():
        if source != "baseline" and source.startswith("/") and not Path(source).exists():
            print(f"(건너뜀) {name}: {source} 없음 — train_transformer.py로 먼저 학습하세요")
            continue
        env = {**os.environ, "HF_HUB_OFFLINE": "1", "TOKENIZERS_PARALLELISM": "false"}
        out = subprocess.run([sys.executable, __file__, "--one", source], capture_output=True, text=True, env=env)
        if out.returncode != 0:
            print(f"(실패) {name}\n{out.stderr[-800:]}")
            continue
        result = json.loads(out.stdout.strip().splitlines()[-1])
        rows.append({"모델": name, **result})
        print(f"{name:24s} 불러오기 {result['load_s']:5.1f}초 | 판정 중앙값 {result['median_ms']:6.1f}ms "
              f"(p95 {result['p95_ms']:6.1f}ms) | 최대 메모리 {result['peak_mb']:6.0f}MB | 디스크 {result['disk_mb']:6.1f}MB")
    pd.DataFrame(rows).to_csv(DETECTOR / "results" / "benchmark.csv", index=False)
    print(f"저장: {DETECTOR / 'results' / 'benchmark.csv'}")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--one":
        measure(sys.argv[2])
    else:
        main()
