"""관리자 로그인. 비밀번호는 환경변수 ADMIN_PASSWORD, 세션은 서명한 쿠키, 바꾸는 요청에는 CSRF 토큰."""
import hashlib
import hmac
import os
import secrets
import time

from fastapi import HTTPException, Request

COOKIE = "nimda_admin"
SESSION_SECONDS = 8 * 3600
MAX_FAILURES, FAILURE_WINDOW = 5, 60

_secret = secrets.token_bytes(32)  # 서버를 다시 켜면 모두 로그아웃된다
_failures = []


def password():
    return os.environ.get("ADMIN_PASSWORD", "")


def _sign(value):
    return hmac.new(_secret, value.encode(), hashlib.sha256).hexdigest()


def login(given):
    """→ 세션 쿠키 값"""
    now = time.time()
    _failures[:] = [t for t in _failures if now - t < FAILURE_WINDOW]
    if len(_failures) >= MAX_FAILURES:
        raise HTTPException(429, "로그인 시도가 너무 많습니다. 1분 뒤에 다시 시도하세요")
    if not password() or not hmac.compare_digest(given.encode(), password().encode()):
        _failures.append(now)
        raise HTTPException(401, "비밀번호가 다릅니다")
    expires = str(int(now + SESSION_SECONDS))
    session = f"{expires}.{secrets.token_hex(8)}"
    return f"{session}.{_sign(session)}"


def csrf_token(cookie):
    return _sign("csrf:" + cookie)


def require_session(request: Request):
    cookie = request.cookies.get(COOKIE, "")
    session, _, signature = cookie.rpartition(".")
    if not session or not hmac.compare_digest(signature.encode(), _sign(session).encode()) or int(session.split(".")[0]) < time.time():
        raise HTTPException(401, "로그인이 필요합니다")
    if request.method not in ("GET", "HEAD"):
        if not hmac.compare_digest(request.headers.get("x-csrf-token", "").encode(), csrf_token(cookie).encode()):
            raise HTTPException(403, "요청을 확인하지 못했습니다. 새로고침 후 다시 시도하세요")
    return cookie
