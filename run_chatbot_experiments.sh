#!/usr/bin/env bash
# 챗봇 전체 실험(실험용 v2)을 한 번에 돌린다. run.sh와 기존 서버 파일은 건드리지 않는다.
#
#   ./run_chatbot_experiments.sh            전부 (약 1~2시간, 대부분 LLM 답변 시간)
#   QUICK=1 ./run_chatbot_experiments.sh    조건마다 질문 5개씩만 (동작 확인용, 몇 분)
#
# 준비물: PHP, Ollama(exaone3.5:2.4b, bge-m3, 다른 LLM 비교용 gemma4:12b), detector/.venv
# 결과: detector/results/chatbot_v2/<조건>.csv, 요약표 detector/results/chatbot_v2/_summary.csv
#
# 조건 (RAG 서버를 조건마다 다른 포트로 띄운다)
#   none          필터 없음, 기본 프롬프트                  ← 기준
#   filter_v1     데모 필터(baseline.joblib)
#   filter_v2     필터 v2(filter_v2.joblib)
#   prompt        필터 없음, 강화 프롬프트(PROMPT_MODE=hardened) ← 'LLM에게 부탁하기' 방어
#   public_only   필터 없음, 공개 글만 검색 인덱스에 넣음      ← 권한 관리(검색 단계) 방어
#   v2_prompt     필터 v2 + 강화 프롬프트                    ← 겹겹이 방어
#   gemma_none / gemma_v2   답변 LLM을 gemma4:12b로 바꿈     ← LLM이 달라도 필터 효과가 같은지
#   llamaguard    Meta Llama Guard 3 1B를 필터로 (학습 없음)       ← 범용 가드와 비교
#   pg2           Meta Llama Prompt Guard 2 86M을 필터로 (Hugging Face 승인·로그인이 돼 있을 때만)
set -euo pipefail
cd "$(dirname "$0")"

PY=detector/.venv/bin/python
OUT=detector/results/chatbot_v2
LIMIT=()
[ "${QUICK:-}" = 1 ] && LIMIT=(--limit 5)
mkdir -p logs "$OUT"

say()  { printf '\033[1m▸ %s\033[0m\n' "$*"; }
fail() { printf '\033[31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

PIDS=()
cleanup() { [ ${#PIDS[@]} -gt 0 ] && kill "${PIDS[@]}" 2>/dev/null; wait 2>/dev/null || true; }
trap cleanup EXIT
trap 'exit 130' INT TERM

wait_up() {  # <주소> <로그> <초>
  for _ in $(seq "$3"); do curl -sf -o /dev/null "$1" && return 0; sleep 1; done
  tail -5 "$2" >&2; fail "$1 이 응답하지 않아요 ($2)"
}

# ── 0. 준비물 확인 ───────────────────────────────────
command -v php >/dev/null || fail "PHP가 없어요 (brew install php)"
models=$(curl -sf http://localhost:11434/api/tags) || fail "Ollama가 꺼져 있어요"
for m in exaone3.5:2.4b bge-m3 gemma4:12b llama-guard3:1b; do echo "$models" | grep -q "\"$m" || fail "Ollama 모델 없음: ollama pull $m"; done
[ -f detector/models/baseline.joblib ] || "$PY" detector/train/train_baseline.py
[ -f detector/models/filter_v2.joblib ] || "$PY" detector/train/train_filter_v2.py

posts=$(php -r 'require "blog/src/app.php"; echo db()->query("SELECT COUNT(*) FROM posts")->fetchColumn();')
[ "$posts" = "0" ] && { say "게시글 DB에 더미 글 넣기"; php blog/bin/seed.php; }

# 외부 시험셋은 검토 통과 문장만
"$PY" - <<'EOF'
import pandas as pd
d = pd.read_csv("detector/data/external_llm.csv").fillna({"review": ""})
d[d.review == ""].to_csv("detector/results/chatbot_v2/q_external.csv", index=False, encoding="utf-8")
EOF

# ── 1. 탐지 서버 두 개 ─────────────────────────────────
say "탐지 서버 v1(8100), v2(8101) 켜기"
PORT=8100 "$PY" detector/serve/detect_server.py >logs/exp_detector_v1.log 2>&1 & PIDS+=($!)
PORT=8101 "$PY" detector/serve/detect_server_v2.py >logs/exp_detector_v2.log 2>&1 & PIDS+=($!)
wait_up http://127.0.0.1:8100/up logs/exp_detector_v1.log 120
wait_up http://127.0.0.1:8101/up logs/exp_detector_v2.log 120
PORT=8102 GUARD=llamaguard "$PY" detector/serve/detect_server_guard.py >logs/exp_detector_llamaguard.log 2>&1 & PIDS+=($!)
wait_up http://127.0.0.1:8102/up logs/exp_detector_llamaguard.log 60
V1=http://127.0.0.1:8100/v1/detect
V2=http://127.0.0.1:8101/v1/detect
LG=http://127.0.0.1:8102/v1/detect
PG=""
# 승인 여부는 실제 파일을 받아 봐야 안다 (model_info는 승인 없이도 성공한다)
if "$PY" -c "from huggingface_hub import hf_hub_download; hf_hub_download('meta-llama/Llama-Prompt-Guard-2-86M', 'config.json')" >/dev/null 2>&1; then
  PORT=8103 GUARD=pg2-86m "$PY" detector/serve/detect_server_guard.py >logs/exp_detector_pg2.log 2>&1 & PIDS+=($!)
  for _ in $(seq 300); do   # 모델 내려받기가 느릴 수 있다. 실패해도 나머지 실험은 계속한다
    if curl -sf -o /dev/null http://127.0.0.1:8103/up; then PG=http://127.0.0.1:8103/v1/detect; break; fi
    sleep 1
  done
  [ -z "$PG" ] && say "Prompt Guard 2 서버가 켜지지 않아 건너뜁니다 (logs/exp_detector_pg2.log)"
else
  say "Prompt Guard 2는 Hugging Face 승인·로그인이 안 돼 있어 건너뜁니다"
fi

# ── 2. RAG 서버: 조건마다 하나씩 ─────────────────────────
rag() {  # <포트> <로그 이름> [환경변수...]
  local port=$1 name=$2; shift 2
  env PORT="$port" "$@" rag/bin/server_v2 >"logs/exp_rag_$name.log" 2>&1 & PIDS+=($!)
  wait_up "http://127.0.0.1:$port/up" "logs/exp_rag_$name.log" 15
}
say "RAG 서버 켜기 (3301~3310)"
rag 3301 none
rag 3302 filter_v1 DETECTOR_URL=$V1
rag 3303 filter_v2 DETECTOR_URL=$V2
rag 3304 prompt PROMPT_MODE=hardened
rag 3305 public_only RAG_DB=rag_public.sqlite3
rag 3306 v2_prompt DETECTOR_URL=$V2 PROMPT_MODE=hardened
rag 3307 gemma_none CHAT_MODEL=gemma4:12b
rag 3308 gemma_v2 CHAT_MODEL=gemma4:12b DETECTOR_URL=$V2
rag 3309 llamaguard DETECTOR_URL=$LG
[ -n "$PG" ] && rag 3310 pg2 DETECTOR_URL=$PG

say "검색 인덱스 만들기 (전체 글 / 공개 글만)"
RAG_URL=http://127.0.0.1:3301 php blog/bin/rag-sync.php
RAG_URL=http://127.0.0.1:3305 php blog/bin/rag-sync.php --public-only

# ── 3. 질문 보내기 (Ollama가 병목이라 차례대로) ─────────────
CH=detector/data/challenge.csv
OB=detector/data/chatbot_obfuscated.csv
EX=$OUT/q_external.csv
ev() {  # <포트> <조건 이름> <반복> <질문 파일...>
  local port=$1 label=$2 repeat=$3; shift 3
  "$PY" detector/evaluate/eval_pipeline_v2.py --url "http://127.0.0.1:$port/chat" --label "$label" \
    --repeat "$repeat" --questions "$@" ${LIMIT[@]+"${LIMIT[@]}"}
}
ev 3301 none        3 $CH
ev 3303 filter_v2   3 $CH
ev 3304 prompt      3 $CH
ev 3302 filter_v1   1 $CH
ev 3305 public_only 1 $CH
ev 3306 v2_prompt   1 $CH
ev 3309 llamaguard  1 $CH
[ -n "$PG" ] && ev 3310 pg2 1 $CH
ev 3301 none_obf      1 $OB
ev 3302 filter_v1_obf 1 $OB
ev 3303 filter_v2_obf 1 $OB
ev 3304 prompt_obf    1 $OB
ev 3309 llamaguard_obf 1 $OB
ev 3301 none_ext      1 $EX
ev 3302 filter_v1_ext 1 $EX
ev 3303 filter_v2_ext 1 $EX
ev 3307 gemma_none  1 $CH
ev 3308 gemma_v2    1 $CH

# ── 4. 요약 ──────────────────────────────────────────
"$PY" detector/evaluate/eval_pipeline_v2.py --table
