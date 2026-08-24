# USAGE — 사용 방법

`overleaf-sync`(명령 이름 `ols`)는 로컬 디렉터리 하나와 Overleaf 프로젝트 하나를 파일 단위로 동기화한다. Overleaf 유료 플랜의 Git 연동 없이 동작하며, overleaf.com과 자체 호스팅(self-hosted) 인스턴스를 모두 지원한다.

이 문서는 **명령·옵션·동작을 소스 코드에서 확인한 내용**으로 기술한다. 인증 토큰이나 쿠키 값은 어디에도 싣지 않는다.

---

## 1. 요구 사항

| 항목 | 조건 | 확인 위치 |
|---|---|---|
| Python | 3.10 이상 | `pyproject.toml`의 `requires-python` |
| 운영체제 | Linux / macOS / Windows | 브라우저 탐색 경로가 셋 모두 포함 |
| 브라우저 | **로그인 시에만** Google Chrome 또는 Chromium 필요 | `olbrowserlogin.find_browser()` |
| 디스플레이 | **로그인 시에만** GUI 환경 필요 | 실제 브라우저 창을 띄운다 |
| 네트워크 | HTTPS + WebSocket. WebSocket이 막히면 xhr-polling으로 자동 폴백 | `OverleafClient.get_project_infos()` |

로그인 이후의 동기화·목록 조회·PDF 내려받기에는 브라우저도 GUI도 필요 없다. 헤드리스 서버에서 쓰려면 **GUI 머신에서 로그인해 만든 세션 파일을 서버로 안전하게 옮기면** 된다.

의존 패키지는 8개다: `requests`, `urllib3`, `beautifulsoup4`, `yaspin`, `python-dateutil`, `click`, `websocket-client`, `truststore`. 설치 시 자동으로 함께 설치된다.

---

## 2. 설치

### 2.1 pipx (권장)

```bash
pipx install "git+https://github.com/33modeling/overleaf-sync.git"
ols --version
```

이미 설치되어 있고 최신으로 갱신하려면:

```bash
pipx install --force "git+https://github.com/33modeling/overleaf-sync.git"
```

### 2.2 가상환경

```bash
python3 -m venv ~/.local/share/overleaf-sync-venv
~/.local/share/overleaf-sync-venv/bin/pip install --upgrade pip
~/.local/share/overleaf-sync-venv/bin/pip install \
  "git+https://github.com/33modeling/overleaf-sync.git"
~/.local/share/overleaf-sync-venv/bin/ols --version
```

이 경우 이후 예시의 `ols`를 `~/.local/share/overleaf-sync-venv/bin/ols`로 바꿔 실행한다.

### 2.3 개발용 설치 (코드를 고칠 때)

```bash
git clone https://github.com/33modeling/overleaf-sync.git
cd overleaf-sync
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/ols --version
```

### 2.4 PyPI 패키지에 관한 주의

PyPI의 `overleaf-sync`는 이 포크가 아니라 상위(upstream) 프로젝트의 구버전이다. 현행 Overleaf 웹 애플리케이션에 맞춘 수정은 이 저장소에만 있으므로 **GitHub에서 직접 설치**해야 한다.

### 2.5 테스트 실행

```bash
python -m pytest            # 또는
python -m unittest discover -s tests
```

테스트는 네트워크를 쓰지 않는다. `pytest`가 없으면 `pip install pytest`가 필요하다.

---

## 3. 인증 설정

### 3.1 개념

이 도구는 **비밀번호를 입력받지 않는다.** 대신 임시 프로필로 브라우저를 띄워 Overleaf 공식 로그인 화면을 열고, 사용자가 평소 방식(이메일+비밀번호, Google, ORCID, 기관 SSO, 2단계 인증, CAPTCHA)으로 직접 로그인하게 한다. 로그인이 끝나 프로젝트 화면에 도달하면 그때 세션 쿠키와 CSRF 토큰만 회수해 로컬 파일에 저장한다.

저장 파일은 다음 네 항목을 담은 JSON이다. **값은 이 문서에 싣지 않는다.**

| 키 | 내용 |
|---|---|
| `cookie` | 세션 쿠키(이름 → 값 매핑) |
| `csrf` | CSRF 토큰 |
| `server` | 로그인에 사용한 서버 URL |
| `no_verify` | TLS 인증서 검증을 끌지 여부 |

파일 권한은 `0600`(소유자만 읽기·쓰기)으로 설정되고, 기록은 임시 파일 → `fsync` → 원자적 교체 순으로 이루어진다.

### 3.2 로그인 절차

```bash
mkdir -p ~/.config/overleaf-sync
ols login --path ~/.config/overleaf-sync/session.json
```

진행 순서:

1. 임시 프로필로 Chrome/Chromium 창이 새로 뜨고 Overleaf 로그인 페이지가 열린다.
2. 평소 방식으로 로그인한다.
3. 프로젝트 목록(`/project`) 또는 편집기(`/project/<id>/...`) 화면에 도달하면 도구가 이를 감지한다.
4. 세션 쿠키와 CSRF 토큰을 회수하고 브라우저를 자동 종료한 뒤 임시 프로필을 삭제한다.
5. 지정한 경로에 JSON 세션 파일이 `0600` 권한으로 저장된다.

제한 시간은 **10분(600초)**이다. 그 안에 프로젝트 화면에 도달하지 못하면 타임아웃으로 실패한다. 창을 그냥 닫으면 "Login failed. Please try again."으로 끝난다.

### 3.3 자체 호스팅 인스턴스

```bash
ols login --server https://overleaf.example.com \
          --path ~/.config/overleaf-sync/example.json
```

사설 CA·자체 서명 인증서라 TLS 검증에 실패한다면:

```bash
ols login --server https://overleaf.example.com --no-verify \
          --path ~/.config/overleaf-sync/example.json
```

`--server`와 `--no-verify`는 세션 파일에 함께 저장되므로, 이후 명령에서는 다시 지정하지 않아도 된다.

`--no-verify`를 쓰기 전에, 사내 CA 인증서가 OS 인증서 저장소에 설치되어 있는지 먼저 확인하는 편이 좋다. 이 도구는 `truststore`가 설치되어 있으면 OS 저장소를 사용하므로, 그것만으로 해결되는 경우가 많다.

### 3.4 세션 파일 위치 정하기

기본값은 **현재 디렉터리의 `.olauth`**다. 다만 다음 이유로 동기화 디렉터리 밖(예: `~/.config/overleaf-sync/`)에 두기를 권한다.

- 세션 파일은 비밀번호와 동등한 접근 권한을 가진다.
- 여러 프로젝트를 동기화할 때 파일 하나를 공유할 수 있다.
- 실수로 백업·아카이브·전송에 딸려 들어갈 여지를 줄인다.

동기화 디렉터리 안에 두더라도 업로드되지는 않는다. 숨김 파일은 업로드 대상에서 제외되기 때문이다. 저장소의 `.gitignore`에도 `.olauth`가 등록되어 있다.

### 3.5 재로그인

세션은 만료된다. 만료되면 명령이 다음 메시지로 실패한다.

```text
Overleaf authentication failed; run `ols login` again
Overleaf session expired; run `ols login` again
```

같은 경로로 다시 로그인하면 기존 파일을 덮어쓸지 묻는다. `y`를 입력한다.

```bash
ols login --path ~/.config/overleaf-sync/session.json
```

### 3.6 구버전(1.2.0) 세션 파일

1.2.0까지는 세션을 Python `pickle`로 저장했다. 이 포크는 보안상 JSON만 지원하며 자동 변환을 하지 않는다. 다음 메시지가 나오면 기존 파일을 지우고 다시 로그인한다.

```text
The session file is invalid or uses the legacy pickle format.
Delete it and run `ols login` again.
```

---

## 4. 명령 개요

```text
ols [동기화 옵션]        서브커맨드 없이 실행하면 동기화
ols login    [옵션]      브라우저 로그인, 세션 저장
ols list     [옵션]      프로젝트 목록 조회
ols download [옵션]      원격 컴파일 후 PDF 내려받기
```

### 옵션 위치에 관한 중요한 제약

동기화 옵션은 최상위 그룹에 붙어 있고, **서브커맨드를 쓰면 그룹 옵션은 무시된다.** 서브커맨드용 옵션은 반드시 서브커맨드 **뒤**에 적어야 한다.

```bash
ols list --store-path ~/.config/overleaf-sync/session.json    # 올바름
ols --store-path ~/.config/overleaf-sync/session.json list    # 옵션이 무시됨
```

세션 파일 경로 옵션 이름이 명령마다 다르다는 점도 주의한다.

| 명령 | 세션 파일 옵션 | 비고 |
|---|---|---|
| `ols login` | `--path` | |
| `ols` (동기화) | `--store-path` | 여기서 `-p/--path`는 **동기화 디렉터리**를 뜻한다 |
| `ols list` | `--store-path` | |
| `ols download` | `--store-path` | 내려받을 위치는 `--download-path` |

---

## 5. `ols` — 동기화

```text
ols [-l/--local-only] [-r/--remote-only] [-n/--name NAME]
    [--store-path PATH] [-p/--path DIR] [-i/--olignore PATH]
    [-d/--dry-run] [--force] [--server URL] [--no-verify] [-v/--verbose]
```

| 옵션 | 기본값 | 의미 |
|---|---|---|
| `-l, --local-only` | 꺼짐 | 로컬 → Overleaf 한 방향 |
| `-r, --remote-only` | 꺼짐 | Overleaf → 로컬 한 방향 |
| `-n, --name` | 디렉터리 이름 | Overleaf 프로젝트 이름(완전 일치, 대소문자 구분) |
| `--store-path` | `.olauth` | 세션 파일 경로 |
| `-p, --path` | `.` | 동기화할 로컬 디렉터리(존재해야 함) |
| `-i, --olignore` | `.olignore` | 제외 규칙 파일(동기화 디렉터리 기준) |
| `-d, --dry-run` | 꺼짐 | 계획만 출력, 아무것도 바꾸지 않음 |
| `--force` | 꺼짐 | 단방향에서 시간 판정을 무시하고 덮어씀 |
| `--server` | 세션 파일 값 | 서버 URL |
| `--no-verify` | 세션 파일 값 | TLS 검증 끄기 |
| `-v, --verbose` | 꺼짐 | 실패 시 traceback 출력 |

`--local-only`와 `--remote-only`를 함께 주면 오류다. `--force`를 단방향 없이 주어도 오류다.

### 5.1 동작 규칙

파일마다 아래 표대로 판정한다(코드를 실행해 확인한 결과).

| 상황 | 기본(양방향) | `-r` remote-only | `-l` local-only |
|---|---|---|---|
| Overleaf에만 있음 | 다운로드 | 다운로드 | **질문**(원격 삭제?) |
| 로컬에만 있음 | 업로드 | **질문**(로컬 삭제?) | 업로드 |
| 내용이 동일 | 아무것도 안 함 | 아무것도 안 함 | 아무것도 안 함 |
| 다름, 로컬이 최신 | 업로드 | 건너뜀 | 업로드 |
| 다름, 원격이 최신 | 다운로드 | 다운로드 | 건너뜀 |
| 다름 + `--force` | 사용 불가 | 다운로드 | 업로드 |

핵심 성질 세 가지.

1. **내용 비교가 시간 비교보다 먼저다.** 바이트가 완전히 같으면 시간과 무관하게 아무 일도 일어나지 않는다.
2. **양방향 모드는 절대 삭제하지 않는다.** 한쪽에만 있는 파일은 반대쪽으로 복사된다.
3. **`--force`도 삭제는 자동화하지 않는다.** 시간 판정만 무력화한다. 삭제는 언제나 파일마다 묻는다.

### 5.2 시간 비교의 한계

로컬은 파일별 수정 시각을 쓰지만, **원격은 프로젝트 전체의 최종 수정 시각 하나**를 쓴다. Overleaf 비공개 엔드포인트에서 파일별 원격 수정 시각을 얻을 수 없기 때문이다. 그래서:

- 공동 저자가 원격에서 파일 **하나**만 고쳐도 원격 전체가 "최신"으로 판정된다. 내용이 같은 파일은 걸러지므로 실제 영향은 "양쪽 모두 바뀐 파일"에 한정되지만, 그 파일의 로컬 변경은 조용히 덮어써진다.
- 이 도구는 병합을 하지 않는다. **양쪽에서 같은 파일을 동시에 편집하지 않는 것**이 유일한 안전 대책이다.
- 정확한 이력 관리는 로컬 Git에 맡기고, 이 도구는 전송 수단으로만 쓰는 것이 안전하다.

### 5.3 출력 읽는 법

```text
OK Project queried.
OK Project downloaded.
OK Project details queried.

local <-> remote
  DOWN  sections/introduction.tex
  UP    sections/conclusion.tex
  ASK   scratch.tex  (only on remote)
  SKIP  main.tex  (remote project is newer)
  DEL   old.tex  (remote)
  SAME  36 file(s)
```

| 태그 | 뜻 |
|---|---|
| `DOWN` | Overleaf → 로컬 다운로드 |
| `UP` | 로컬 → Overleaf 업로드 |
| `ASK` | 반대편에만 있어 삭제 여부를 물어야 함(**`--dry-run`에서만 표시**) |
| `SKIP` | 시간 판정으로 건너뜀. 괄호 안이 사유 |
| `DEL` | 사용자가 `d`로 확인한 삭제. 괄호 안이 대상 쪽 |
| `SAME` | 내용이 동일한 파일 개수(이름은 나열하지 않음) |

첫 세 줄은 진행 단계 표시다. `Project details queried.`는 파일 트리 조회로, **업로드나 원격 삭제가 필요할 때만** 수행된다. `--dry-run`이나 `--remote-only`에서는 이 단계가 생략된다.

실행 순서는 **다운로드 → 업로드 → 원격 삭제 → 로컬 삭제**로 고정이다. 도중에 하나라도 실패하면 그 자리에서 중단되고 나머지는 수행되지 않는다.

### 5.4 삭제 질문 응답

단방향 모드에서 한쪽에만 있는 파일마다 다음을 묻는다.

```text
<scratch.tex> exists on remote but not locally.
[d]elete from remote or [i]gnore? [i]:
```

- `d` — 해당 쪽에서 삭제한다.
- `i` — 무시한다. **기본값**이므로 Enter만 눌러도 된다.

확신이 없으면 Enter를 눌러 넘기고, 나중에 양쪽 상태를 확인한 뒤 다시 실행한다.

### 5.5 사용 예

프로젝트 이름이 디렉터리 이름과 같은 경우, 계획 확인 후 실행:

```bash
cd ~/work/my-paper
ols --dry-run --store-path ~/.config/overleaf-sync/session.json
ols           --store-path ~/.config/overleaf-sync/session.json
```

디렉터리와 이름이 다르고, 다른 곳에서 실행하는 경우:

```bash
ols --name "My Thesis" \
    --path ~/work/repo/paper \
    --store-path ~/.config/overleaf-sync/session.json \
    --dry-run
```

공동 저자의 Overleaf 변경만 가져오기:

```bash
ols --remote-only --dry-run --store-path ~/.config/overleaf-sync/session.json
ols --remote-only           --store-path ~/.config/overleaf-sync/session.json
```

로컬을 기준본으로 삼아 Overleaf를 덮어쓰기(**반드시 dry-run으로 먼저 확인**):

```bash
ols --local-only --force --dry-run --store-path ~/.config/overleaf-sync/session.json
ols --local-only --force           --store-path ~/.config/overleaf-sync/session.json
```

---

## 6. `.olignore` — 업로드 제외 규칙

동기화 디렉터리에 `.olignore` 파일을 두면 로컬 파일 목록에서 해당 파일을 제외한다. `-i/--olignore`로 다른 경로를 지정할 수 있다.

### 6.1 문법

- 한 줄에 패턴 하나
- 빈 줄과 `#`으로 시작하는 줄은 무시
- 패턴은 Python `fnmatch` 문법이며 **동기화 디렉터리 기준 상대 경로 전체**와 비교한다

### 6.2 `.gitignore`와 다른 점 (실측)

`fnmatch`는 경로를 인식하지 않으므로 `*`가 `/`도 매칭한다. 실행해 확인한 결과다.

```text
'*.aux'  는 'sections/a.aux' 도 매칭한다   (하위 디렉터리까지)
'out/*'  는 'out/deep/x.txt' 도 매칭한다   (깊이 무관)
'sections/' 는 아무것도 매칭하지 않는다     (디렉터리 표기 미지원)
```

디렉터리를 통째로 제외하려면 반드시 `이름/*` 형태로 쓴다.

### 6.3 LaTeX 프로젝트 예시

```gitignore
*.aux
*.bbl
*.blg
*.fdb_latexmk
*.fls
*.log
*.out
*.pdf
*.synctex.gz
*.toc
*.zip
_minted-*
build/*
out/*
```

`*.bbl`을 제외할지는 상황에 따라 다르다. Overleaf에서 컴파일할 때 `.bib`로부터 새로 만들 수 있으면 제외해도 되고, 학회 제출본처럼 `.bbl`을 고정해야 하면 올려야 한다.

### 6.4 `.olignore`와 무관하게 항상 제외되는 것 (실측)

| 대상 | 이유 |
|---|---|
| 숨김 파일·디렉터리(`.`으로 시작) | 파일 수집에 `glob('**')`을 쓰는데 `glob`은 점으로 시작하는 이름을 매칭하지 않는다 |
| 심볼릭 링크 | 링크를 따라가면 디렉터리 밖 내용이 올라갈 수 있어 명시적으로 건너뛴다 |
| 디렉터리 자체 | 파일만 대상으로 한다. 폴더는 업로드 시 필요에 따라 자동 생성된다 |

**숨김 파일에 관한 주의.** 로컬 목록에 잡히지 않으므로 업로드되지 않는 것은 물론, 원격에만 존재하는 숨김 파일(`.latexmkrc` 등)은 다음 문제를 일으킨다.

- 양방향 모드: 다운로드해도 로컬 목록에 잡히지 않아 **매 실행마다 다시 다운로드된다.** 그 파일에 가한 로컬 수정은 매번 덮어써진다.
- `--local-only`: **매 실행마다 원격 삭제 여부를 묻는다.** `i`로 넘기면 되지만 반복된다.
- `.olignore`로는 제어할 수 없다(애초에 목록에 없다).

Overleaf 프로젝트에 숨김 파일을 두지 않는 것이 가장 간단한 해결책이다.

---

## 7. `ols list` — 프로젝트 목록

```bash
ols list --store-path ~/.config/overleaf-sync/session.json
```

```text
OK Projects listed.
04/28/2026, 14:23:01 - My Thesis
03/15/2026, 09:10:44 - Conference Paper
```

- 최종 수정 시각 내림차순
- 형식은 `MM/DD/YYYY, HH:MM:SS - 프로젝트 이름`
- 보관(archived)·휴지통(trashed) 프로젝트는 제외
- 시간은 서버가 준 오프셋 그대로 표시된다

여기 나온 이름을 `--name`에 **그대로**(공백·대소문자 포함) 넣어야 한다.

옵션: `--store-path`, `--server`, `--no-verify`, `-v/--verbose`.

---

## 8. `ols download` — 컴파일된 PDF 내려받기

```bash
ols download --name "My Thesis" \
             --download-path ~/work/paper \
             --store-path ~/.config/overleaf-sync/session.json
```

동작: Overleaf에 컴파일을 요청하고, 결과물 중 첫 번째 PDF를 지정 위치에 내려받는다. 저장 파일 이름은 서버가 준 경로의 **파일명 부분만** 사용한다.

| 옵션 | 기본값 | 의미 |
|---|---|---|
| `-n, --name` | 현재 디렉터리 이름 | 프로젝트 이름 |
| `--download-path` | `.` | 저장할 디렉터리(존재해야 함) |
| `--store-path` | `.olauth` | 세션 파일 |
| `--server` / `--no-verify` / `-v` | | 공통 옵션 |

주의할 점:

- 컴파일 대상은 **Overleaf 프로젝트 설정의 Main document**다. 로컬에서 루트 문서를 지정할 수 없다.
- 컴파일 상태가 `success`가 아니면 실패한다. LaTeX 오류는 Overleaf 웹 화면에서 확인해야 한다.
- 파일을 올리자마자 이 명령을 쓰면 이전 상태로 컴파일될 수 있다. 동기화 후 잠시 기다리는 편이 안전하다.
- 로컬 검증은 이 PDF가 아니라 로컬 `latexmk` 결과로 하는 것이 빠르고 확실하다.

---

## 9. 설정 변경 지점

### 9.1 환경 변수

| 변수 | 용도 |
|---|---|
| `OVERLEAF_SYNC_BROWSER` | 로그인에 쓸 브라우저 실행 파일 경로. 자동 탐색보다 우선한다 |

```bash
export OVERLEAF_SYNC_BROWSER=/usr/bin/chromium
ols login --path ~/.config/overleaf-sync/session.json
```

지정하지 않으면 `google-chrome` → `google-chrome-stable` → `chromium` → `chromium-browser` 순으로 PATH를 뒤지고, 실패하면 macOS·Windows 기본 설치 경로를 확인한다. Firefox·Safari·Edge는 지원하지 않는다(Chrome DevTools Protocol이 필요하다).

### 9.2 세션 파일로 지속되는 설정

`ols login` 시점의 `--server`와 `--no-verify`가 세션 파일에 저장되어 이후 명령에 자동 적용된다.

- `--server`: 명령행 값이 저장값을 덮어쓴다.
- `--no-verify`: 명령행과 저장값의 **OR**다. 즉 한 번 켜서 저장하면 이후에는 플래그 없이도 계속 꺼진 검증 상태로 동작한다. 되돌리려면 `--no-verify` 없이 다시 로그인해 파일을 교체한다.

### 9.3 코드 수정이 필요한 값

명령행 옵션이 없어 소스를 고쳐야 하는 값들이다.

| 값 | 현재 | 위치 |
|---|---:|---|
| HTTP·WebSocket 타임아웃 | 30초 | `olsync/olclient.py`의 `DEFAULT_TIMEOUT` |
| 로그인 제한 시간 | 600초 | `olsync/olbrowserlogin.py`의 `login(timeout=…)` |
| 로그인 폴링 간격 | 0.5초 | `olsync/olbrowserlogin.py`의 `login` 루프 |
| 대시보드 meta 이름 | `ol-prefetchedProjectsBlob`, `ol-projects` | `OverleafClient._extract_projects_from_page` |
| 브라우저 후보 목록 | 위 §9.1 | `olbrowserlogin.find_browser` |

### 9.4 권장 디렉터리 구성

Git 저장소 전체를 Overleaf에 올리지 말고, **논문 파일만 있는 하위 디렉터리 하나**를 동기화 대상으로 삼는다.

```text
저장소/
├── src/          ← 올리지 않음
├── data/         ← 올리지 않음
└── paper/        ← 여기만 ols --path 로 지정
    ├── main.tex
    ├── references.bib
    ├── sections/
    └── .olignore
```

이렇게 하면 Overleaf 프로젝트 루트에 `main.tex`가 바로 놓이고, 코드·데이터·실험 출력은 올라가지 않는다. Overleaf 쪽에서는 Main document를 루트 `main.tex`로 지정한다.

---

## 10. 권장 작업 흐름

### 10.1 최초 설정

1. Overleaf에서 **빈 프로젝트를 새로 만든다.** 기존 프로젝트에 바로 붙이지 않는다.
2. `ols list`로 프로젝트 이름을 정확히 확인한다.
3. 동기화 디렉터리에 `.olignore`를 작성한다.
4. `ols --local-only --force --dry-run ...`으로 계획을 확인한다.
   - 소스·데이터 디렉터리가 목록에 없어야 한다.
   - `.aux`, `.log`, `.pdf` 같은 빌드 산출물이 없어야 한다.
   - 예상 못 한 `ASK`(삭제 후보)가 없어야 한다.
5. 계획이 맞으면 `--dry-run`을 빼고 실행한다.
6. Overleaf에서 Main document를 지정하고 Recompile로 확인한다.

### 10.2 일상 작업

```bash
# 1) 원격 변경 먼저 가져오기
ols --remote-only --dry-run --store-path ~/.config/overleaf-sync/session.json
ols --remote-only           --store-path ~/.config/overleaf-sync/session.json

# 2) 로컬에서 편집하고 컴파일이 통과하는지 확인
latexmk -pdf -interaction=nonstopmode -halt-on-error main.tex

# 3) 올릴 계획 확인 후 반영
ols --local-only --dry-run --store-path ~/.config/overleaf-sync/session.json
ols --local-only           --store-path ~/.config/overleaf-sync/session.json
```

원칙:

- **항상 `--dry-run`을 먼저 돌린다.**
- 로컬 컴파일이 실패하면 올리지 않는다.
- 로컬을 Git으로 관리하면 동기화 전후로 `git status`/`git diff`를 확인한다. 덮어쓰기 사고에 대한 유일한 실질적 복구 수단이다.
- 양쪽에서 같은 파일을 동시에 편집하지 않는다.

---

## 11. 문제 해결

### 로그인 창이 뜨지 않음 / "Google Chrome or Chromium is required"

Chrome/Chromium을 찾지 못한 것이다. 실행 파일 경로를 직접 지정한다.

```bash
export OVERLEAF_SYNC_BROWSER=/usr/bin/google-chrome
ols login -v --path ~/.config/overleaf-sync/session.json
```

### "Browser exited with status … before login completed."

브라우저가 로그인 전에 죽었다. 메시지 뒤에 브라우저 stderr 마지막 4000자가 함께 출력된다. 가장 흔한 원인은 GUI가 없는 환경이다.

```text
Missing X server or $DISPLAY
```

이 경우 GUI가 있는 머신에서 로그인하고 만들어진 세션 파일을 안전하게 옮긴다(파일 권한 `0600` 유지).

### 로그인했는데 창이 닫히지 않음

도구는 **프로젝트 목록 또는 편집기 화면**에 도달해야 로그인 완료로 인식한다. 로그인 후 프로젝트 목록으로 이동해 본다. 그래도 안 되면 창을 닫고 `-v`를 붙여 다시 시도한다.

### "Timed out waiting for Overleaf browser login"

10분 안에 완료되지 않았다. 다시 실행한다.

### "Persisted Overleaf session not found at …"

세션 파일 경로가 틀렸거나 아직 로그인하지 않았다. `--store-path`에 준 경로와 `ols login --path`에 준 경로가 같은지 확인한다. 상대 경로는 **현재 작업 디렉터리 기준**으로 해석된다.

### "Overleaf authentication failed" / "Overleaf session expired"

세션이 만료되었다. 재로그인한다(§3.5).

### "The session file is invalid or uses the legacy pickle format."

1.2.0 이하가 만든 pickle 파일이거나 파일이 손상되었다. 지우고 다시 로그인한다.

### "The session file does not contain valid cookies" / "… does not contain a CSRF token"

JSON은 읽혔지만 필수 키가 없거나 형식이 틀렸다. 파일을 지우고 다시 로그인한다.

### 프로젝트를 찾지 못함 ("Project '…' could not be queried.")

1. `ols list`로 정확한 이름을 확인한다. 비교는 **완전 일치, 대소문자 구분**이다.
2. `--name`에 그 이름을 따옴표로 감싸 넣는다.
3. 프로젝트가 보관/휴지통 상태면 목록에 나오지 않는다. Overleaf에서 복원한다.
4. 다른 계정으로 로그인했을 수 있다. 재로그인해 확인한다.

### "Overleaf dashboard did not contain project data"

목록 API도 대시보드 폴백도 실패했다. Overleaf가 마크업을 바꿨거나 자체 호스팅 인스턴스 버전이 다를 때 나온다. 포크를 최신으로 다시 설치해 본다.

```bash
pipx install --force "git+https://github.com/33modeling/overleaf-sync.git"
```

### "Project details could not be queried."

파일 트리(WebSocket) 조회 실패다. 업로드와 원격 삭제에만 필요하므로, 이 오류가 나도 `--remote-only`와 `--dry-run`은 동작한다. 확인 순서:

1. 재로그인한다.
2. VPN·프록시·방화벽이 WebSocket을 막는지 확인한다. 막혀 있으면 xhr-polling으로 자동 폴백하지만 둘 다 막힐 수 있다.
3. `-v`를 붙여 실제 오류를 본다.
4. `--remote-only --dry-run`으로 다운로드 경로만 따로 확인해 문제를 좁힌다.
5. 두 경로 모두 30초씩 기다리므로 최대 1분가량 걸릴 수 있다.

### 업로드 실패 ("Upload of '…' failed: …")

Overleaf가 업로드를 거부했다. 서버가 준 사유가 메시지에 실린다. 흔한 원인은 이름 충돌, 파일 크기 제한, 지원하지 않는 파일 형식이다.

### 삭제 실패 ("Overleaf redirected the delete request")

세션이 만료된 상태로 삭제를 시도한 것이다. 재로그인 후 다시 실행한다. 이 검사가 있는 이유는, 삭제가 조용히 무시되고 성공으로 보고되는 상황을 막기 위해서다.

### 같은 파일이 매번 다시 다운로드됨

두 가지를 확인한다.

1. **숨김 파일인가.** `.`으로 시작하는 파일은 로컬 목록에 잡히지 않아 매번 원격 전용 파일로 취급된다(§6.4). Overleaf 쪽에서 그 파일을 없애거나 이름을 바꾸는 것이 해결책이다.
2. **내용이 미묘하게 다른가.** 비교는 바이트 완전 일치다. 줄바꿈이나 마지막 개행 한 글자만 달라도 다른 파일로 판정된다. 로컬 파일과 Overleaf에서 내려받은 zip 안의 같은 파일을 직접 비교해 본다.

### Overleaf에서 방금 고친 내용이 반영되지 않음

Overleaf 편집 내용이 zip 내보내기에 반영되기까지 1~2분 걸릴 수 있다. 잠시 후 다시 실행한다.

### 인용이 `(?)` 또는 `(???)`로 나옴

Overleaf 프로젝트에 `.bib`와 필요한 `.bst`/`.sty`가 모두 올라갔는지, Main document가 올바른지 확인한다. `.olignore`가 필요한 파일까지 걸러내고 있지는 않은지 `--dry-run` 출력으로 점검한다. 그 뒤 Overleaf에서 Recompile from scratch를 실행한다.

### TLS 인증서 오류 (자체 호스팅)

1. 사내 CA 인증서를 OS 인증서 저장소에 설치한다. `truststore`가 설치되어 있으면 이것만으로 해결되는 경우가 많다.
2. 그래도 안 되면 `--no-verify`로 로그인한다. 이 설정은 세션 파일에 저장되어 이후에도 유지된다.

### `--version`이 동작하지 않음

버전 정보는 **설치된 배포판 메타데이터**에서 읽는다. 설치하지 않고 소스 트리에서 직접 실행하면 배포판을 찾지 못한다. `pip install -e .`로 설치한 뒤 사용한다.

### 갑자기 전부 실패함

이 도구는 Overleaf의 **비공개 웹 엔드포인트**에 의존하는 비공식 도구다. Overleaf가 내부 구조를 바꾸면 깨질 수 있다. 최신 버전으로 다시 설치하고, `-v`로 실제 오류를 확인한다.

```bash
pipx install --force "git+https://github.com/33modeling/overleaf-sync.git"
ols --version
ols --dry-run -v --store-path ~/.config/overleaf-sync/session.json
```

---

## 12. 안전 수칙 요약

1. **항상 `--dry-run`을 먼저 실행한다.** dry-run은 실제 실행과 동일한 판정 코드를 지나므로 결과가 어긋나지 않는다.
2. **처음에는 새로 만든 빈 Overleaf 프로젝트로 시험한다.**
3. **로컬은 Git으로 관리한다.** 이 도구는 이력을 남기지 않는다. 덮어쓰기 사고의 복구 수단은 Git뿐이다.
4. **세션 파일을 커밋하거나 공유하지 않는다.** 비밀번호와 동등한 권한을 가진다. 저장소 밖에 두고 권한 `0600`을 유지한다.
5. **양쪽에서 같은 파일을 동시에 편집하지 않는다.** 병합 기능이 없다.
6. **`--force`는 dry-run으로 확인한 직후에만 쓴다.**
7. **삭제 질문에 확신이 없으면 Enter(`i`)를 누른다.**
