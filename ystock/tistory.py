"""티스토리에 로그인해서 이미지를 올리고 글을 발행한다.

티스토리 공식 Open API는 2024년에 종료됐다. 그래서 Playwright로 브라우저를 띄워
카카오 계정으로 로그인한 뒤, 글쓰기 화면이 내부적으로 쓰는 요청
(/manage/post/attach.json, /manage/post.json)을 같은 로그인 세션으로 보낸다.

로그인 방법 (둘 중 하나):
  1) TISTORY_COOKIE  : 브라우저 F12에서 복사한 쿠키. "TSSESSION=...; ..." 전체 문자열,
                       "Cookie: ..." 헤더 줄, 또는 TSSESSION 값만 넣어도 된다.
  2) KAKAO_ID / KAKAO_PW : 카카오 계정. 새 환경 로그인 시 카카오톡 승인 요청이
     올 수 있다. 그때는 DEBUG_DIR 에 스크린샷이 남고 최대 5분 동안 승인을 기다린다.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, sync_playwright

BLOG = os.environ.get("TISTORY_BLOG", "ystock77")
BASE = f"https://{BLOG}.tistory.com"
DEBUG_DIR = Path(os.environ.get("DEBUG_DIR", "debug"))
# 브라우저(카카오 로그인 포함)로 얻은 최신 쿠키를 실행기(runner.py)에 넘기는 파일.
# 잡 안의 임시 폴더에만 두고 저장소에는 절대 쓰지 않는다.
FRESH_COOKIE = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "ystock_fresh_cookie.txt"


def _save_fresh_cookie(ctx: BrowserContext):
    try:
        pairs = {c["name"]: c["value"] for c in ctx.cookies()
                 if c.get("domain", "").lstrip(".").endswith("tistory.com") and c.get("value")}
        if "TSSESSION" in pairs:
            FRESH_COOKIE.write_text("; ".join(f"{k}={v}" for k, v in pairs.items()))
            FRESH_COOKIE.chmod(0o600)
    except Exception:  # noqa: BLE001
        pass


class TistoryError(RuntimeError):
    pass


class PublishUncertain(TistoryError):
    """발행 요청은 보냈는데 응답을 못 받음. 글이 올라갔을 수 있어 다시 올리면 중복된다."""


class LoginError(TistoryError):
    """로그인 실패 (쿠키 만료·로그아웃 등). 시크릿을 새로 넣기 전까지 재시도해도 소용없다."""


def _shot(page: Page, name: str):
    DEBUG_DIR.mkdir(parents=True, exist_ok=True)
    try:
        page.screenshot(path=str(DEBUG_DIR / f"{int(time.time())}_{name}.png"), full_page=True)
        (DEBUG_DIR / f"{int(time.time())}_{name}.url.txt").write_text(page.url)
    except Exception:
        pass


def _add_cookie_string(ctx: BrowserContext, raw: str):
    raw = raw.strip().strip('"').strip("'")
    if raw.lower().startswith("cookie:"):
        raw = raw.split(":", 1)[1].strip()
    if "=" not in raw:  # 값만 넣은 경우 TSSESSION 으로 간주
        raw = f"TSSESSION={raw}"
    cookies = []
    for part in raw.split(";"):
        if "=" not in part:
            continue
        k, v = part.strip().split("=", 1)
        for domain in (".tistory.com",):
            cookies.append({"name": k, "value": v, "domain": domain, "path": "/",
                            "secure": True, "httpOnly": False, "sameSite": "Lax"})
    ctx.add_cookies(cookies)


def _logged_in(page: Page) -> bool:
    r = page.request.get(f"{BASE}/manage", max_redirects=0, fail_on_status_code=False)
    # 로그인 안 됐으면 www.tistory.com/auth/login 으로 리다이렉트된다
    loc = r.headers.get("location", "")
    return r.status == 200 or (r.status in (301, 302) and "auth/login" not in loc and loc.startswith(BASE))


def _kakao_login(page: Page, kakao_id: str, kakao_pw: str):
    page.goto("https://www.tistory.com/auth/login", wait_until="domcontentloaded")
    page.locator("a.link_kakao_id, a:has-text('카카오계정으로 로그인')").first.click()
    page.wait_for_url(re.compile(r"accounts\.kakao\.com|kauth\.kakao\.com"), timeout=30000)

    id_box = page.locator("input[name='loginId'], input[name='loginKey'], input#loginId--1").first
    id_box.wait_for(timeout=30000)
    id_box.fill(kakao_id)
    page.locator("input[name='password'], input#password--2").first.fill(kakao_pw)
    page.locator("button[type='submit'], button.submit").first.click()

    # 로그인 완료(티스토리로 복귀) / 동의 화면 / 2단계 인증을 처리
    deadline = time.time() + 300
    notified = False
    while time.time() < deadline:
        page.wait_for_timeout(2000)
        url = page.url
        if "tistory.com" in url and "auth/login" not in url:
            return
        # 동의하고 계속하기 버튼이 있으면 누른다
        agree = page.locator("button:has-text('동의하고 계속하기'), button:has-text('계속하기')")
        if agree.count():
            agree.first.click()
            continue
        body = page.locator("body").inner_text(timeout=5000)
        if "비밀번호" in body and ("잘못" in body or "일치하지" in body):
            _shot(page, "kakao_wrong_password")
            raise LoginError("카카오 아이디 또는 비밀번호가 틀렸습니다.")
        if any(w in body for w in ("인증", "카카오톡으로", "새로운 환경", "확인 요청")) and not notified:
            _shot(page, "kakao_2fa")
            print("[로그인] 카카오톡 승인/추가 인증 대기 중... 휴대폰 카카오톡에서 승인해 주세요 (최대 5분)", flush=True)
            notified = True
        if "captcha" in url.lower() or "보안문자" in body:
            _shot(page, "kakao_captcha")
            raise LoginError("카카오 로그인에 보안문자(캡차)가 떴습니다. TISTORY_COOKIE 방식으로 바꿔 주세요.")
    _shot(page, "kakao_timeout")
    raise LoginError("카카오 로그인이 5분 안에 끝나지 않았습니다 (추가 인증 미승인 등).")


def _category_id(page: Page, name: str) -> int:
    if not name:
        return 0
    r = page.request.get(f"{BASE}/manage/category.json", fail_on_status_code=False)
    if r.ok:
        try:
            data = r.json()
            stack = list(data.get("categories", data if isinstance(data, list) else []))
            while stack:
                c = stack.pop()
                if c.get("name") == name or c.get("label") == name:
                    return int(c["id"])
                stack.extend(c.get("children") or [])
        except Exception:
            pass
    print(f"[경고] 카테고리 '{name}' id를 찾지 못해 카테고리 없이 올립니다. TISTORY_CATEGORY_ID 로 직접 지정할 수 있습니다.")
    return 0


def _png_size(path: Path) -> tuple[int, int]:
    b = path.read_bytes()[16:24]
    return int.from_bytes(b[:4], "big"), int.from_bytes(b[4:], "big")


def _image_tag(data: dict, path: Path, title: str) -> tuple[str, str | None]:
    """업로드 응답 → (본문에 넣을 태그, 대표이미지 값).

    티스토리 편집기와 같은 치환자([##_Image|kage@키/파일명|...]) 로 넣는다. 응답의 url 은 월말에 만료되는
    서명 주소라 <img> 로 그대로 박으면 안 되고, 치환자라야 티스토리가 볼 때마다 주소를 새로 만들어 준다.
    """
    if data.get("key") and data.get("filename"):
        kage = f"kage@{data['key']}/{data['filename']}"
        w, h = _png_size(path)
        alt = re.sub(r'["|<>\[\]\\]', " ", title).strip()
        attrs = json.dumps({"originWidth": w, "originHeight": h, "style": "alignCenter", "alt": alt,
                            "filename": path.name}, ensure_ascii=False, separators=(",", ":"))
        return f"<p>[##_Image|{kage}|CDM|1.3|{attrs}_##]</p>", kage
    if data.get("replacer"):
        return f"<p>{data['replacer']}</p>", None
    if data.get("url"):
        print("[경고] 업로드 응답에 key 가 없어 이미지 주소를 그대로 넣습니다 (나중에 만료될 수 있음)", flush=True)
        return f'<p><img src="{data["url"]}" alt="{path.stem}"/></p>', None
    raise TistoryError(f"이미지 업로드 응답을 해석할 수 없음: {str(data)[:300]}")


def _upload(page: Page, path: Path, title: str) -> tuple[str, str | None]:
    r = page.request.post(
        f"{BASE}/manage/post/attach.json",
        multipart={"file": {"name": path.name, "mimeType": "image/png", "buffer": path.read_bytes()}},
        fail_on_status_code=False,
    )
    text = r.text()
    if not r.ok:
        raise TistoryError(f"이미지 업로드 실패 {r.status}: {text[:300]}")
    return _image_tag(json.loads(text), path, title)


def publish(title: str, html: str, images: dict[str, Path], tags: list[str],
            visibility: str = "public", headless: bool = True) -> str:
    """글을 발행하고 글 주소를 돌려준다. visibility: public | private"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        ctx = browser.new_context(locale="ko-KR", viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        try:
            cookie = os.environ.get("TISTORY_COOKIE", "").strip()
            if cookie:
                _add_cookie_string(ctx, cookie)
            if not cookie or not _logged_in(page):
                kid, kpw = os.environ.get("KAKAO_ID", ""), os.environ.get("KAKAO_PW", "")
                if not (kid and kpw):
                    _shot(page, "cookie_invalid")
                    raise LoginError("TISTORY_COOKIE 로 로그인되지 않습니다 (만료 또는 로그아웃됨). "
                                     "브라우저에서 새 쿠키를 복사해 시크릿을 갱신하세요." if cookie else
                                     "로그인 정보가 없습니다 (TISTORY_COOKIE 또는 KAKAO_ID/KAKAO_PW).")
                _kakao_login(page, kid, kpw)
            if not _logged_in(page):
                page.goto(f"{BASE}/manage")
                _shot(page, "not_logged_in")
                raise LoginError(f"로그인 후에도 {BASE}/manage 에 들어가지 못했습니다. 블로그 주소/권한 확인 필요.")
            print("[로그인] 성공", flush=True)
            _save_fresh_cookie(ctx)

            # 글쓰기 화면을 한 번 열어 둔다 (내부 요청에 필요한 세션 쿠키 확보)
            # '작성 중인 글이 있습니다' 같은 확인창은 취소
            page.on("dialog", lambda dlg: dlg.dismiss())
            page.goto(f"{BASE}/manage/newpost/", wait_until="domcontentloaded")
            page.wait_for_timeout(3000)

            thumb = None
            for key, path in images.items():
                tag, kage = _upload(page, path, title)
                html = html.replace("{{IMG:%s}}" % key, tag)
                if kage and (key == "thumb" or not thumb):
                    thumb = kage
                print(f"[이미지] {key} 업로드", flush=True)

            cat_id = int(os.environ.get("TISTORY_CATEGORY_ID") or 0) or \
                _category_id(page, os.environ.get("TISTORY_CATEGORY", "주식투자"))
            payload = {
                "id": "0",
                "title": title,
                "content": html,
                "slogan": "",
                "visibility": 20 if visibility == "public" else 0,
                "category": cat_id,
                "tag": ",".join(tags),
                "published": 1,
                "password": "",
                "uselessMarginForEntry": 1,
                "daumLike": "401",
                "cclCommercial": 0,
                "cclDerive": 0,
                "type": "post",
                "thumbnail": thumb,
                "attachments": [],
                "recaptchaValue": "",
                "draftSequence": None,
            }
            r = page.request.post(f"{BASE}/manage/post.json", data=json.dumps(payload),
                                  headers={"Content-Type": "application/json;charset=UTF-8"},
                                  fail_on_status_code=False)
            text = r.text()
            if not r.ok:
                _shot(page, "publish_failed")
                DEBUG_DIR.mkdir(parents=True, exist_ok=True)
                (DEBUG_DIR / "publish_response.txt").write_text(f"{r.status}\n{text}")
                raise TistoryError(f"글 발행 실패 {r.status}: {text[:300]}")
            data = json.loads(text) if text.strip().startswith("{") else {}
            url = data.get("entryUrl") or data.get("url") or BASE
            return url
        except Exception:
            _shot(page, "error")
            raise
        finally:
            browser.close()


# ---------------------------------------------------------------- 브라우저 없이 (requests)
# 일부 GitHub 서버에서는 Playwright 브라우저의 티스토리 접속만 시간 초과로 막히고
# 일반 HTTP 요청은 된다. 발행에 필요한 건 전부 HTTP 요청이므로 이 방식을 먼저 쓴다.

def _req_session():
    import requests

    from .session import UA, parse
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Referer": f"{BASE}/manage/newpost/", "Origin": BASE,
                      "Accept-Language": "ko-KR,ko;q=0.9"})
    for k, v in parse(os.environ.get("TISTORY_COOKIE", "")).items():
        s.cookies.set(k, v, domain=".tistory.com", path="/")
    return s


def _req_logged_in(s) -> bool:
    r = s.get(f"{BASE}/manage", allow_redirects=False, timeout=20)
    loc = r.headers.get("location", "")
    return r.status_code == 200 or (r.status_code in (301, 302) and "auth/login" not in loc
                                     and loc.startswith(BASE))


def _diagnose():
    """쿠키 값은 출력하지 않고, 이름·개수와 응답 상태만 보여준다."""
    from urllib.parse import urlparse

    from .session import parse
    raw = os.environ.get("TISTORY_COOKIE", "")
    c = parse(raw)
    import hashlib
    fp = hashlib.sha256(raw.strip().encode()).hexdigest()[:8]  # 값이 바뀌었는지만 알 수 있는 지문 (값 복원 불가)
    print(f"[진단] 쿠키 길이 {len(raw)}자, 개수 {len(c)}, 줄바꿈 {'있음' if chr(10) in raw.strip() else '없음'}, "
          f"지문 {fp}", flush=True)
    print(f"[진단] 쿠키 이름: {', '.join(sorted(c))[:400]}", flush=True)
    s = _req_session()
    r = s.get(f"{BASE}/manage", allow_redirects=False, timeout=20)
    loc = urlparse(r.headers.get("location", ""))
    print(f"[진단] /manage 응답 {r.status_code} → {loc.netloc}{loc.path}", flush=True)


def check_login_requests() -> bool:
    try:
        _diagnose()
    except Exception as e:  # noqa: BLE001
        print(f"[진단] 실패: {type(e).__name__}", flush=True)
    ok = bool(os.environ.get("TISTORY_COOKIE", "").strip()) and _req_logged_in(_req_session())
    print(f"[로그인 확인] {'정상' if ok else '실패 - 쿠키 만료 또는 로그아웃됨'}", flush=True)
    return ok


def _find_in_rss(title: str) -> str | None:
    """응답을 못 받았을 때, 글이 실제로 올라갔는지 RSS 에서 제목으로 확인한다."""
    import xml.etree.ElementTree as ET

    import requests
    try:
        root = ET.fromstring(requests.get(f"{BASE}/rss", timeout=20).content)
    except Exception:  # noqa: BLE001
        return None
    for it in root.iter("item"):
        if (it.findtext("title") or "").strip() == title.strip():
            return (it.findtext("link") or "").strip() or None
    return None


def publish_requests(title: str, html: str, images: dict[str, Path], tags: list[str],
                     visibility: str = "public") -> str:
    s = _req_session()
    if not _req_logged_in(s):
        raise LoginError("TISTORY_COOKIE 로 로그인되지 않습니다 (만료 또는 로그아웃됨).")
    print("[로그인] 성공 (요청 방식)", flush=True)
    s.get(f"{BASE}/manage/newpost/", timeout=30)

    thumb = None
    for key, path in images.items():
        r = s.post(f"{BASE}/manage/post/attach.json", timeout=60,
                   files={"file": (path.name, path.read_bytes(), "image/png")})
        if not r.ok:
            raise TistoryError(f"이미지 업로드 실패 {r.status_code}: {r.text[:300]}")
        tag, kage = _image_tag(r.json(), path, title)
        if kage and (key == "thumb" or not thumb):
            thumb = kage
        html = html.replace("{{IMG:%s}}" % key, tag)
        print(f"[이미지] {key} 업로드", flush=True)

    cat_id = int(os.environ.get("TISTORY_CATEGORY_ID") or 0)
    name = os.environ.get("TISTORY_CATEGORY", "주식투자")
    if not cat_id and name:
        try:
            data = s.get(f"{BASE}/manage/category.json", timeout=20).json()
            stack = list(data.get("categories", data if isinstance(data, list) else []))
            while stack:
                c = stack.pop()
                if c.get("name") == name or c.get("label") == name:
                    cat_id = int(c["id"])
                    break
                stack.extend(c.get("children") or [])
        except Exception:  # noqa: BLE001
            pass
    payload = {
        "id": "0", "title": title, "content": html, "slogan": "",
        "visibility": 20 if visibility == "public" else 0, "category": cat_id,
        "tag": ",".join(tags), "published": 1, "password": "", "uselessMarginForEntry": 1,
        "daumLike": "401", "cclCommercial": 0, "cclDerive": 0, "type": "post",
        "thumbnail": thumb, "attachments": [], "recaptchaValue": "", "draftSequence": None,
    }
    import requests
    try:
        r = s.post(f"{BASE}/manage/post.json", data=json.dumps(payload), timeout=60,
                   headers={"Content-Type": "application/json;charset=UTF-8"})
    except (requests.ReadTimeout, requests.ConnectionError) as e:
        time.sleep(10)
        url = _find_in_rss(title)
        if url:
            return url
        raise PublishUncertain(f"발행 응답을 받지 못함: {type(e).__name__}") from e
    if not r.ok:
        DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        (DEBUG_DIR / "publish_response.txt").write_text(f"{r.status_code}\n{r.text}")
        raise TistoryError(f"글 발행 실패 {r.status_code}: {r.text[:300]}")
    data = r.json() if r.text.strip().startswith("{") else {}
    try:  # 티스토리가 응답으로 세션 쿠키를 갱신했으면 실행기에 넘긴다
        from .session import important_changed, parse, to_str
        merged = parse(os.environ.get("TISTORY_COOKIE", ""))
        for ck in s.cookies:
            if ck.domain.lstrip(".").endswith("tistory.com") and ck.value:
                merged[ck.name] = ck.value
        if important_changed(os.environ.get("TISTORY_COOKIE", ""), to_str(merged)):
            FRESH_COOKIE.write_text(to_str(merged))
            FRESH_COOKIE.chmod(0o600)
    except Exception:  # noqa: BLE001
        pass
    return data.get("entryUrl") or data.get("url") or BASE


def check_login() -> bool:
    """쿠키(또는 카카오 계정)로 로그인되는지만 확인한다."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(locale="ko-KR")
        page = ctx.new_page()
        try:
            cookie = os.environ.get("TISTORY_COOKIE", "").strip()
            if cookie:
                _add_cookie_string(ctx, cookie)
            ok = bool(cookie) and _logged_in(page)
            print(f"[로그인 확인] {'정상' if ok else '실패 - 쿠키 만료 또는 로그아웃됨'}", flush=True)
            return ok
        finally:
            browser.close()
