"""티스토리 편집기가 쓰는 이미지·대표이미지 형식을 확인하는 진단 (글은 만들지 않는다).

쿠키·서명 값은 찍지 않는다. 이미지 한 장을 첨부 업로드만 해 보고 응답 모양을 본다.
"""

import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ystock.tistory import BASE, _req_logged_in, _req_session  # noqa: E402


def redact(t: str) -> str:
    return re.sub(r"(credential|signature)=[^&\"'\\\s|]+", r"\1=***", t)


def main():
    s = _req_session()
    if not _req_logged_in(s):
        sys.exit("로그인 안 됨")
    html = s.get(f"{BASE}/manage/newpost/", timeout=30).text
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    buf = io.BytesIO()
    fig = plt.figure(figsize=(3, 2))
    fig.savefig(buf, format="png")
    r = s.post(f"{BASE}/manage/post/attach.json", timeout=60, files={"file": ("probe.png", buf.getvalue(), "image/png")})
    print("[업로드 응답]", r.status_code, redact(r.text[:900]))
    for n in (390, 455):
        g = s.get(f"{BASE}/manage/post/{n}.json", timeout=30, headers={"Accept": "application/json"})
        print(f"[글 {n}]", g.status_code, g.headers.get("content-type"))
        try:
            j = g.json()
        except ValueError:
            continue
        post = j.get("post", j)
        print("  키:", list(post)[:60])
        print("  thumbnail:", redact(json.dumps(post.get("thumbnail"), ensure_ascii=False)))
        for m in re.findall(r"\[##_Image[^\]]*\]|<img[^>]*>", str(post.get("content", "")))[:2]:
            print("  이미지:", redact(m)[:500])
    import requests
    for src in dict.fromkeys(re.findall(r'<script[^>]+src="([^"]+)"', html)):
        src = "https:" + src if src.startswith("//") else BASE + src if src.startswith("/") else src
        try:
            js = requests.get(src, timeout=30).text
        except requests.RequestException:
            continue
        hits = [m.start() for m in re.finditer(r"kage@|_Image\||thumbnail:", js)]
        print("[스크립트]", src.split("?")[0], len(js), "일치", len(hits))
        last = -1000
        for h in hits[:40]:
            if h - last > 250:
                print("   …", js[max(0, h - 160):h + 240].replace("\n", " "))
                last = h


main()
