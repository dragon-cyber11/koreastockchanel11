"""티스토리 로그인 쿠키 유지.

티스토리 세션은 한동안(약 1시간) 아무 요청이 없으면 풀리는 것으로 보인다.
실행기(runner.py)가 keepalive() 를 주기적으로 불러 세션을 살려 두고,
응답으로 쿠키가 갱신되면 같은 실행기 안에서는 그 값을 쓴다.
쿠키는 어디에도 저장하지 않는다 (공개 저장소). 다음 실행기는 시크릿 TISTORY_COOKIE 로 시작한다.
"""

from __future__ import annotations

import os

import requests

BLOG = os.environ.get("TISTORY_BLOG", "ystock77")
BASE = f"https://{BLOG}.tistory.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")


def parse(raw: str) -> dict[str, str]:
    raw = (raw or "").strip().strip('"').strip("'")
    if raw.lower().startswith("cookie:"):
        raw = raw.split(":", 1)[1].strip()
    if raw and "=" not in raw:
        raw = f"TSSESSION={raw}"
    out = {}
    for part in raw.split(";"):
        if "=" in part:
            k, v = part.strip().split("=", 1)
            if k:
                out[k] = v
    return out


def to_str(c: dict[str, str]) -> str:
    return "; ".join(f"{k}={v}" for k, v in c.items())


def keepalive(cookie: str) -> tuple[bool, str]:
    """관리 페이지를 한 번 열어 세션을 살린다. (로그인 상태, 갱신된 쿠키 문자열)"""
    c = parse(cookie)
    if not c:
        return False, cookie
    try:
        r = requests.get(f"{BASE}/manage", headers={"User-Agent": UA, "Cookie": to_str(c)},
                         allow_redirects=False, timeout=20)
    except requests.RequestException:
        return True, cookie  # 네트워크 일시 오류는 로그인 실패로 보지 않음
    loc = r.headers.get("location", "")
    ok = r.status_code == 200 or (r.status_code in (301, 302) and "auth/login" not in loc)
    for k, v in r.cookies.items():
        if v:
            c[k] = v
    return ok, to_str(c)
