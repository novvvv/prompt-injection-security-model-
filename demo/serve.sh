#!/bin/sh
# 데모 웹서비스 켜기. 설치할 것 없이 Python만 있으면 된다.  다른 포트: PORT=4100 demo/serve.sh
cd "$(dirname "$0")" || exit 1
PORT=${PORT:-4000}
echo "챗봇    http://127.0.0.1:$PORT/"
echo "관리자  http://127.0.0.1:$PORT/admin.html"
echo "끄려면 Ctrl+C"
exec python3 -m http.server "$PORT" --bind 127.0.0.1
