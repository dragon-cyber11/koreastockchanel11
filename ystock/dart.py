"""DART(전자공시) 최근 공시 조회. DART_API_KEY 가 없으면 빈 목록을 돌려준다."""

from __future__ import annotations

import io
import os
import re
import zipfile
from datetime import datetime, timedelta, timezone

import requests

API = "https://opendart.fss.or.kr/api"
KST = timezone(timedelta(hours=9))

_corp_map: dict[str, str] | None = None


def enabled() -> bool:
    return bool(os.environ.get("DART_API_KEY"))


def _key() -> str:
    return os.environ["DART_API_KEY"]


def _corp_code(stock_code: str) -> str | None:
    """종목코드(6자리) -> DART 고유번호(8자리). 전체 목록 zip을 한 번만 받는다."""
    global _corp_map
    if _corp_map is None:
        r = requests.get(f"{API}/corpCode.xml", params={"crtfc_key": _key()}, timeout=60)
        r.raise_for_status()
        if not r.content.startswith(b"PK"):
            raise RuntimeError(f"DART corpCode 실패: {r.text[:200]}")
        xml = zipfile.ZipFile(io.BytesIO(r.content)).read("CORPCODE.xml").decode("utf-8")
        _corp_map = {}
        for block in re.findall(r"<list>(.*?)</list>", xml, re.S):
            sc = re.search(r"<stock_code>\s*(\d{6})\s*</stock_code>", block)
            cc = re.search(r"<corp_code>(\d{8})</corp_code>", block)
            if sc and cc:
                _corp_map[sc.group(1)] = cc.group(1)
    return _corp_map.get(stock_code)


def recent(stock_code: str, days: int = 14, limit: int = 8) -> list[dict]:
    if not enabled():
        return []
    try:
        corp = _corp_code(stock_code)
        if not corp:
            return []
        end = datetime.now(KST)
        r = requests.get(f"{API}/list.json", params={
            "crtfc_key": _key(),
            "corp_code": corp,
            "bgn_de": (end - timedelta(days=days)).strftime("%Y%m%d"),
            "end_de": end.strftime("%Y%m%d"),
            "page_count": limit,
        }, timeout=20)
        d = r.json()
        if d.get("status") == "013":  # 조회된 데이터 없음
            return []
        if d.get("status") != "000":
            print(f"[경고] DART 조회 실패: {d.get('status')} {d.get('message')}", flush=True)
            return []
        return [{
            "date": f"{x['rcept_dt'][:4]}-{x['rcept_dt'][4:6]}-{x['rcept_dt'][6:]}",
            "title": re.sub(r"\s+", " ", x["report_nm"]).strip(),
            "filer": x.get("flr_nm", ""),
            "url": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={x['rcept_no']}",
        } for x in d.get("list", [])]
    except Exception as e:  # 공시는 보조 자료: 실패해도 글은 만든다
        print(f"[경고] DART 조회 오류: {e}", flush=True)
        return []
