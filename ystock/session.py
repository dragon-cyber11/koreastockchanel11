"""티스토리 로그인 쿠키 유지.

티스토리 세션은 몇 시간 동안 아무 요청이 없으면 풀린다 (24분 공백은 괜찮았고 5시간 40분 공백 뒤에는 풀려 있었다).
그래서 실행기(runner.py)가
  1) 10분마다 관리 페이지를 열어 세션을 살려 두고 (keepalive), 접속이 안 되는 서버면 바로 다른 서버로 넘기고,
  2) 티스토리가 쿠키를 새로 내주면 그 값을 GitHub 시크릿 TISTORY_COOKIE 에 다시 저장해
     (save_secret, SECRET_WRITE_TOKEN 필요) 6시간마다 바뀌는 다음 실행기도 최신 쿠키로 시작하게 하고,
  3) 그래도 로그인이 풀리면 저장소에 이슈를 열어 메일 알림이 가게 한다 (alert).
쿠키는 저장소 파일에는 절대 쓰지 않는다 (공개 저장소). 시크릿에만 둔다.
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


def keepalive(cookie: str) -> tuple[bool | None, str]:
    """관리 페이지를 한 번 열어 세션을 살린다. (로그인 상태 — 접속 자체가 안 되면 None, 갱신된 쿠키 문자열)"""
    c = parse(cookie)
    if not c:
        return False, cookie
    try:
        r = requests.get(f"{BASE}/manage", headers={"User-Agent": UA, "Cookie": to_str(c)},
                         allow_redirects=False, timeout=20)
    except requests.RequestException:
        return None, cookie  # 접속 불가: 로그인 여부를 알 수 없음
    loc = r.headers.get("location", "")
    ok = r.status_code == 200 or (r.status_code in (301, 302) and "auth/login" not in loc)
    for k, v in r.cookies.items():
        if v:
            c[k] = v
    return ok, to_str(c)


def _merge_browser_cookies(c: dict[str, str], cookies: list[dict]) -> dict[str, str]:
    out = dict(c)
    for ck in cookies:
        if ck.get("domain", "").lstrip(".").endswith("tistory.com") and ck.get("value"):
            out[ck["name"]] = ck["value"]
    return out


def browser_keepalive(cookie: str) -> tuple[bool, str]:
    """실제 브라우저로 관리 페이지를 열어 세션을 살린다. 브라우저가 받은 새 쿠키까지 합쳐 돌려준다."""
    from playwright.sync_api import sync_playwright

    c = parse(cookie)
    if not c:
        return False, cookie
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            ctx = b.new_context(user_agent=UA, locale="ko-KR")
            ctx.add_cookies([{"name": k, "value": v, "domain": ".tistory.com", "path": "/",
                              "secure": True, "sameSite": "Lax"} for k, v in c.items()])
            page = ctx.new_page()
            page.goto(f"{BASE}/manage", wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(3000)
            ok = "auth/login" not in page.url and "/manage" in page.url
            merged = _merge_browser_cookies(c, ctx.cookies())
        finally:
            b.close()
    return ok, to_str(merged)


def important_changed(old: str, new: str) -> bool:
    """분석용(_ga 등 '_'로 시작) 쿠키만 바뀐 건 무시한다."""
    a, b = parse(old), parse(new)
    keys = {k for k in a.keys() | b.keys() if not k.startswith("_") and "XSRF" not in k.upper()}
    return any(a.get(k) != b.get(k) for k in keys)


def _gh(method: str, path: str, token: str, **kw):
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    return requests.request(method, f"https://api.github.com/repos/{repo}{path}", timeout=20,
                            headers={"Authorization": f"Bearer {token}",
                                     "Accept": "application/vnd.github+json"}, **kw)


def save_secret(cookie: str) -> bool:
    """갱신된 쿠키를 시크릿 TISTORY_COOKIE 에 다시 저장 (SECRET_WRITE_TOKEN 이 있을 때만)."""
    token = os.environ.get("SECRET_WRITE_TOKEN", "")
    if not token or not os.environ.get("GITHUB_REPOSITORY"):
        return False
    try:
        from base64 import b64decode, b64encode

        from nacl import encoding, public

        r = _gh("GET", "/actions/secrets/public-key", token)
        r.raise_for_status()
        key = r.json()
        box = public.SealedBox(public.PublicKey(key["key"].encode(), encoding.Base64Encoder()))
        enc = b64encode(box.encrypt(cookie.encode())).decode()
        r = _gh("PUT", "/actions/secrets/TISTORY_COOKIE", token,
                json={"encrypted_value": enc, "key_id": key["key_id"]})
        r.raise_for_status()
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[경고] 시크릿 저장 실패: {type(e).__name__} {str(e)[:150]}", flush=True)
        return False


ALERT_TITLE = "[알림] 티스토리 로그인이 풀렸습니다 - TISTORY_COOKIE 갱신 필요"


def alert(logged_out: bool):
    """로그인이 풀리면 이슈를 열고(메일 알림), 다시 되면 닫는다."""
    token = os.environ.get("GH_TOKEN", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not token or not repo:
        return
    try:
        r = _gh("GET", "/issues", token, params={"state": "open", "per_page": 50})
        mine = [i for i in r.json() if i.get("title") == ALERT_TITLE] if r.ok else []
        if logged_out and not mine:
            owner = repo.split("/")[0]
            _gh("POST", "/issues", token, json={"title": ALERT_TITLE, "body": (
                f"@{owner} 자동 발행이 멈췄습니다. 아래 순서로 쿠키를 갱신하면 15분 안에 자동으로 다시 시작되고 "
                f"밀린 글도 채웁니다. 이 이슈는 저절로 닫힙니다.\n\n"
                f"1. 크롬 **시크릿 창**(Ctrl+Shift+N)에서 티스토리 로그인 (카카오 로그인 화면에서 '로그인 상태 유지' 체크)\n"
                f"2. https://ystock77.tistory.com/manage 열고 F12 → Network → 새로고침 → `manage` 요청 → Request Headers 의 `cookie:` 에서 `TSSESSION=` 뒤의 값 복사 (줄 전체를 넣어도 됩니다)\n"
                f"3. 아래 시크릿에 붙여넣기\n"
                f"4. 시크릿 창은 **로그아웃 누르지 말고** 그냥 닫기\n\n"
                f"https://github.com/{repo}/settings/secrets/actions/TISTORY_COOKIE")})
        elif not logged_out:
            for i in mine:
                _gh("PATCH", f"/issues/{i['number']}", token, json={"state": "closed"})
    except Exception as e:  # noqa: BLE001
        print(f"[경고] 알림 이슈 처리 실패: {e}", flush=True)
