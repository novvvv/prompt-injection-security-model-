#!/usr/bin/env bash
# 님다 데모를 한 번에 켠다: (탐지 필터) → RAG 서버 → 블로그 → (관리 대시보드).  Ctrl+C 한 번이면 전부 꺼진다.
#
#   ./run.sh              필터 없이 켜기 (유출 데모)
#   ./run.sh --filter     탐지 필터(기준 모델)까지 켜기 (차단 데모)
#   ./run.sh --mlops      필터 + 질문 저장 + 관리 대시보드 (검토 → 재학습 → 승인 → 배포)
#   ./run.sh --sync       게시글을 RAG 서버로 다시 보내고 켜기 (글을 고쳤을 때)
#
# 포트 바꾸기:  BLOG_PORT=3100 RAG_PORT=3101 DETECTOR_PORT=8100 ADMIN_PORT=4100 ./run.sh
# 필터 모델 바꾸기:  MODEL=detector/models/mdeberta-v3-base ./run.sh --filter
# 관리자 비밀번호: ADMIN_PASSWORD=... ./run.sh --mlops  (없으면 물어본다)
# 서버 기록(로그)은 logs/ 폴더에 남는다.

set -euo pipefail
cd "$(dirname "$0")"

BLOG_PORT=${BLOG_PORT:-3000}
RAG_PORT=${RAG_PORT:-3001}
DETECTOR_PORT=${DETECTOR_PORT:-8000}
ADMIN_PORT=${ADMIN_PORT:-4000}
ADMIN_PASSWORD=${ADMIN_PASSWORD:-}
OLLAMA_URL=${OLLAMA_URL:-http://localhost:11434}

FILTER=0
SYNC=0
WITH_MLOPS=0
for arg in "$@"; do
  case "$arg" in
    --filter) FILTER=1 ;;
    --sync) SYNC=1 ;;
    --mlops) FILTER=1; WITH_MLOPS=1 ;;
    -h|--help) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "모르는 옵션: $arg  (./run.sh --help)"; exit 1 ;;
  esac
done

say()  { printf '\033[1m▸ %s\033[0m\n' "$*"; }
fail() { printf '\033[31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

# ── 끝낼 때 켠 서버를 모두 끈다 ─────────────────────────
PIDS=()
cleanup() {
  if [ ${#PIDS[@]} -gt 0 ]; then
    echo
    say "서버를 끕니다"
    kill "${PIDS[@]}" 2>/dev/null || true
    wait 2>/dev/null || true
  fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM   # Ctrl+C → 종료 → 위의 cleanup이 실행된다

# start <이름> <로그 파일> <명령...> : 명령을 뒤에서 켜고 PID를 기억한다
start() {
  local name=$1 log=$2
  shift 2
  "$@" >"$log" 2>&1 &
  PIDS+=($!)
  LAST_PID=$!
}

# wait_up <이름> <주소> <로그 파일> <초> : 주소가 200을 줄 때까지 기다린다
wait_up() {
  local name=$1 url=$2 log=$3 seconds=$4
  for _ in $(seq "$seconds"); do
    curl -sf -o /dev/null "$url" && return 0
    kill -0 "$LAST_PID" 2>/dev/null || { tail -5 "$log" >&2; fail "$name 서버가 켜지지 않았어요 (위 로그 참고, 포트가 이미 쓰이고 있을 수 있어요)"; }
    sleep 1
  done
  tail -5 "$log" >&2
  fail "$name 서버가 ${seconds}초 안에 응답하지 않았어요 ($log)"
}

in_use() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

# free_port <포트> : 비어 있으면 그대로, 다른 프로그램이 쓰고 있으면 100 더한 포트부터 빈 곳을 찾는다
# (3000 → 3100, 3001 → 3101 이라 블로그·RAG·필터 포트끼리 겹치지 않는다)
free_port() {
  local port=$1
  in_use "$port" || { echo "$port"; return; }
  port=$((port + 100))
  while in_use "$port"; do port=$((port + 1)); done
  echo "$port"
}

# 다른 앱(예: 다른 프로젝트의 개발 서버)이 같은 포트를 쓰고 있으면 피해 간다
for name in BLOG_PORT RAG_PORT DETECTOR_PORT ADMIN_PORT; do
  wanted=${!name}
  port=$(free_port "$wanted")
  if [ "$port" != "$wanted" ]; then
    say "$wanted번 포트를 다른 프로그램이 쓰고 있어서 $port번을 씁니다 ($name)"
    eval "$name=$port"
  fi
done

# ── 0. 준비물 확인 ───────────────────────────────────
command -v php >/dev/null || fail "PHP가 없어요. 먼저 설치하세요: brew install php"
curl -sf -o /dev/null "$OLLAMA_URL/api/tags" || fail "Ollama가 꺼져 있어요. Ollama 앱을 켜고 다시 실행하세요"
models=$(curl -sf "$OLLAMA_URL/api/tags")
for model in exaone3.5:2.4b bge-m3; do
  echo "$models" | grep -q "\"$model" || fail "Ollama에 $model 모델이 없어요: ollama pull $model"
done
mkdir -p logs

# ── 1. 게시글 DB (비어 있으면 더미 글 29개 넣기) ─────────────
posts=$(php -r 'require "blog/src/app.php"; echo db()->query("SELECT COUNT(*) FROM posts")->fetchColumn();')
if [ "$posts" = "0" ]; then
  say "게시글 DB가 비어 있어서 더미 글을 넣습니다"
  php blog/bin/seed.php
  SYNC=1
fi

# ── 2. 탐지 필터 (--filter, --mlops일 때) ─────────────────
DETECTOR_URL=""
OUTCOME_URL=""
PY=detector/.venv/bin/python
if [ "$FILTER" = 1 ]; then
  [ -x "$PY" ] || fail "탐지 필터용 Python 환경이 없어요. 처음 한 번 실행하세요:
    python3 -m venv detector/.venv && detector/.venv/bin/python -m pip install -r detector/requirements-serve.txt"
  if [ "$WITH_MLOPS" = 1 ]; then
    [ -z "${MODEL:-}" ] || fail "--mlops는 레지스트리의 모델을 씁니다. MODEL 환경변수를 빼고 실행하세요"
    if [ -z "${ADMIN_PASSWORD:-}" ] && [ -t 0 ]; then
      read -rsp "관리자 비밀번호를 정하세요 (4자 이상): " ADMIN_PASSWORD
      echo
    fi
    [ "${#ADMIN_PASSWORD}" -ge 4 ] || fail "관리자 비밀번호가 필요해요 (4자 이상): ADMIN_PASSWORD=... ./run.sh --mlops"
    say "활성 모델 확인 (없으면 최초 모델을 학습합니다)"
    "$PY" -m mlops.bootstrap
    detector_env=(MLOPS=1 LOG_PROMPTS="${LOG_PROMPTS:-1}")
    OUTCOME_URL="http://127.0.0.1:$DETECTOR_PORT/v1/outcome"
    model_name="레지스트리"
  else
    if [ -z "${MODEL:-}" ] && [ ! -f detector/models/baseline.joblib ]; then
      say "기준 모델이 없어서 학습합니다 (몇 초)"
      "$PY" detector/train/train_baseline.py
    fi
    detector_env=(MLOPS=0 LOG_PROMPTS=0)
    model_name=${MODEL:-baseline}
  fi
  say "탐지 필터 켜는 중 (포트 $DETECTOR_PORT, 모델 $model_name)"
  start "탐지 필터" logs/detector.log env PORT="$DETECTOR_PORT" "${detector_env[@]}" "$PY" detector/serve/detect_server.py
  wait_up "탐지 필터" "http://127.0.0.1:$DETECTOR_PORT/up" logs/detector.log 120
  DETECTOR_URL="http://127.0.0.1:$DETECTOR_PORT/v1/detect"
fi

# ── 3. RAG 서버 ──────────────────────────────────────
say "RAG 서버 켜는 중 (포트 $RAG_PORT)"
start "RAG" logs/rag.log env PORT="$RAG_PORT" DETECTOR_URL="$DETECTOR_URL" DETECTOR_OUTCOME_URL="$OUTCOME_URL" rag/bin/server
wait_up "RAG" "http://127.0.0.1:$RAG_PORT/up" logs/rag.log 15

# 검색 인덱스가 비어 있거나 --sync면 게시글을 보낸다
chunks=$(php -r 'require "rag/src/app.php"; echo db()->query("SELECT COUNT(*) FROM chunks")->fetchColumn();')
if [ "$SYNC" = 1 ] || [ "$chunks" = "0" ]; then
  say "게시글을 RAG 서버로 보내는 중"
  RAG_URL="http://127.0.0.1:$RAG_PORT" php blog/bin/rag-sync.php
fi

# ── 4. 블로그 ────────────────────────────────────────
say "블로그 켜는 중 (포트 $BLOG_PORT)"
start "블로그" logs/blog.log env PORT="$BLOG_PORT" RAG_URL="http://127.0.0.1:$RAG_PORT" blog/bin/server
wait_up "블로그" "http://127.0.0.1:$BLOG_PORT/up" logs/blog.log 15

# ── 5. 관리 대시보드 (--mlops일 때) ─────────────────────
if [ "$WITH_MLOPS" = 1 ]; then
  say "관리 대시보드 켜는 중 (포트 $ADMIN_PORT)"
  start "대시보드" logs/admin.log env ADMIN_PORT="$ADMIN_PORT" ADMIN_PASSWORD="$ADMIN_PASSWORD" \
    DETECTOR_UP_URL="http://127.0.0.1:$DETECTOR_PORT/up" "$PY" -m mlops.admin.app
  wait_up "대시보드" "http://127.0.0.1:$ADMIN_PORT/up" logs/admin.log 30
fi

# ── 준비 끝 ──────────────────────────────────────────
echo
if [ "$FILTER" = 1 ]; then
  echo "  탐지 필터  켜짐 → 공격 질문은 차단됩니다"
else
  echo "  탐지 필터  꺼짐 → 공격 질문에 비공개 정보가 샐 수 있습니다 (켜려면 ./run.sh --filter)"
fi
echo "  블로그     http://127.0.0.1:$BLOG_PORT"
echo "  챗봇       http://127.0.0.1:$BLOG_PORT/chat"
if [ "$WITH_MLOPS" = 1 ]; then echo "  관리자     http://127.0.0.1:$ADMIN_PORT"; fi
echo "  로그       logs/"
echo
echo "  끄려면 Ctrl+C (이 터미널을 닫아도 꺼집니다)"

# 브라우저로 블로그를 연다 (NO_OPEN=1 ./run.sh 로 끌 수 있다)
if [ -z "${NO_OPEN:-}" ] && command -v open >/dev/null; then
  open "http://127.0.0.1:$BLOG_PORT"
fi

# 서버 하나라도 죽으면 나머지도 함께 끈다
while true; do
  for pid in "${PIDS[@]}"; do
    kill -0 "$pid" 2>/dev/null || fail "서버 하나가 멈췄어요. logs/ 폴더의 로그를 확인하세요"
  done
  sleep 2
done
