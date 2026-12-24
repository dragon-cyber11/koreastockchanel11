# ystock77 티스토리 자동 포스팅

[주식투자 비법노트_Y스탁](https://ystock77.tistory.com/)에 "HOT 이슈 종목 분석 및 의견" 글을 자동으로 올립니다.

## 동작

1. 네이버 증권의 상승률 상위(코스피·코스닥)와 검색 상위에서 종목을 고릅니다. ETF·우선주와 최근 3일 안에 올린 종목은 뺍니다.
2. 그 종목의 시세, 시가총액 순위, 업종·동일업종 시세, 일봉, 연간·분기 실적, 투자자별 매매 동향, 종목 관련 뉴스, DART 공시를 가져옵니다. 오늘 거래 데이터가 없으면(휴장일) 발행하지 않습니다.
3. 200일·30일 캔들 차트(이동평균 5/20/60/120), 연간·분기 실적 표 이미지를 만듭니다.
4. Claude(Sonnet)가 데이터와 뉴스를 근거로 상승·하락 이유, 전망, 투자의견, 점수(0~100), 태그를 씁니다.
5. 기존 글과 같은 구성의 HTML을 만들고, 카카오 계정으로 티스토리에 로그인해 이미지 업로드와 발행을 합니다.
6. 발행 기록을 `.state/posted.json`에 저장합니다.

예약 실행: 매일 KST 09:05부터 14:55까지 25분 간격, 하루 15개 (밀리면 21:00까지 따라잡기)

GitHub 예약 실행은 몇 시간씩 늦거나 빠지는 일이 잦아서, 실행기(`scripts/runner.py`)가 계속 떠 있으면서
시각마다 직접 발행하고, 6시간 제한 전에 다음 실행기를 스스로 띄웁니다. 예약 실행(1시간마다)은 그 사슬이
끊겼을 때 다시 잇는 비상용입니다. 밀린 회차는 10분 간격으로 따라잡고 16:20이 지나면 그날은 끝냅니다.

로그인 쿠키는 실행기가 15분마다 티스토리에 접속해 살려 둡니다 (약 1시간 미사용 시 로그아웃 대비). 쿠키는 저장소에 저장하지 않습니다.

`.github/trigger.txt`에 적어 푸시하면: `runner` 실행기 시작, `check-login` 로그인 확인만,
`dry-run`/`force`/`code=XXXXXX` 한 개 시험 발행(비공개).

## 설정 (Settings → Secrets and variables → Actions)

| 이름 | 종류 | 설명 |
|---|---|---|
| `TISTORY_COOKIE` | Secret | 브라우저 F12에서 복사한 티스토리 로그인 쿠키 (`TSSESSION=...` 또는 값만). 이것만 있으면 카카오 아이디·비번은 필요 없음 |
| `SECRET_WRITE_TOKEN` | Secret | (권장) 티스토리가 쿠키를 갱신하면 `TISTORY_COOKIE` 시크릿에 자동 저장하기 위한 토큰. Fine-grained PAT, 이 저장소만, 권한 Secrets: Read and write |
| `KAKAO_ID` | Secret, 선택 | 쿠키 대신 쓸 카카오 계정 (이메일/전화번호) |
| `KAKAO_PW` | Secret, 선택 | 카카오 비밀번호 |
| `CLAUDE_CODE_OAUTH_TOKEN` | Secret | Claude 구독 토큰. 컴퓨터의 Claude Code에서 `claude setup-token` 실행 후 나온 값. 구독 사용량에서 차감 |
| `ANTHROPIC_API_KEY` | Secret, 선택 | 구독 토큰 대신 쓸 Claude API 키 (별도 결제). 둘 다 없으면 발행하지 않음 |
| `DART_API_KEY` | Secret, 선택 | DART 전자공시 OpenAPI 인증키. 있으면 최근 2주 공시를 글과 AI 분석에 넣음 |
| `TISTORY_CATEGORY_ID` | Variable, 선택 | 카테고리 "주식투자"를 자동으로 못 찾을 때 직접 지정 |

## 첫 실행 순서

1. Actions → "ystock77 자동 포스팅" → Run workflow에서 `dry_run` 체크 → 실행. 아티팩트의 `preview.html`로 글 모양 확인.
2. `visibility: private`로 실행해서 비공개 글로 한 번 올려 보고 블로그 관리 화면에서 확인.
3. 문제 없으면 예약 실행이 공개 글로 올립니다.

카카오가 새 환경 로그인 승인을 요구하면 실행이 최대 5분 기다립니다. 그동안 휴대폰 카카오톡에서 승인하세요.
실패하면 아티팩트의 `debug/` 폴더에 스크린샷이 남습니다.

## 로컬 실행

```bash
pip install -r requirements.txt
python -m playwright install chromium
python main.py --dry-run               # out/날짜_코드/preview.html
python main.py --dry-run --code 005930
```

매매에 관한 책임은 투자자 본인에게 있습니다.

## 할 일 (나중에)

- 카카오 아이디·비밀번호 자동 재로그인: 시크릿 `KAKAO_ID`, `KAKAO_PW` 추가 예정 (사용자가 나중에 넣기로 함).
  코드는 이미 있음 — 쿠키가 죽으면 카카오 로그인 시도. 해외 IP라 추가 인증이 뜨면 실패할 수 있음.
- (선택) `SECRET_WRITE_TOKEN`: 필수 아님. 티스토리가 쿠키를 갱신할 때 시크릿에 저장하는 보험.

## 주말: 주간 인기 종목

토·일에는 같은 시각(하루 15개)에 이번 주 상승률 상위 종목을 '주간 인기 종목 분석' 글로 올린다.
평일 장 마감 뒤(15:40) 그날의 후보 종목을 `.state/universe.json` 에 기록해 두고 주말에 주간 등락률을 계산한다.
