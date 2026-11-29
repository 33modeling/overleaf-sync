# ARCHITECTURE — 설계 구조

이 문서는 `overleaf-sync` 저장소(33modeling 포크)의 설계 구조를 기술한다. 모든 서술은 저장소의 실제 소스 코드를 읽고 확인한 내용이며, 확인하지 못한 동작은 그렇다고 명시한다.

---

## 1. 문서가 다루는 코드 규모

직접 세어 확인한 수치다.

| 파일 | 줄 수 | 내용 |
|---|---:|---|
| `olsync/olsync.py` | 609 | CLI 진입점, 동기화 계획 수립·실행, 인증 파일 입출력 |
| `olsync/olclient.py` | 456 | Overleaf 웹 엔드포인트 클라이언트 (`OverleafClient` 클래스 1개) |
| `olsync/olbrowserlogin.py` | 231 | Chrome DevTools Protocol 기반 브라우저 로그인 |
| `olsync/__init__.py` | 3 | 패키지 docstring과 `__version__` |
| `tests/test_olclient.py` | 270 | 클라이언트 단위 테스트 |
| `tests/test_olsync.py` | 123 | 동기화 계획·경로 안전성·인증 저장 테스트 |
| `tests/test_olbrowserlogin.py` | 35 | 로그인 헬퍼 테스트 |
| **합계 (Python)** | **1,727** | 소스 1,299줄 + 테스트 428줄 |

그 밖에 `README.md` (122줄), `USAGE_KO.md` (408줄), `pyproject.toml` (27줄), `requirements.txt` (8줄), `.gitignore` (117줄), `LICENSE` (21줄, MIT)가 있다.

정의된 심볼 수:

- `olsync/olclient.py`: 클래스 1개(`OverleafClient`), `def` 22개(그중 `@property` 1개, `@staticmethod` 4개)
- `olsync/olsync.py`: 최상위 함수 16개(그중 Click 명령 4개) + 중첩 함수 5개 = `def` 21개
- `olsync/olbrowserlogin.py`: 최상위 함수 9개
- 테스트: `unittest.TestCase` 서브클래스 8개, 테스트 메서드 19개, 헬퍼 클래스 1개(`FakeResponse`)

---

## 2. 목적과 범위

### 2.1 해결하려는 문제

Overleaf의 Git/GitHub 연동은 유료 플랜 기능이다. 이 도구는 유료 플랜 없이 **로컬 디렉터리 하나와 Overleaf 프로젝트 하나를 파일 단위로 양방향 동기화**한다. 로컬 쪽에서 Git을 쓰든 안 쓰든 상관하지 않으며, Git 저장소와 Overleaf를 직접 연결하지도 않는다. 전형적인 배치는 다음과 같다.

```text
Git 원격  <->  로컬 작업 디렉터리  <->  overleaf-sync  <->  Overleaf 프로젝트
             (git pull/commit/push)        (ols)
```

### 2.2 범위 안

- 로컬 디렉터리와 Overleaf 프로젝트 사이의 파일 업로드·다운로드·삭제
- 프로젝트 목록 조회
- 원격 컴파일 유발 후 결과 PDF 내려받기
- overleaf.com과 자체 호스팅(self-hosted) Overleaf / ShareLaTeX Server Pro 인스턴스 지원
- 브라우저를 이용한 로그인 세션 획득 및 로컬 저장

### 2.3 범위 밖 (코드에 존재하지 않음)

- 병합(merge)·3-way diff·히스토리 관리. 충돌 시 한쪽 파일 전체를 다른 쪽으로 덮어쓴다.
- 파일 단위 원격 수정 시각 비교. 시간 비교는 **프로젝트 전체의 `lastUpdated` 한 값**만 쓴다(§7).
- 원격 폴더 삭제·이름 변경. 삭제는 문서(doc)와 바이너리 파일(file) 단위로만 가능하다.
- 감시(watch) 모드나 데몬. 매 실행이 1회성 전체 스캔이다.
- 텍스트 문서의 실시간 협업 편집 프로토콜(OT) 참여. WebSocket은 파일 트리를 한 번 받아오는 용도로만 쓴다.
- Overleaf 공식 API. 이 도구는 웹 프런트엔드가 쓰는 **비공개 엔드포인트**를 흉내 낸다.

### 2.4 성립하는 전제

- Overleaf 프로젝트 이름과 동기화 대상 디렉터리 이름이 같거나, `--name`으로 정확히 지정된다. 이름 비교는 **대소문자·공백까지 완전 일치**다.
- 프로젝트 이름은 계정 안에서 고유하다. 같은 이름이 여러 개면 정렬 순서상 첫 번째가 선택된다.
- 로그인 시점에 GUI 환경과 Chrome/Chromium이 존재한다.

---

## 3. 전체 아키텍처

### 3.1 계층

```text
┌──────────────────────────────────────────────────────────────┐
│ CLI 계층 — olsync/olsync.py (Click)                          │
│   main(그룹, 서브커맨드 없이 실행하면 동기화)                 │
│   login / list / download 서브커맨드                          │
├──────────────────────────────────────────────────────────────┤
│ 동기화 정책 계층 — olsync/olsync.py                          │
│   sync_func()  : 순수 결정 함수. I/O를 콜백으로 주입받음      │
│   olignore_keep_list() : 로컬 파일 집합 산출                  │
│   safe_relative_path() / safe_zip_file_names() : 경로 검증    │
├──────────────────────────────────────────────────────────────┤
│ 인증 계층                                                     │
│   olsync.py  : load_auth_store / save_auth_store (JSON, 0600) │
│   olbrowserlogin.py : Chrome + CDP로 쿠키·CSRF 수집           │
├──────────────────────────────────────────────────────────────┤
│ 원격 접근 계층 — olsync/olclient.py                          │
│   OverleafClient : requests.Session + websocket-client        │
│   HTTP(대시보드/업로드/삭제/컴파일) + Socket.IO(파일 트리)    │
└──────────────────────────────────────────────────────────────┘
                              │
                              ▼
                    Overleaf 웹 애플리케이션
```

### 3.2 의존 방향

```text
olsync.olsync ──▶ olsync.olclient ──▶ requests / websocket-client / bs4 / urllib3
      │
      └────────▶ olsync.olbrowserlogin ──▶ requests / websocket-client
                        └──▶ subprocess(Chrome) ──▶ Chrome DevTools Protocol
```

- 역방향 의존은 없다. `olclient`와 `olbrowserlogin`은 서로를 모른다.
- `olclient`는 Click을 import하지 않는다. 즉 원격 계층은 CLI 프레임워크에 독립적이며, 오류를 `RuntimeError`/`requests.HTTPError`로 올려 보내고 CLI 계층이 `click.ClickException`으로 변환한다.
- `olbrowserlogin`은 `olsync.py`에서 **함수 안에서 지연 import**된다(`login_handler()`). 로그인하지 않는 실행 경로에서 브라우저 관련 코드를 불러오지 않기 위한 구조다.

### 3.3 이중 import 경로

`olsync.py`와 `login_handler()`는 다음 형태를 쓴다.

```python
try:
    from olsync.olclient import OverleafClient
except ImportError:
    from olclient import OverleafClient
```

설치된 패키지(`olsync.olclient`)로도, 소스 디렉터리 안에서 스크립트로 직접 실행해도(`olclient`) 동작하도록 하기 위한 장치다.

---

## 4. 컴포넌트와 책임

### 4.1 `olsync/olsync.py` — CLI 및 동기화 정책

| 책임 | 근거 함수 |
|---|---|
| 명령행 파싱, 옵션 검증 | `main`, `login`, `list_projects`, `download_pdf` |
| 인증 파일 읽기/쓰기와 형식 검증 | `load_auth_store`, `save_auth_store` |
| 클라이언트 조립(서버 URL·TLS 검증 여부 결정) | `make_client` |
| 로컬 파일 집합 산출(`.olignore` 적용) | `olignore_keep_list` |
| 원격 파일 집합 산출(zip 엔트리 검증) | `safe_zip_file_names` |
| 동기화 계획 수립과 실행 | `sync_func` |
| 진행 표시와 오류 메시지 통일 | `execute_action` |
| 경로 탈출 방지 | `safe_relative_path`, `write_file`, `delete_file` |

설계상 중요한 점은 **`sync_func`가 네트워크도 파일시스템도 직접 건드리지 않는다**는 것이다. `content_equal`, `local_is_newer`, `download`, `upload`, `delete_local`, `delete_remote`를 전부 콜백으로 받는다. 그래서 동기화 규칙 전체를 네트워크 없이 단위 테스트할 수 있고, 실제로 `tests/test_olsync.py::SyncPlanTests`가 그렇게 한다.

### 4.2 `olsync/olclient.py` — Overleaf 웹 클라이언트

`OverleafClient` 하나가 Overleaf 프런트엔드가 사용하는 비공개 엔드포인트를 감싼다. 상태는 `requests.Session`(쿠키 보관), CSRF 토큰 문자열, 베이스 URL, TLS 검증 플래그, 타임아웃뿐이다.

책임 경계:

- URL 조립과 HTTP 호출
- 응답이 로그인 페이지로 리다이렉트되었는지 판별해 세션 만료를 즉시 오류로 전환
- Socket.IO 0.9 계열 프로토콜을 최소한으로 구현해 프로젝트 파일 트리 수신
- 프로젝트 경로 문자열 정규화·검증
- 폴더 자동 생성

이 클래스는 로컬 파일시스템에 쓰지 않는다. 유일한 예외가 `upload_file()`이며, 업로드할 파일을 **읽기 전용으로** 연다.

### 4.3 `olsync/olbrowserlogin.py` — 브라우저 로그인

비밀번호를 코드가 절대 보지 않는다는 원칙을 구현한다. 자세한 내용은 §8.

### 4.4 `olsync/__init__.py`

docstring과 `__version__ = "1.3.0"`만 있다. 주의: CLI의 `--version`은 이 상수를 읽지 않고 `click.version_option(package_name="overleaf-sync")`로 **설치된 배포판 메타데이터**를 읽는다. 즉 설치 없이 소스에서 바로 실행하면 `--version`은 배포판을 찾지 못한다.

---

## 5. 외부 인터페이스 (Overleaf 엔드포인트)

`OverleafClient.__init__`에서 조립되는 URL과 실제 사용처다. `{}`는 프로젝트 ID 등이 채워지는 자리다.

| 용도 | 메서드·경로 | 사용 함수 |
|---|---|---|
| 프로젝트 목록(우선) | `POST /api/project` | `all_projects` |
| 프로젝트 목록(폴백) | `GET /project` (HTML `<meta>` 파싱) | `_projects_from_dashboard` |
| 프로젝트 zip 내려받기 | `GET /project/{}/download/zip` | `download_project` |
| 파일 업로드 | `POST /project/{}/upload?folder_id=…` | `upload_file` |
| 폴더 생성 | `POST /project/{}/folder` | `create_folder` |
| 텍스트 문서 삭제 | `DELETE /project/{}/doc/{}` | `delete_file` |
| 바이너리 파일 삭제 | `DELETE /project/{}/file/{}` | `delete_file` |
| 컴파일 요청 | `POST /project/{}/compile?enable_pdf_caching=true` | `download_pdf` |
| PDF 내려받기 | `GET /download/project/{}/build/{}/output/{}` 등 3가지 경로 | `download_pdf` |
| Socket.IO 핸드셰이크 | `GET /socket.io/1/` | `_socket_handshake` |
| 파일 트리(WebSocket) | `ws(s)://…/socket.io/1/websocket/{sid}` | `_project_infos_via_websocket` |
| 파일 트리(폴링 폴백) | `GET/POST /socket.io/1/xhr-polling/{sid}` | `_project_infos_via_polling` |
| 로그인 페이지 | `GET /login` (브라우저가 연다) | `olbrowserlogin.login` |

`self._login_url`은 `__init__`에서 만들어지지만 **어디에서도 읽히지 않는다**(미사용, §12.1).

이 목록이 곧 이 도구의 취약 지점이다. Overleaf가 위 경로·페이로드·마크업 중 하나라도 바꾸면 해당 기능이 깨진다. 그래서 코드는 세 군데에서 **폴백**을 둔다: 프로젝트 목록(API → 대시보드 HTML), 파일 트리(WebSocket → xhr-polling), 대시보드 마크업(`ol-prefetchedProjectsBlob` → `ol-projects`).

---

## 6. 동기화 흐름

### 6.1 기본 실행 순서 (`ols`, 서브커맨드 없음)

```text
1. 옵션 상호배타 검증
   --local-only 와 --remote-only 동시 사용 → UsageError
   --force 를 단방향 없이 사용 → UsageError
2. 인증 파일 로드 (현재 작업 디렉터리 기준으로 경로 해석)
3. OverleafClient 조립 (서버 URL·TLS 검증 여부 결정)
4. 동기화 디렉터리로 chdir. 이후 모든 상대 경로의 기준이 이 디렉터리다.
5. 프로젝트 이름 결정: --name 이 있으면 그 값, 없으면 디렉터리 이름
6. get_project(name)          → 프로젝트 메타데이터 (없으면 실패)
7. download_project(id)       → zip 바이트 → 메모리에서 ZipFile 열기
8. get_project_infos(id)      → 파일 트리 (dry-run 이거나 remote-only 면 생략)
9. 원격 파일 집합 = zip 엔트리 이름(디렉터리 제외, 경로 검증 통과분)
   로컬 파일 집합 = olignore_keep_list()
   remote_mtime  = project["lastUpdated"] 를 epoch 초로 변환한 단일 값
10. sync_func(...) 로 계획 수립 → 출력 → (dry-run 이 아니면) 실행
11. finally 에서 zip 아카이브 close
```

8단계의 조건이 중요하다. 파일 트리는 **업로드와 원격 삭제에만** 필요하다. 그래서 `dry_run`이거나 `remote_only`이면 아예 요청하지 않는다. WebSocket이 막힌 환경에서도 `--remote-only`와 `--dry-run`은 동작하도록 만든 설계다. 이 두 경우 `project_infos`는 `None`이 되고, 그 상태에서 업로드·원격삭제가 호출되면 `RuntimeError("Project details are unavailable")`로 방어된다. 계획 로직상 그 조합은 발생하지 않는다(원격 삭제는 `--local-only`에서만 생기고, `--local-only`는 `remote_only`가 아니므로 트리를 받는다).

### 6.2 결정 규칙

`sync_func`는 `sorted(remote_files | local_files)`를 순회하며 파일마다 아래 순서로 판정한다. 위에서부터 먼저 걸리는 규칙이 이긴다.

```text
1) 원격에만 있음   → local-only 면 "질문", 아니면 DOWN
2) 로컬에만 있음   → remote-only 면 "질문", 아니면 UP
3) 내용이 같음     → SAME (아무것도 안 함)
4) force + local-only   → UP
5) force + remote-only  → DOWN
6) 로컬이 더 최신  → remote-only 면 SKIP, 아니면 UP
7) local-only      → SKIP (원격이 더 최신)
8) 그 외           → DOWN
```

정리한 표(실제 코드를 실행해 확인한 결과와 일치한다):

| 상황 | 기본(양방향) | `-r` remote-only | `-l` local-only |
|---|---|---|---|
| 원격에만 존재 | DOWN | DOWN | ASK(원격 삭제 여부) |
| 로컬에만 존재 | UP | ASK(로컬 삭제 여부) | UP |
| 내용 동일 | SAME | SAME | SAME |
| 다름, 로컬이 최신 | UP | SKIP | UP |
| 다름, 원격이 최신 | DOWN | DOWN | SKIP |
| 다름 + `--force` | (사용 불가) | DOWN | UP |

`--force`는 6~8번 규칙, 즉 시간 비교만 무력화한다. 1·2번 규칙(한쪽에만 있는 파일)에는 영향을 주지 않으므로 **`--force`를 줘도 삭제는 자동으로 일어나지 않고 여전히 질문한다**. 삭제를 되돌릴 수 없다는 점을 고려한 의도적 비대칭이다.

### 6.3 실행 순서와 출력

계획 수립 후, `dry_run`이 아니면 질문을 먼저 전부 받고(대화형 프롬프트), 그다음 요약을 출력하고, 마지막에 실행한다. 실행 순서는 고정이다.

```text
download → upload → delete_remote → delete_local
```

다운로드를 업로드보다 먼저 하는 이유는, 업로드가 원격 `lastUpdated`를 갱신해 같은 실행 안에서 시간 기준을 흔드는 일을 피하기 위해서다(계획은 이미 확정되어 있으므로 판정에는 영향이 없지만, 중간 실패 시 남는 상태가 더 예측 가능해진다).

출력 태그는 `DOWN`, `UP`, `ASK`(dry-run에서만), `SKIP`, `DEL`, `SAME`이다. `SAME`은 파일 이름을 나열하지 않고 개수만 출력한다.

각 작업은 `run()` 래퍼를 거친다. 콜백이 예외를 던지거나 **`False`를 반환하면** 실패로 간주해 `click.ClickException`으로 변환한다. `False` 반환도 실패로 처리하는 것은 회귀 테스트(`test_failed_callback_is_not_reported_as_success`)로 고정되어 있다. 실패가 발생하면 그 즉시 예외가 올라가므로 **남은 작업은 실행되지 않는다**(부분 적용 상태로 종료).

### 6.4 반환값

`sync_func`는 `download`, `upload`, `prompt`, `skipped`, `delete_local`, `delete_remote`, `unchanged` 일곱 키를 가진 딕셔너리를 돌려준다. CLI는 이 값을 쓰지 않지만 테스트가 이 구조에 의존한다. 라이브러리로 쓸 때의 확장점이기도 하다.

---

## 7. 충돌 처리 모델과 그 한계

### 7.1 비교 기준

- **내용 비교**: 로컬 파일 바이트와 zip 안 해당 엔트리 바이트를 **완전 일치**로 비교한다. 해시가 아니라 바이트 비교이며, 줄바꿈 정규화 같은 관용은 전혀 없다.
- **시간 비교**: 로컬은 파일별 `os.path.getmtime()`, 원격은 **프로젝트 전체의 `lastUpdated` 단일 값**이다. 원격 파일별 수정 시각은 쓰지 않는다.

### 7.2 여기서 나오는 구조적 성질

1. **원격 한 파일만 고쳐도 원격 전체가 "최신"이 된다.** 공동 저자가 원격에서 파일 하나를 건드리면 `lastUpdated`가 갱신되고, 그 시각보다 오래된 모든 로컬 파일은 "원격이 더 최신"으로 판정된다. 내용이 같은 파일은 3번 규칙에서 걸러지므로 실제 피해는 "양쪽이 모두 바뀐 파일"에 한정되지만, 그 경우 로컬 변경이 조용히 덮어써진다.
2. **다운로드한 파일의 mtime을 원격 시각으로 맞춘다.** `write_file(..., mtime=remote_mtime)`가 `os.utime`으로 다운로드 파일의 수정 시각을 `lastUpdated`와 같게 만든다. 그래서 다음 실행에서 `getmtime > remote_mtime`이 거짓이 되어 방금 받은 파일이 곧바로 되올라가는 왕복(ping-pong)을 막는다. 이 도구에서 가장 미묘한 설계 결정 중 하나다.
3. **업로드 직후에는 로컬이 "구식"이 된다.** 업로드하면 원격 `lastUpdated`가 현재 시각으로 갱신되지만 로컬 mtime은 그대로다. 다음 실행에서 그 파일의 내용이 zip과 조금이라도 다르면(예: 서버 측 줄바꿈·마지막 개행 처리 차이) "원격이 최신"으로 판정되어 로컬이 덮어써진다. 내용이 정확히 같으면 3번 규칙에서 `SAME`으로 걸러지므로 문제가 없다. 이 저장소에는 서버가 텍스트 문서를 재작성하는지 검증하는 코드도 테스트도 없다.
4. **zip 반영 지연.** Overleaf에서 방금 편집한 내용이 zip 내보내기에 즉시 반영되지 않을 수 있다(README에도 명시). 이 경우 원격 최신 내용이 계획에 잡히지 않는다.

### 7.3 삭제 처리

한쪽에만 존재하는 파일은 **양방향 모드에서는 삭제 후보가 아니다.** 없는 쪽으로 복사한다. 삭제는 단방향 모드에서만, 그것도 파일마다 대화형 확인을 거쳐야 일어난다. 기본 답은 `i`(무시)다. `--dry-run`에서는 질문 자체를 하지 않고 `ASK` 줄로 표시만 한다.

원격 삭제는 파일 트리에서 이름을 찾아 문서인지 바이너리인지 판별한 뒤 서로 다른 엔드포인트를 쓴다. 트리에 없으면 오류다. 로컬 삭제는 `Path.unlink(missing_ok=True)`이므로 이미 없어도 조용히 성공한다.

---

## 8. 인증 모델

**이 문서에는 어떤 토큰·쿠키·비밀번호 값도 싣지 않는다. 아래는 형식과 흐름만 기술한다.**

### 8.1 원칙

도구는 사용자의 자격 증명(비밀번호, TOTP, SSO 응답)을 **입력받지도, 보지도, 저장하지도 않는다.** 대신 실제 브라우저를 띄워 Overleaf 공식 로그인 화면에서 사용자가 직접 로그인하게 하고, 로그인이 끝난 브라우저에서 세션 산출물만 회수한다. CAPTCHA·Google 로그인·ORCID·기관 SSO가 그대로 동작하는 이유다.

### 8.2 획득 흐름

```text
1. 브라우저 실행 파일 탐색
   OVERLEAF_SYNC_BROWSER → google-chrome → google-chrome-stable
   → chromium → chromium-browser → macOS 기본 경로 → Windows 기본 경로
2. 루프백(127.0.0.1)에 임시 포트 확보
3. 임시 프로필 디렉터리를 만들고 Chrome 을 원격 디버깅 모드로 기동,
   대상 서버의 /login 을 연다
4. 0.5초 간격으로 폴링:
   a. DevTools 대상 목록에서 "프로젝트 URL 을 연 페이지" 를 찾는다
   b. 그 페이지에서 CSRF 토큰을 담은 DOM 요소를 평가해 읽는다
   c. 브라우저 전역 대상에서 쿠키를 모두 읽는다(실패 시 페이지 대상으로 폴백)
   d. 대상 서버 호스트에 속하는 쿠키만 남긴다
   e. 쿠키가 하나라도 있으면 성공
5. 성공/타임아웃/사용자가 창을 닫음 중 하나로 종료
6. finally: 브라우저 종료(terminate → 5초 후 kill), 임시 프로필 디렉터리 삭제
```

3단계의 "프로젝트 URL"은 대시보드(`/project`)와 편집기(`/project/<id>/...`) 모두를 뜻한다. 즉 **로그인이 실제로 성공해 프로젝트 화면에 도달했을 때만** 세션을 회수한다. 로그인 페이지에 머무는 동안에는 아무것도 수집하지 않는다.

4-d의 도메인 필터가 보안상 중요하다. 브라우저 전역 쿠키 조회는 그 프로필의 모든 쿠키를 반환하므로, 대상 서버 호스트와 일치하거나 그 상위 도메인인 쿠키만 남긴다. 임시 프로필을 쓰기 때문에 실무상 다른 사이트 쿠키가 섞일 여지도 거의 없다.

### 8.3 격리 장치

- **임시 프로필**: 사용자의 평소 Chrome 프로필을 건드리지 않는다. 기존 브라우저 세션·확장·북마크와 완전히 분리되며, 종료 시 프로필 디렉터리를 통째로 지운다. 대가로 매번 새로 로그인해야 한다.
- **루프백 바인딩**: 원격 디버깅 주소를 `127.0.0.1`로 고정해 외부에서 디버깅 포트에 붙지 못하게 한다.
- **동적 포트**: 매 실행마다 OS가 비어 있는 포트를 배정한다.

### 8.4 저장 형식

저장 파일(기본 이름 `.olauth`, `--path`/`--store-path`로 변경 가능)은 다음 네 키를 가진 **JSON 객체**다.

| 키 | 형 | 의미 |
|---|---|---|
| `cookie` | object | 쿠키 이름 → 값 매핑 |
| `csrf` | string | CSRF 토큰 |
| `server` | string | 로그인에 사용한 서버 URL(끝의 `/` 제거) |
| `no_verify` | bool | TLS 인증서 검증을 끌지 여부 |

`server`와 `no_verify`를 함께 저장하기 때문에, 자체 호스팅 인스턴스를 쓰더라도 이후 명령에서 `--server`/`--no-verify`를 매번 붙일 필요가 없다. 명령행에서 준 값이 저장값을 덮어쓴다(`--no-verify`는 OR 결합이라 한 번 켜면 저장값으로 계속 켜진 채 남는다).

### 8.5 저장 방식

`save_auth_store()`는 다음을 순서대로 한다.

1. 상위 디렉터리 생성
2. **같은 디렉터리에** 임시 파일 생성(`mkstemp`)
3. 임시 파일 디스크립터에 `0600` 권한 부여
4. JSON 기록 → `flush()` → `fsync()`
5. `os.replace()`로 원자적 교체
6. 최종 경로에 다시 `0600` 적용
7. 실패하면 임시 파일 삭제

같은 디렉터리에 임시 파일을 만드는 것은 `os.replace`가 원자적이려면 같은 파일시스템이어야 하기 때문이다. 권한을 **파일에 쓰기 전에** 부여하므로 토큰이 잠깐이라도 넓은 권한으로 노출되는 창이 없다. 이 세 가지 성질(JSON임, 권한 0600임, 임시 파일이 남지 않음)은 `tests/test_olsync.py::AuthStoreTests`가 검증한다.

### 8.6 읽기 시 검증

`load_auth_store()`는 파일이 없으면 재로그인을 안내하는 메시지를, JSON 파싱에 실패하면 **"구형 pickle 형식일 수 있으니 삭제 후 재로그인"** 안내를 낸다. 이어서 `cookie`가 dict인지, `csrf`가 비어 있지 않은 문자열인지 확인한다. 형식 검증을 통과하지 못하면 네트워크 요청을 시도조차 하지 않는다.

### 8.7 pickle → JSON 전환

1.2.0까지 이 도구는 세션을 Python `pickle`로 저장했다. pickle 역직렬화는 임의 코드 실행이 가능하므로, 인증 파일이 오염되면 곧바로 코드 실행 취약점이 된다. 이 포크는 형식을 JSON으로 바꾸고 하위 호환을 **의도적으로 버렸다**. 마이그레이션 코드를 두는 대신 명확한 오류 메시지로 재로그인을 유도한다.

### 8.8 세션 만료 감지

`OverleafClient._request()`가 모든 응답을 한 번씩 검사한다. 상태 코드가 401/403이거나, 최종 URL 경로가 `/login`이면(리다이렉트 추적 후) 즉시 `RuntimeError("Overleaf authentication failed; run `ols login` again")`을 던진다. 로그인 HTML을 데이터로 오인해 파싱하는 사고를 막는 장치다. 같은 목적으로 대시보드 파서도 로그인 폼을 발견하면 "세션 만료" 오류를 낸다. 원격 삭제는 한 걸음 더 나가 `allow_redirects=False`로 보내고 리다이렉트 응답 자체를 오류로 처리한다 — 삭제가 조용히 무시되고 성공으로 보고되는 것이 가장 위험하기 때문이다.

### 8.9 저장 파일의 위험도

저장된 세션은 비밀번호와 동등한 접근 권한을 가진다. 기본 위치가 동기화 디렉터리 안(`.olauth`)이므로, 저장소는 `.gitignore`에 `.olauth`와 `.olignore`를 등록해 두었다. 그럼에도 **인증 파일은 동기화 디렉터리 밖에 두는 편이 안전하다**(`--store-path` 사용). 동기화 디렉터리 안에 두면 `.olignore` 규칙이 아니라 "숨김 파일은 업로드하지 않는다"는 규칙 덕분에 업로드는 안 되지만, 실수로 다른 도구에 딸려 들어갈 여지가 남는다.

---

## 9. 경로 안전성 모델

원격이 주는 파일 이름을 그대로 쓰면 zip slip(경로 탈출) 공격이 성립한다. 이 저장소는 같은 검증을 **두 계층에 중복으로** 둔다.

| 계층 | 함수 | 실패 시 |
|---|---|---|
| CLI/파일시스템 | `olsync.safe_relative_path` | `click.ClickException` |
| 클라이언트 | `OverleafClient._normalize_project_path` | `ValueError` |

두 함수의 검사 내용은 동일하다.

1. 백슬래시를 `/`로 치환
2. `PurePosixPath`로 파싱
3. 절대 경로면 거부
4. 구성 요소가 하나도 없으면(빈 문자열) 거부
5. 구성 요소 중 `""`, `"."`, `".."`가 있으면 거부

실제로 실행해 확인한 결과는 다음과 같다.

```text
'a/./b'        -> 'a/b'        (PurePosixPath 가 '.' 을 먼저 흡수)
'a//b'         -> 'a/b'
'a\b'          -> 'a/b'
'../x'         -> 거부
'/etc/passwd'  -> 거부
''             -> 거부
'C:/x'         -> 'C:/x'       (통과 — §12.3)
```

`.`과 `""` 검사는 `PurePosixPath`가 그 요소들을 파싱 단계에서 이미 제거하기 때문에 사실상 도달하지 않는 방어선이다. 실효 검사는 절대 경로 차단과 `..` 차단이다.

적용 지점: 원격 파일 이름은 `safe_zip_file_names()`가 zip을 읽는 즉시 검증한다. 쓰기(`write_file`)와 로컬 삭제(`delete_file`)도 각각 다시 검증한다. 로컬 파일 목록(`olignore_keep_list`)도 검증을 통과한 경로만 담는다. 즉 **어느 경로로 들어와도 최소 한 번, 대개 두 번 검증된다.**

추가로 `olignore_keep_list()`는 **심볼릭 링크를 건너뛴다.** 링크를 따라가면 `.olignore`와 경로 검증을 우회해 디렉터리 밖 내용이 올라갈 수 있기 때문이다.

---

## 10. 오류 처리와 사용자 피드백

세 단계로 나뉜다.

1. **원격 계층**은 `RuntimeError`(의미 있는 실패)와 `requests.HTTPError`(HTTP 상태 실패)를 던진다. 문구는 사용자에게 그대로 보여도 되게 작성되어 있다(예: "run `ols login` again").
2. **`execute_action()`**은 단일 작업을 스피너(`yaspin`)로 감싸고, 예외를 잡아 `OK`/`FAIL`로 표시한 뒤 `click.ClickException`으로 다시 던진다. `-v/--verbose`면 `traceback.format_exc()`를 stderr로 출력한다. **작업이 `False`를 반환해도 실패로 간주**한다 — 이 규칙 덕분에 "프로젝트를 못 찾았는데 성공으로 보고"하는 유형의 버그가 구조적으로 막힌다.
3. **`sync_func` 내부의 `run()`**은 파일별 작업에 같은 규칙을 적용하되, 실패한 파일 이름을 메시지에 넣는다.

`execute_action`은 `except Exception`으로 넓게 잡는다. 코드에 `# noqa: BLE001 - CLI boundary reports any action failure.` 주석으로 의도가 명시되어 있다. CLI 경계에서는 어떤 예외든 사람이 읽을 수 있는 실패 메시지로 바꾸는 것이 맞다는 판단이다.

---

## 11. 설계 결정과 이유

### D1. 동기화 규칙을 순수 함수로 분리

`sync_func`는 콜백만 받는다. 네트워크·파일시스템 없이 규칙 전체를 테스트할 수 있고, 규칙을 바꿀 때 I/O 코드를 건드리지 않아도 된다. 대가는 인자 13개짜리 시그니처다.

### D2. 계획을 먼저 전부 세우고 그다음 실행

파일을 순회하며 즉시 처리하지 않고, 목록 네 개(download/upload/delete_remote/delete_local)를 완성한 뒤 출력하고 실행한다. 이래야 `--dry-run`이 실제 실행과 **완전히 같은 판정 코드**를 지나면서도 부작용이 없다. dry-run 전용 분기가 판정 로직에 없다는 점이 중요하다 — dry-run 결과와 실제 실행 결과가 어긋날 수 없다.

### D3. 프로젝트 단위 타임스탬프 수용

Overleaf 비공개 엔드포인트에서 파일별 원격 수정 시각을 안정적으로 얻을 방법이 없다. 프로젝트 `lastUpdated` 하나로 근사하고, 대신 (a) 내용 비교를 시간 비교보다 **먼저** 적용해 오탐을 줄이고, (b) 다운로드 파일 mtime을 원격 시각에 맞춰 왕복을 막고, (c) `--dry-run`과 `--force`로 사용자가 최종 판단하게 한다. 정확한 충돌 해결은 Git에 맡기라는 것이 이 도구의 입장이다.

### D4. 삭제는 절대 자동화하지 않음

양방향 모드에서는 삭제를 아예 하지 않고, 단방향 모드에서도 파일마다 묻는다. 기본 답은 무시다. `--force`도 삭제에는 적용되지 않는다. 업로드·다운로드는 잘못돼도 원본이 반대쪽에 남지만 삭제는 그렇지 않다는 비대칭을 반영한 것이다.

### D5. 브라우저 위임 로그인

자격 증명을 직접 다루지 않는 대신 Chrome/Chromium과 GUI 환경을 요구한다. SSO·2FA·CAPTCHA를 도구가 따라 구현할 필요가 없고, 비밀번호 유출 위험을 제거하며, Overleaf의 로그인 흐름이 바뀌어도 이 코드는 대개 그대로 동작한다. 대가는 헤드리스 서버에서 로그인할 수 없다는 점이다(로그인만 GUI 머신에서 하고 저장 파일을 옮기면 우회 가능).

### D6. 세션 저장은 JSON + 0600 + 원자적 교체

§8.7의 pickle 문제를 없애고, 부분 기록된 손상 파일이 남지 않게 하며, 다른 사용자가 읽지 못하게 한다. 세 성질 모두 테스트로 고정되어 있다.

### D7. 폴백 3중화

비공개 엔드포인트에 의존하므로 깨질 것을 전제한다. 프로젝트 목록·파일 트리·대시보드 마크업 세 곳에 폴백을 두어, Overleaf 배포 버전이나 자체 호스팅 인스턴스 버전 차이를 흡수한다. 특히 xhr-polling 폴백은 WebSocket을 막는 기업 프록시 환경을 위한 것이다.

### D8. 경로 검증 이중화

`olclient`와 `olsync`가 서로를 신뢰하지 않고 각자 검증한다. 어느 한쪽을 라이브러리로 따로 쓰더라도 zip slip이 성립하지 않는다.

### D9. `truststore` 선택적 적용

`olsync.py` 최상단에서 `truststore.inject_into_ssl()`을 시도하되 `ImportError`는 무시한다. 성공하면 Python 번들 인증서 대신 **OS 인증서 저장소**를 쓰게 되어, 사내 CA로 서명한 자체 호스팅 인스턴스에 `--no-verify` 없이 접속할 수 있다. 없으면 조용히 기존 동작으로 돌아간다.

### D10. 상위 그룹 옵션 방식의 CLI

`ols`를 서브커맨드 없이 실행하면 동기화가 되도록 `@click.group(invoke_without_command=True)`을 쓰고, 동기화 옵션을 전부 그룹에 붙였다. 가장 흔한 동작을 가장 짧게 칠 수 있다. 대가는 §12.5의 옵션 위치 제약이다.

---

## 12. 실측한 결함·미사용 코드·문서 불일치

아래 항목은 전부 코드를 읽고, 가능한 것은 실행해 확인했다.

### 12.1 미사용 코드

| 위치 | 심볼 | 상태 |
|---|---|---|
| `olsync/olclient.py:71` | `self._login_url` | 대입만 하고 저장소 어디에서도 읽지 않음 |
| `olsync/olclient.py:83-85` | `OverleafClient.cookie` 프로퍼티 | 저장소 어디에서도(테스트 포함) 호출하지 않음. 상위 프로젝트의 로그인 흐름 잔재로 보인다 |

두 심볼 모두 제거해도 동작에 영향이 없다.

### 12.2 zip 엔트리에 백슬래시가 있으면 `KeyError`

`safe_zip_file_names()`는 `dir\file.tex` 같은 엔트리를 `dir/file.tex`로 정규화해 집합에 넣지만, 이후 `archive.read(name)`은 **정규화된 이름**으로 조회한다. 원본 엔트리 이름과 다르므로 조회에 실패한다. 실제로 재현해 확인했다.

```text
zip 엔트리 'dir\file.tex' → 집합에는 'dir/file.tex'
archive.read('dir/file.tex') → KeyError: "There is no item named 'dir/file.tex' in the archive"
```

정규화 결과를 원본 이름으로 되돌릴 매핑을 남기지 않은 것이 원인이다. ZIP 규격상 경로 구분자는 `/`이므로 Overleaf가 정상 동작하는 한 발생하지 않는 경계 사례지만, 발생하면 다운로드와 내용 비교가 모두 깨진다. 같은 이유로 **정규화 후 이름이 겹치는 엔트리는 집합에서 하나로 합쳐진다.**

### 12.3 Windows 드라이브 표기 경로가 검증을 통과

`safe_relative_path('C:/x')`는 거부되지 않고 `'C:/x'`를 그대로 돌려준다. `PurePosixPath` 기준으로는 `C:`가 그냥 첫 번째 구성 요소이기 때문이다. POSIX에서는 `C:`라는 이름의 디렉터리가 만들어질 뿐이라 탈출은 아니지만, Windows에서 이 문자열을 파일 경로로 쓰면 의미가 달라진다. 실행해 확인했다.

### 12.4 숨김 파일은 영원히 로컬 목록에 잡히지 않는다

`olignore_keep_list()`는 `glob.glob("**", recursive=True)`로 파일을 모은다. `glob`은 `.`으로 시작하는 이름을 매칭하지 않는다. 실행해 확인한 결과, 숨김 파일과 숨김 디렉터리 이하 전체가 목록에서 빠진다.

```text
디렉터리 내용: main.tex, .latexmkrc, .hid/a.tex
glob('**', recursive=True) 결과: ['main.tex']
```

의도된 동작(docstring에 "non-hidden"이라고 적혀 있다)이지만 다음 부작용이 있다.

- 원격에만 `.latexmkrc` 같은 숨김 파일이 있으면 규칙 1번에 따라 **매 실행마다 다시 다운로드된다.** 다운로드해도 로컬 목록에 잡히지 않으므로 상태가 수렴하지 않고, 그 파일에 가한 로컬 수정은 매번 조용히 덮어써진다.
- `--local-only` 모드에서는 같은 파일에 대해 **매번 원격 삭제 여부를 묻는다.**
- 숨김 파일은 `.olignore`로 제어할 수도 없다(애초에 목록에 없으므로).

### 12.5 CLI 옵션 위치 제약

동기화 옵션은 전부 `main` **그룹**에 붙어 있고, 서브커맨드가 지정되면 `main` 본문은 첫 줄에서 `return`한다. 결과적으로:

- `ols list --store-path …`처럼 서브커맨드 뒤에 옵션을 주는 방식만 유효하다. 서브커맨드마다 자기 `--store-path`/`--server`/`--no-verify`/`-v`를 따로 정의해 두었다.
- `ols --store-path … list`도 파싱은 되지만 그룹 옵션은 서브커맨드에 전달되지 않고 **무시된다.**
- 인증 파일 경로 옵션 이름이 명령마다 다르다: `ols login`은 `--path`, 나머지는 `--store-path`. 그리고 `ols`(동기화)에서 `-p/--path`는 **동기화 대상 디렉터리**를 뜻한다. 같은 이름이 다른 의미로 쓰이는 지점이므로 혼동하기 쉽다.

### 12.6 `--version`은 설치된 배포판을 요구

`click.version_option(package_name="overleaf-sync")`는 `importlib.metadata`로 배포판을 찾는다. `__init__.py`의 `__version__`(현재 `1.3.0`)을 읽지 않으므로, 설치하지 않고 소스 트리에서 직접 실행하면 `--version`이 배포판을 찾지 못한다.

### 12.7 `lastUpdated` 키 부재에 대한 방어가 없다

`main()`과 `list_projects()` 모두 `project["lastUpdated"]`를 직접 인덱싱한다. 대시보드 폴백 경로에서 이 키가 없는 마크업을 만나면 `KeyError`가 나고, `execute_action` 밖(`main`)에서 발생하므로 다듬어지지 않은 traceback으로 끝난다. 프로젝트 ID는 `get_project_id()`가 `id`/`_id` 양쪽을 받아주도록 방어하고 있는 것과 대비된다.

### 12.8 `README.md`의 출력 예시가 실제와 다르다

README의 `ols list` 예시는 성공 표시를 `✓ Projects listed.`로 적었지만, 코드는 `spinner.ok("OK ")`를 쓴다. 실제 출력 접두는 `OK`다. 같은 README의 동기화 예시(`OK Project queried.`)는 코드와 일치한다.

### 12.9 `README.md`가 다루지 않는 동작

README에 서술이 없고 코드에만 있는 사항이다(일부는 `USAGE_KO.md`에 있다).

- 숨김 파일과 심볼릭 링크는 업로드 대상에서 제외된다.
- `OVERLEAF_SYNC_BROWSER` 환경 변수로 브라우저 실행 파일을 지정할 수 있다.
- `.olignore` 패턴의 `*`는 `/`를 가로질러 매칭한다(§12.10).
- 세션 파일 형식이 JSON이며 1.2.0의 pickle 파일과 호환되지 않는다.

### 12.10 `.olignore` 패턴의 실제 의미

`fnmatch.fnmatch(relative_path, pattern)`을 쓴다. `fnmatch`는 경로를 인식하지 않으므로 **`*`가 `/`도 매칭한다.** 실행해 확인했다.

```text
fnmatch('sections/a.aux', '*.aux')  -> True   (하위 디렉터리까지 매칭)
fnmatch('out/a/b.txt',    'out/*')  -> True   (깊이와 무관하게 매칭)
```

`.gitignore`와 의미가 다르다. 반대로 `sections/` 같은 디렉터리 표기는 아무것도 매칭하지 않는다(뒤에 `*`가 필요하다).

### 12.11 로컬 포트 확보에 TOCTOU 창이 있다

`reserve_local_port()`는 포트 0으로 bind해 번호를 얻은 뒤 소켓을 **닫고** 그 번호를 Chrome에 넘긴다. 소켓을 닫은 시점부터 Chrome이 바인딩할 때까지 다른 프로세스가 그 포트를 차지할 수 있다. 실무상 문제가 되기 어려운 표준적인 관행이지만 원리적 경합은 존재한다.

### 12.12 `find_browser()`의 Windows 경로 조립

`PROGRAMFILES` 환경 변수가 없으면 후보 경로가 `Google/Chrome/Application/chrome.exe`라는 **상대 경로**가 되어 현재 작업 디렉터리 기준으로 검사된다. 실행해 확인했다. 실제 피해는 없지만 의도한 동작은 아니다.

### 12.13 실행하지 못한 검증

이 환경에는 `pip`과 서드파티 의존 패키지가 없어 `pytest`로 테스트 스위트 전체를 돌리지는 못했다. 대신 서드파티 모듈을 스텁으로 대체해 `sync_func`, `safe_relative_path`, `safe_zip_file_names`, `olignore_keep_list`, `save_auth_store`, `load_auth_store`를 **실제 소스 그대로** 실행해 §6.2·§9·§12.2·§12.3·§12.4의 수치와 결과를 확인했다. 네트워크가 필요한 경로(`OverleafClient`의 HTTP·WebSocket 호출, 브라우저 로그인)는 코드 정독으로만 확인했다.

---

## 13. 테스트 전략

`unittest` 기반이며 네트워크를 전혀 쓰지 않는다.

| 파일 | 클래스 | 무엇을 고정하는가 |
|---|---|---|
| `test_olsync.py` | `SyncPlanTests` (3) | 양방향 판정 결과, `--force`가 시간 판정을 무시함, 콜백 `False` 반환이 실패로 처리됨 |
| `test_olsync.py` | `PathSafetyTests` (2) | zip 경로 탈출 거부, `.olignore`와 심볼릭 링크 필터 |
| `test_olsync.py` | `AuthStoreTests` (1) | 저장 형식이 JSON, 권한 0600, 임시 파일 잔여 없음, 왕복 일치 |
| `test_olclient.py` | `ProjectListTests` (4) | 신·구 대시보드 마크업 파싱, archived/trashed 필터, API 실패 시 대시보드 폴백 |
| `test_olclient.py` | `MutationTests` (4) | 업로드 멀티파트 필드 형태와 CSRF 헤더, 업로드 거부가 예외가 됨, 문서/바이너리 삭제 경로 분리, 경로 탈출 거부 |
| `test_olclient.py` | `CompileTests` (1) | PDF 다운로드가 build 경로와 정확한 쿼리 파라미터를 씀 |
| `test_olclient.py` | `SocketPacketTests` (1) | `joinProjectResponse` 패킷 파싱 |
| `test_olbrowserlogin.py` | `BrowserLoginHelpersTests` (3) | 프로젝트 URL 판별, 쿠키 도메인 매칭, 브라우저 비정상 종료 시 stderr 포함 |

`requests.Session.request`를 `Mock(side_effect=[...])`로 갈아끼우는 방식이라 `OverleafClient`의 URL·헤더·페이로드가 그대로 검증된다. 테스트 이름 자체가 "현재 Overleaf 형식을 따른다"는 의도를 담고 있다(`..._uses_current_overleaf_...`). 비공개 엔드포인트를 상대하는 프로젝트에서 **요청 형태를 회귀 테스트로 고정**하는 것은 합리적인 선택이다. 엔드포인트가 바뀌면 테스트가 아니라 실사용이 먼저 깨지지만, 고쳐야 할 지점이 테스트로 명시되어 있다.

커버되지 않는 영역: `main()`의 조립 로직, WebSocket/폴링 실제 통신, 브라우저 기동, `execute_action`의 스피너 동작.

---

## 14. 확장 지점

| 하고 싶은 일 | 손대야 할 곳 |
|---|---|
| 동기화 규칙 변경 | `olsync.sync_func`의 판정 사다리 하나 |
| 파일 선택 규칙 변경 | `olsync.olignore_keep_list` |
| 새 Overleaf 엔드포인트 대응 | `OverleafClient.__init__`의 URL 템플릿 + 해당 메서드 |
| 대시보드 마크업 변경 대응 | `OverleafClient._extract_projects_from_page`의 meta 이름 목록 |
| 다른 브라우저 지원 | `olbrowserlogin.find_browser`의 후보 목록 |
| 타임아웃 조정 | `olclient.DEFAULT_TIMEOUT`(30초), `olbrowserlogin.login`의 `timeout`(600초) |
| 결과를 프로그램적으로 활용 | `sync_func`의 반환 딕셔너리 |

## 구현 구조와 검증 경로

Overleaf Two-Way Synchronization


### 실행과 구성

`pyproject.toml`, `olsync/__init__.py`, `olsync/olbrowserlogin.py`, `olsync/olclient.py`, `olsync/olsync.py`

### 코드에서 찾을 수 있는 동작

| 구현 위치 | 함수 또는 타입 |
|---|---|
| `olsync/olbrowserlogin.py` | `find_browser`, `reserve_local_port`, `is_project_url`, `domain_matches`, `cdp_call` |
| `olsync/olclient.py` | `OverleafClient`, `filter_projects`, `_extract_projects_from_page`, `__init__`, `cookie` |
| `olsync/olsync.py` | `main`, `upload`, `delete_remote`, `login`, `list_projects` |

### 소스 배치

추적 파일이 있는 주요 경로는 `olsync/`, `docs/`입니다.

### 변경 검증

관련 검사는 `tests/test_olbrowserlogin.py`, `tests/test_olclient.py`, `tests/test_olsync.py`에서 확인할 수 있습니다.

### 적용 문서

- `docs/ARCHITECTURE.md` (589행)

### 구성요소 간 처리 흐름

- `olsync/olbrowserlogin.py:111` · `collect_session` → {`read_debug_json`, `cdp_call`, `domain_matches`, `is_project_url`}
- `olsync/olsync.py:88` · `main` → {`load_auth_store`, `make_client`, `execute_action`, `get_project_id`}

### 테스트로 고정한 동작

- test_accepts_dashboard_and_editor_urls (`tests/test_olbrowserlogin.py`)
- test_cookie_domain_must_belong_to_overleaf_host (`tests/test_olbrowserlogin.py`)
- test_extracts_current_prefetched_projects_blob (`tests/test_olclient.py`)
- test_extracts_legacy_project_array (`tests/test_olclient.py`)

검토 기준 커밋은 `53120a4d3dd9ad5570dc5a0a84fdc80fe6fd83d1`입니다.
