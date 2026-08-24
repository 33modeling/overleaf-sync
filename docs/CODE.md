# CODE — 코드 구조

이 문서는 `overleaf-sync` 저장소의 모든 소스 파일을 함수 단위로 설명한다. 줄 번호는 문서 작성 시점의 소스 기준이며, 상수·페이로드·엔드포인트는 코드에서 그대로 옮긴 값이다. 인증 토큰·쿠키·비밀번호 값은 포함하지 않는다.

---

## 0. 파일 목록과 규모

직접 세어 확인했다.

```text
olsync/__init__.py            3 줄
olsync/olsync.py            609 줄   함수 21개(최상위 16 + 중첩 5)
olsync/olclient.py          456 줄   클래스 1개, 메서드 22개
olsync/olbrowserlogin.py    231 줄   함수 9개
tests/test_olclient.py      270 줄   TestCase 4개 / 테스트 10개 + 헬퍼 2개
tests/test_olsync.py        123 줄   TestCase 3개 / 테스트 6개
tests/test_olbrowserlogin.py 35 줄   TestCase 1개 / 테스트 3개
───────────────────────────────────
Python 합계               1,727 줄   (소스 1,299 + 테스트 428)
```

설정 파일: `pyproject.toml`(27), `requirements.txt`(8), `.gitignore`(117), `LICENSE`(21, MIT), `README.md`(122), `USAGE_KO.md`(408).

---

## 1. 모듈 의존 관계

```text
                    ┌────────────────────┐
                    │ olsync/olsync.py   │  CLI · 동기화 정책 · 인증 파일
                    └─────┬───────┬──────┘
        import 시점 ↓     │       │  ↓ login_handler() 안에서 지연 import
              ┌───────────┘       └────────────┐
              ▼                                ▼
  ┌────────────────────┐            ┌──────────────────────────┐
  │ olsync/olclient.py │            │ olsync/olbrowserlogin.py │
  └─────────┬──────────┘            └────────────┬─────────────┘
            │                                    │
   requests, urllib3,                     requests, websocket-client,
   websocket-client, bs4                  subprocess(Chrome), socket
```

서드파티 의존은 `pyproject.toml`의 `requires`와 `requirements.txt` 양쪽에 동일하게 8개가 적혀 있다.

| 패키지 | 버전 제약 | 사용처 |
|---|---|---|
| `requests` | `2.*` | 모든 HTTP, 쿠키 저장(`Session`) |
| `urllib3` | `>= 2` | `--no-verify` 시 InsecureRequestWarning 억제 |
| `beautifulsoup4` | `>= 4.11, < 5` | 대시보드 HTML의 `<meta>` 파싱 |
| `yaspin` | `2.*` | 진행 스피너 |
| `python-dateutil` | `~= 2.9` | `lastUpdated` ISO 8601 파싱 |
| `click` | `8.*` | CLI |
| `websocket-client` | `1.*` | Overleaf Socket.IO, Chrome DevTools Protocol |
| `truststore` | `>= 0.9` | OS 인증서 저장소 사용(선택적) |

`requires-python = ">=3.10"`. 빌드 백엔드는 `flit_core >=3.11,<4`이고, 메타데이터는 PEP 621 `[project]`가 아니라 flit 구형 테이블 `[tool.flit.metadata]`에 있다. 콘솔 스크립트는 `[tool.flit.scripts]`의 `ols = "olsync.olsync:main"` 한 개다.

---

## 2. `olsync/__init__.py` (3줄)

```python
"""Overleaf Two-Way Sync Tool"""

__version__ = "1.3.0"
```

`__version__`은 flit이 배포판 버전을 읽는 곳이다. **런타임에서 이 상수를 읽는 코드는 없다.** CLI의 `--version`은 `click.version_option(package_name="overleaf-sync")`로 설치된 배포판 메타데이터를 조회한다.

---

## 3. `olsync/olsync.py` (609줄)

### 3.1 모듈 최상단 (1-27줄)

표준 라이브러리 `fnmatch, glob, io, json, os, tempfile, traceback, zipfile`와 `pathlib.Path, pathlib.PurePosixPath`를 쓰고, 서드파티로 `click`, `dateutil.parser`, `yaspin.yaspin`을 쓴다.

```python
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass
```

import 시점에 실행된다. 성공하면 이후 모든 TLS 검증이 Python 번들 인증서 대신 **OS 인증서 저장소**를 사용한다. 사내 CA로 서명한 자체 호스팅 인스턴스를 `--no-verify` 없이 쓸 수 있게 하는 장치이며, 패키지가 없으면 조용히 넘어간다.

이어서 `OverleafClient`를 `olsync.olclient` → `olclient` 순으로 시도한다. 설치 상태와 소스 직접 실행 양쪽을 지원하기 위해서다.

### 3.2 `main()` — 그룹이자 동기화 명령 (30-179줄)

`@click.group(invoke_without_command=True)`. 서브커맨드 없이 `ols`를 치면 이 본문이 동기화를 수행하고, 서브커맨드가 있으면 102-103줄에서 즉시 `return`한다. **따라서 그룹에 붙은 옵션은 서브커맨드에 전달되지 않는다.**

그룹 옵션 12개:

| 플래그 | 파라미터명 | 기본값 | 의미 |
|---|---|---|---|
| `-l, --local-only` | `local_only` | False | 로컬 → 원격 |
| `-r, --remote-only` | `remote_only` | False | 원격 → 로컬 |
| `-n, --name` | `project_name` | `""` | Overleaf 프로젝트 이름 |
| `--store-path` | `cookie_path` | `.olauth` | 세션 파일 경로 |
| `-p, --path` | `sync_path` | `.` | 동기화 디렉터리(`exists=True, file_okay=False`) |
| `-i, --olignore` | `olignore_path` | `.olignore` | 제외 규칙 파일 |
| `-v, --verbose` | `verbose` | False | traceback 출력 |
| `--server` | `server` | `None` | 서버 URL(없으면 세션 파일의 값) |
| `--no-verify` | `no_verify` | False | TLS 검증 끄기 |
| `-d, --dry-run` | `dry_run` | False | 계획만 출력 |
| `--force` | `force` | False | 단방향에서 시간 판정 무시 |
| `--version` | — | — | 배포판 버전 |

본문 순서:

1. **104-107줄, 옵션 검증.** `local_only`와 `remote_only` 동시 지정 → `UsageError`. `force`를 단방향 없이 지정 → `UsageError`.
2. **109-111줄, 인증.** `Path(cookie_path).expanduser().resolve()`로 절대 경로화 — **`chdir` 전에** 하므로 세션 경로는 사용자가 명령을 친 디렉터리 기준이다. `load_auth_store()` → `make_client()`.
3. **113-115줄, 디렉터리 전환.** `os.chdir(sync_root)`. 이후 `.olignore`, 로컬 파일 목록, 읽기/쓰기/삭제의 모든 상대 경로 기준이 이 디렉터리다. 복원하지 않는다(1회성 CLI이므로 무해). 프로젝트 이름은 `--name` 우선, 없으면 `sync_root.name`.
4. **117-124줄, 프로젝트 조회.** `client.get_project(name)` → `get_project_id()`로 ID 추출.
5. **126-132줄, zip 내려받기.** `zipfile.ZipFile(io.BytesIO(client.download_project(project_id)))` — 디스크에 쓰지 않고 메모리에서 연다.
6. **134-142줄, 파일 트리(조건부).** `if not dry_run and not remote_only:` 일 때만 `client.get_project_infos(project_id)`를 호출한다. 업로드와 원격 삭제에만 필요하기 때문이다. 그 외에는 `project_infos = None`.
7. **144-146줄, 집합 산출.**
   - `remote_files = safe_zip_file_names(archive)`
   - `local_files = set(olignore_keep_list(olignore_path))`
   - `remote_mtime = dateutil.parser.isoparse(project["lastUpdated"]).timestamp()` — **프로젝트 전체에 대한 단일 실수 값**
8. **148-156줄, 중첩 콜백.** `upload(name)`과 `delete_remote(name)`은 `project_infos`가 `None`이면 `RuntimeError("Project details are unavailable")`을 던진다. 6단계 조건과 계획 로직상 실제로 도달하지 않는 방어선이다.
9. **158-179줄, 실행.** `sync_func(...)`에 콜백 6개를 주입하고, `finally`에서 `archive.close()`.

주입되는 콜백의 실제 구현(162-171줄):

```python
content_equal  = lambda name: Path(name).is_file() and Path(name).read_bytes() == archive.read(name)
local_is_newer = lambda name: os.path.getmtime(name) > remote_mtime
download       = lambda name: write_file(name, archive.read(name), mtime=remote_mtime)
upload         = upload            # 중첩 함수
delete_local   = delete_file       # 모듈 함수
delete_remote  = delete_remote     # 중첩 함수
```

`content_equal`은 해시가 아니라 **전체 바이트 비교**다. 파일 크기가 크면 그만큼 메모리를 쓴다. `download`가 `mtime=remote_mtime`을 넘기는 것이 다운로드→업로드 왕복을 막는 핵심이다.

### 3.3 `login()` — `ols login` (182-215줄)

옵션: `--path`(기본 `.olauth`), `--server`(기본 `https://www.overleaf.com`), `--no-verify`, `-v/--verbose`.

기존 파일이 있으면 `click.confirm("A persisted Overleaf session already exists. Replace it?")`로 묻고, 거절하면 그냥 반환한다. 이후 `click.clear()`로 화면을 지우고 `execute_action(lambda: login_handler(auth_path, server, no_verify), ...)`을 호출한다.

주의: 그룹의 세션 경로 옵션 이름은 `--store-path`인데 이 명령만 `--path`다. 그리고 그룹의 `-p/--path`는 동기화 디렉터리를 뜻한다.

### 3.4 `list_projects()` — `ols list` (218-255줄)

`@main.command(name="list")`. 함수 이름과 명령 이름이 다른 이유는 `list`가 내장 이름이기 때문이다.

내부 `query_projects()`가 `client.all_projects()`를 `lastUpdated` 내림차순으로 정렬해 한 줄씩 출력하고 `True`를 반환한다.

```python
click.echo(f"{updated.strftime('%m/%d/%Y, %H:%M:%S')} - {project['name']}")
```

출력 형식은 `MM/DD/YYYY, HH:MM:SS - 프로젝트 이름`이며, 시간대는 `isoparse` 결과를 변환 없이 그대로 쓴다(서버가 주는 오프셋 그대로).

### 3.5 `download_pdf()` — `ols download` (258-306줄)

옵션: `-n/--name`, `--download-path`(기본 `.`, `exists=True, file_okay=False`, 도움말 문자열 없음), `--store-path`, `--server`, `--no-verify`, `-v`.

`chdir`을 하지 않는다. 프로젝트 이름 기본값은 `Path.cwd().name`이다. 내부 `download_project_pdf()`는 프로젝트를 찾지 못하면 `False`를 반환해 실패로 이어지고, 찾으면 `client.download_pdf(project_id)`가 돌려준 `(file_name, content)`를 다음 경로에 쓴다.

```python
output = Path(download_path).expanduser().resolve() / Path(file_name).name
```

`Path(file_name).name`을 취하므로 서버가 준 경로에 디렉터리가 섞여 있어도 **파일명만** 사용한다(경로 탈출 방지).

### 3.6 `get_project_id(project)` (309-313줄)

`project.get("id") or project.get("_id")`. 대시보드 blob은 `id`, 소켓/구형 응답은 `_id`를 쓰기 때문에 둘 다 받는다. 없으면 `RuntimeError("Overleaf project data has no ID")`.

### 3.7 `make_client(store, server=None, no_verify=False)` (316-324줄)

```python
base_url = server or store.get("server", "https://www.overleaf.com")
verify   = not (no_verify or store.get("no_verify", False))
```

서버 URL은 **명령행 우선, 없으면 저장값, 없으면 overleaf.com**. TLS 검증은 명령행과 저장값의 **OR**이므로, 한 번 `--no-verify`로 로그인해 저장하면 이후에는 플래그 없이도 검증이 꺼진 채 유지된다.

### 3.8 `load_auth_store(path)` (327-345줄)

검증 순서와 오류 메시지:

1. 파일 없음 → `"Persisted Overleaf session not found at …  Run \`ols login --path PATH\` first."`
2. `UnicodeDecodeError`/`json.JSONDecodeError` → `"The session file is invalid or uses the legacy pickle format. Delete it and run \`ols login\` again."`
3. 최상위가 dict가 아니거나 `cookie`가 dict가 아님 → `"The session file does not contain valid cookies"`
4. `csrf`가 문자열이 아니거나 빈 문자열 → `"The session file does not contain a CSRF token"`

2번이 1.2.0 pickle 파일 사용자를 위한 안내다. 마이그레이션 코드는 없다.

### 3.9 `save_auth_store(path, store)` (348-368줄)

원자적·안전 저장 루틴이다.

```python
path.parent.mkdir(parents=True, exist_ok=True)
descriptor, temporary_path = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
os.fchmod(descriptor, 0o600)      # 쓰기 전에 권한 설정
json.dump(store, file_handle, ensure_ascii=True)
file_handle.write("\n"); file_handle.flush(); os.fsync(file_handle.fileno())
os.replace(temporary_path, path)  # 원자적 교체
os.chmod(path, 0o600)
```

- 임시 파일을 **같은 디렉터리**에 만든다 → `os.replace`가 원자적이려면 같은 파일시스템이어야 한다.
- 권한을 **내용 기록 전에** 준다 → 토큰이 넓은 권한으로 노출되는 창이 없다.
- `fsync` 후 교체 → 크래시 시 손상된 파일이 남지 않는다.
- 예외 시 디스크립터를 닫고 임시 파일을 `unlink(missing_ok=True)`한다.

실행해 확인한 결과: 최종 권한 `0o600`, 디렉터리에 `.tmp` 잔여 파일 없음.

### 3.10 `login_handler(path, base_url=..., no_verify=False)` (371-383줄)

`olbrowserlogin`을 함수 안에서 import한다(설치/소스 두 경로 모두 시도). `olbrowserlogin.login(base_url=base_url)`이 `None`을 반환하면 `False`를 돌려 실패로 만든다. 성공하면 반환된 딕셔너리에 `server`(끝의 `/` 제거)와 `no_verify`를 추가해 저장한다.

### 3.11 `safe_relative_path(value)` (386-395줄)

```python
value = str(value).replace("\\", "/")
path = PurePosixPath(value)
if path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
    raise click.ClickException(f"Unsafe project path: {value!r}")
return path.as_posix()
```

실행해 확인한 동작:

| 입력 | 결과 |
|---|---|
| `a/./b` | `a/b` |
| `a//b` | `a/b` |
| `a\b` | `a/b` |
| `../x` | 거부 |
| `sections/../../secret` | 거부 |
| `/etc/passwd` | 거부 |
| `""` | 거부 |
| `C:/x` | **`C:/x` (통과)** |

`.`과 `""` 검사는 `PurePosixPath`가 이미 제거하므로 도달하지 않는다. 실효 검사는 절대 경로와 `..`이다. `C:/x`가 통과하는 것은 POSIX 관점의 한계다.

### 3.12 `safe_zip_file_names(archive)` (398-404줄)

`archive.infolist()`를 돌며 디렉터리 엔트리를 건너뛰고, 각 이름을 `safe_relative_path()`에 통과시켜 집합으로 만든다.

**결함:** 정규화된 이름을 원본으로 되돌릴 매핑을 남기지 않는다. 엔트리 이름에 백슬래시가 있으면 집합에는 `/`로 바뀐 이름이 들어가고, 이후 `archive.read(그 이름)`이 실패한다. 재현 결과:

```text
엔트리 'dir\file.tex' → 집합 {'dir/file.tex'}
archive.read('dir/file.tex') → KeyError: "There is no item named 'dir/file.tex' in the archive"
```

같은 이유로 정규화 후 이름이 충돌하는 엔트리는 하나로 합쳐진다. ZIP 규격상 구분자는 `/`이므로 정상 Overleaf zip에서는 발생하지 않는다.

### 3.13 `delete_file(path)` (407-408줄) / `write_file(path, content, mtime=None)` (411-416줄)

둘 다 `safe_relative_path()`로 재검증한 뒤 동작한다. `delete_file`은 `unlink(missing_ok=True)`. `write_file`은 상위 디렉터리를 `mkdir(parents=True, exist_ok=True)`로 만들고 바이트를 쓴 다음, `mtime`이 주어지면 `os.utime(destination, (mtime, mtime))`로 atime·mtime을 함께 설정한다.

### 3.14 `sync_func(...)` (419-552줄) — 핵심 함수

시그니처(13개 인자):

```python
sync_func(remote_files, local_files, content_equal, local_is_newer,
          download, upload, delete_local, delete_remote,
          local_only=False, remote_only=False, verbose=False,
          dry_run=False, force=False)
```

I/O를 전혀 하지 않고 전부 콜백에 위임한다.

#### (1) 인자 검증 (434-437줄)

`local_only`와 `remote_only` 동시 참 → `ValueError`. `force`인데 단방향이 아님 → `ValueError`. CLI에서 이미 `UsageError`로 걸러지지만, 라이브러리로 직접 호출하는 경우를 위해 중복 검증한다.

#### (2) 헤더 출력 (439-445줄)

`local -> remote` / `remote -> local` / `local <-> remote` 중 하나를 출력하며, `dry_run`이면 앞에 `[dry run] `이 붙는다.

#### (3) 판정 사다리 (453-481줄)

`sorted(remote_files | local_files)` 순회. 위에서부터 먼저 걸리는 분기가 결정한다.

```python
if in_remote and not in_local:      # 원격에만
    prompt("remote") if local_only else download
elif in_local and not in_remote:    # 로컬에만
    prompt("local")  if remote_only else upload
elif content_equal(name):           # 내용 동일
    in_sync
elif force and local_only:  upload
elif force and remote_only: download
elif local_is_newer(name):
    skip("local file is newer") if remote_only else upload
elif local_only:
    skip("remote project is newer")
else:
    download
```

`content_equal`이 시간 비교보다 **먼저** 온다는 점이 중요하다. 프로젝트 단위 타임스탬프의 오탐을 대부분 여기서 흡수한다. `--force`는 시간 비교 분기(6~8번)만 무력화하고 1·2번(한쪽에만 있는 파일)에는 영향이 없다 — 그래서 `--force`로도 삭제는 자동화되지 않는다.

실제로 실행해 확인한 계획 결과:

```text
[양방향] remote={same, remote, both_localnew, both_remotenew}
         local ={same, local,  both_localnew, both_remotenew}
  download  = ['both_remotenew.tex', 'remote.tex']
  upload    = ['both_localnew.tex', 'local.tex']
  unchanged = ['same.tex']

[--local-only] remote={onlyremote, diff}, local={onlylocal, diff}, 원격이 최신
  upload  = ['onlylocal.tex']
  prompt  = [('onlyremote.tex', 'remote')]
  skipped = [('diff.tex', 'remote project is newer')]

[--remote-only] remote={onlyremote, diff}, local={onlylocal, diff}, 로컬이 최신
  download = ['onlyremote.tex']
  prompt   = [('onlylocal.tex', 'local')]
  skipped  = [('diff.tex', 'local file is newer')]
```

#### (4) 대화형 삭제 확인 (483-504줄)

`dry_run`이 아닐 때만 실행한다. `click.prompt(..., default="i", type=click.Choice(["d","i"]))`로 파일마다 묻는다.

```text
<name> exists on remote but not locally.   [d]elete from remote or [i]gnore?
<name> exists locally but not on remote.   [d]elete locally or [i]gnore?
```

기본값이 `i`이므로 Enter만 치면 아무것도 삭제되지 않는다.

#### (5) 요약 출력 (506-520줄)

순서: `DOWN` → `UP` → (`dry_run`일 때만) `ASK … (only on remote|local)` → `SKIP … (사유)` → `DEL … (remote)` → `DEL … (local)` → `SAME  N file(s)`.

들여쓰기는 공백 2칸이고 태그는 6칸 폭으로 정렬된다(`f"  DOWN  {name}"`). `SAME`은 이름을 나열하지 않고 개수만 낸다.

#### (6) 실행 (522-542줄)

```python
def run(operation, name, failure_message):
    try:
        result = operation(name)
        if result is False:
            raise RuntimeError("operation returned False")
    except Exception as error:
        if verbose:
            click.echo(traceback.format_exc(), err=True)
        raise click.ClickException(f"{failure_message}: {error}") from error
```

`False` 반환도 실패로 승격한다. 실행 순서는 **download → upload → delete_remote → delete_local**로 고정이며, 중간에 실패하면 즉시 예외가 올라가 **나머지 작업은 수행되지 않는다.** `dry_run`이면 대신 `"Dry run complete; no changes were made."`를 출력한다.

#### (7) 반환값 (544-552줄)

`{"download", "upload", "prompt", "skipped", "delete_local", "delete_remote", "unchanged"}` 일곱 키. CLI는 무시하지만 테스트와 라이브러리 사용자가 쓴다.

### 3.15 `execute_action(action, progress_message, success_message, fail_message, verbose_error_logging=False)` (555-582줄)

`yaspin(text=progress_message, color="green")` 컨텍스트 안에서 `action()`을 호출한다.

- 예외 발생 → `error`에 보관, verbose면 traceback을 stderr로, `success = False`
- `success`가 참 → `spinner.ok("OK ")`, 거짓 → `spinner.fail("FAIL ")`
- 스피너를 빠져나온 뒤 실패면 `click.ClickException(f"{fail_message}{detail}")`

`except Exception`은 `# noqa: BLE001 - CLI boundary reports any action failure.`로 의도가 명시되어 있다. **반환값이 그대로 호출자에게 전달된다** — `main()`은 이 성질을 이용해 `project` 딕셔너리와 `ZipFile` 객체를 받는다. 즉 이 함수는 "진행 표시 + 실패 승격 + 값 전달"을 겸한다.

출력 접두는 `OK`와 `FAIL`이다(`README.md`의 `ols list` 예시에 있는 `✓`는 실제 출력과 다르다).

### 3.16 `olignore_keep_list(olignore_path)` (585-605줄)

docstring: *"Return regular, non-hidden, non-symlink files not matched by .olignore."*

1. `.olignore`가 파일이면 UTF-8로 읽어, 공백만 있는 줄과 `#`로 시작하는 줄을 버리고 나머지를 `strip()`해 패턴 목록으로 만든다.
2. `glob.glob("**", recursive=True)`로 항목을 모은다.
3. 각 항목에 대해 `path.is_file()`이 아니거나 `path.is_symlink()`면 건너뛴다.
4. `safe_relative_path(path.as_posix())`로 정규화·검증한다.
5. `any(fnmatch.fnmatch(relative, pattern) for pattern in patterns)`면 제외한다.

**실측 사항 두 가지.**

(가) `glob`은 `.`으로 시작하는 이름을 매칭하지 않는다. 숨김 파일과 숨김 디렉터리 이하 전체가 목록에서 빠진다.

```text
디렉터리: main.tex, .latexmkrc, .hid/a.tex
glob('**', recursive=True) → ['main.tex']
```

부작용: 원격에만 있는 숨김 파일은 매 실행마다 다시 다운로드되고(수렴하지 않음), `--local-only`에서는 매번 원격 삭제 여부를 묻는다. `.olignore`로 제어할 수도 없다.

(나) `fnmatch`는 경로를 인식하지 않으므로 `*`가 `/`도 매칭한다.

```text
fnmatch('sections/a.aux', '*.aux') → True
fnmatch('out/a/b.txt',    'out/*') → True
```

`.gitignore`와 의미가 다르다. 실제 필터 결과를 실행해 확인했다.

```text
파일: main.tex, .latexmkrc, sections/intro.tex, sections/intro.aux, out/deep/x.txt
.olignore: "*.aux" + "out/*"
결과: ['main.tex', 'sections/intro.tex']
```

### 3.17 `if __name__ == "__main__": main()` (608-609줄)

`python olsync/olsync.py` 직접 실행 지원. 이때 §3.1의 폴백 import가 동작한다.

---

## 4. `olsync/olclient.py` (456줄)

### 4.1 모듈 상수 (16-17줄)

```python
DEFAULT_TIMEOUT = 30   # 초. 모든 HTTP 요청, WebSocket 연결/수신, 트리 대기 데드라인
PATH_SEP = "/"
```

### 4.2 `OverleafClient.__init__` (52-81줄)

인자: `cookie=None, csrf=None, base_url="https://www.overleaf.com", verify=True, timeout=DEFAULT_TIMEOUT, session=None`.

- `self._session = session or requests.Session()` — 세션 주입 가능. 테스트가 이 지점을 이용해 `session.request`를 `Mock`으로 갈아끼운다.
- `self._session.cookies.update(cookie or {})`
- `verify`가 거짓이면 `urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)`
- `base_url.rstrip("/")` 후 URL 템플릿 8개를 미리 만든다.

```python
self._login_url       = f"{base}/login"                                  # ← 미사용
self._project_url     = f"{base}/project"
self._api_project_url = f"{base}/api/project"
self._download_url    = f"{base}/project/{{}}/download/zip"
self._upload_url      = f"{base}/project/{{}}/upload"
self._folder_url      = f"{base}/project/{{}}/folder"
self._delete_doc_url  = f"{base}/project/{{}}/doc/{{}}"
self._delete_file_url = f"{base}/project/{{}}/file/{{}}"
self._compile_url     = f"{base}/project/{{}}/compile?enable_pdf_caching=true"
```

`self._login_url`은 저장소 어디에서도 읽히지 않는다(미사용 코드).

### 4.3 `cookie` 프로퍼티 (83-85줄)

`requests.utils.dict_from_cookiejar(self._session.cookies)`를 돌려준다. **저장소 전체(테스트 포함)에서 호출하는 곳이 없다.** 상위 프로젝트의 로그인 흐름 잔재로 보이는 미사용 코드다.

### 4.4 `_request(method, url, **kwargs)` (87-95줄)

모든 HTTP 호출이 통과하는 단일 관문이다.

```python
kwargs.setdefault("timeout", self._timeout)   # 30초
kwargs.setdefault("verify", self._verify)
response = self._session.request(method, url, **kwargs)

final_path = urlparse(response.url or url).path.rstrip("/")
if response.status_code in (401, 403) or final_path == "/login":
    raise RuntimeError("Overleaf authentication failed; run `ols login` again")
return response
```

리다이렉트를 따라간 **최종 URL**을 보므로, 세션 만료 시 반환되는 로그인 페이지 HTML을 데이터로 오인하지 않는다. 상태 코드 검사(`raise_for_status`)는 호출자 몫이다.

### 4.5 `_csrf_headers(**headers)` (97-100줄)

CSRF 토큰이 있으면 `X-CSRF-TOKEN` 헤더를 추가해 돌려준다. 없으면 인자를 그대로 돌려준다. 상태를 바꾸는 모든 요청(업로드·삭제·폴더 생성·컴파일·목록 POST)이 이 함수를 거친다.

### 4.6 `filter_projects(projects, more_attrs=None)` — staticmethod (23-30줄)

`archived` 또는 `trashed`가 참인 프로젝트를 제외하고, `more_attrs`의 모든 키-값이 정확히 일치하는 것만 yield한다. 이름 검색에도 이 함수가 재사용된다(`{"name": project_name}`) — 즉 **이름 비교는 완전 일치이며 대소문자를 구분한다.**

### 4.7 `_extract_projects_from_page(page_content)` — staticmethod (32-50줄)

`BeautifulSoup(page_content, "html.parser")`로 파싱한 뒤 meta 이름을 순서대로 찾는다.

1. `ol-prefetchedProjectsBlob` (현행)
2. `ol-projects` (구형)

`content` 속성을 `json.loads`한 결과가 dict면 `payload["projects"]`를, 리스트면 그대로 쓴다. 리스트가 아니면 `TypeError`.

둘 다 없으면 `<form action="…/login…">`을 찾아 있으면 `RuntimeError("Overleaf session expired; run \`ols login\` again")`, 없으면 `RuntimeError("Overleaf dashboard did not contain project data")`. 두 오류를 구분하는 것은 사용자가 "재로그인"과 "Overleaf가 바뀜"을 구별할 수 있게 하기 위해서다.

### 4.8 `all_projects()` (107-128줄)

```python
POST {base}/api/project
headers: X-CSRF-TOKEN(있으면) + Accept: application/json
json:    {"sort": {"by": "lastUpdated", "order": "desc"}}
```

- 응답이 `ok`(2xx/3xx)이고 JSON에 `projects` 리스트가 있으면 그것을 필터링해 반환한다.
- JSON 파싱 실패(`ValueError`/`AttributeError`)면 조용히 통과해 폴백으로 간다.
- `ok`가 아니고 상태 코드가 **404/405가 아니면** `raise_for_status()`로 오류를 낸다. 404/405는 "이 인스턴스에는 그 API가 없다"는 뜻으로 보고 폴백한다.
- 폴백: `_projects_from_dashboard()` → `GET {base}/project` → `raise_for_status()` → `_extract_projects_from_page(response.content)`.

### 4.9 `get_project(project_name)` (130-135줄)

`all_projects()` 결과에서 이름이 정확히 일치하는 첫 항목을 반환하고, 없으면 `None`. `None`은 `execute_action`에서 실패로 처리된다.

### 4.10 `download_project(project_id)` (137-141줄)

`GET {base}/project/{id}/download/zip` → `raise_for_status()` → `response.content`(바이트). 스트리밍하지 않으므로 프로젝트 전체가 메모리에 올라간다.

### 4.11 `create_folder(project_id, parent_folder_id, folder_name)` (143-160줄)

```python
POST {base}/project/{id}/folder
headers: X-CSRF-TOKEN
json:    {"parent_folder_id": …, "name": …}
```

응답이 dict가 아니거나 `_id`가 없으면 `RuntimeError`. 성공하면 반환 객체에 `folders`, `docs`, `fileRefs` 키를 `setdefault([])`로 채워 넣는다 — 호출자(`_resolve_folder`)가 이 폴더를 곧바로 로컬 트리 캐시에 이어 붙여 재귀 탐색하기 때문에, 서버 응답이 그 키를 생략해도 안전하도록 만드는 처리다.

### 4.12 Socket.IO 계층

Overleaf는 파일 트리(`rootFolder`)를 REST가 아니라 Socket.IO 0.9 계열 프로토콜의 `joinProjectResponse` 이벤트로 준다. 이 파일은 그 최소 부분만 구현한다.

#### `_socket_handshake(project_id)` (182-193줄)

```python
GET {base}/socket.io/1/?projectId={id}&t={밀리초 epoch}
```

응답 텍스트를 `split(":", 1)[0].strip()`해 세션 ID를 얻는다. 비어 있거나 `<`가 들어 있으면(HTML이 돌아온 경우) `RuntimeError("Could not parse the Overleaf Socket.IO handshake")`.

#### `_project_from_socket_packet(packet)` — staticmethod (162-180줄)

패킷 파싱 규칙:

- 바이트면 UTF-8(`errors="replace"`)로 디코드
- `"5:"`로 시작하지 않으면 `None`(이벤트 패킷이 아님)
- `packet[2:].lstrip(":")`을 `json.loads` — `5:::{...}` 형태의 남은 콜론을 제거
- `event["name"] != "joinProjectResponse"`면 `None`
- `args[0]`이 dict가 아니면 `RuntimeError("Overleaf returned an invalid joinProjectResponse")`
- `args[0].get("project", args[0])`을 취하고, `rootFolder`가 없으면 `RuntimeError("Overleaf project response has no file tree")`

`args[0]["project"]`와 `args[0]` 자체를 모두 허용하는 것은 서버 버전 차이를 흡수하기 위해서다.

#### `_project_infos_via_websocket(project_id, socket_id)` (195-232줄)

- URL: `wss://…` (base가 https일 때) 또는 `ws://…` + `/socket.io/1/websocket/{sid}?projectId={id}`
- 쿠키를 `"name=value; name=value"` 문자열로 만들어 `cookie=` 인자로 넘긴다
- `verify`가 거짓이면 `sslopt={"cert_reqs": ssl.CERT_NONE, "check_hostname": False}`
- `timeout=self._timeout`(30초)
- 수신 루프: 데드라인은 `time.monotonic() + 30`
  - `"7:"` 시작 → `RuntimeError("Overleaf rejected the project connection")`
  - `"2::"` 시작 → 하트비트. `"2::"`를 그대로 되돌려 보내고 계속
  - 그 외 → `_project_from_socket_packet`에 넘겨 트리가 나오면 반환
- `finally`에서 연결을 닫고, 루프를 다 돌면 `TimeoutError("Timed out while loading the Overleaf project tree")`

#### `_project_infos_via_polling(project_id, socket_id)` (234-262줄)

WebSocket이 막힌 환경(기업 프록시 등)을 위한 폴백이다.

- URL: `{base}/socket.io/1/xhr-polling/{sid}`, 쿼리 `projectId`, `t`(밀리초 epoch)
- 응답 본문을 `\ufffd`(U+FFFD)로 분할하고 **숫자만인 조각**(프레임 길이)을 버린다 — Socket.IO 0.9의 다중 패킷 프레이밍이다
- `"2::"` 패킷을 만나면 같은 URL로 `POST data="2::"`, `Content-Type: text/plain` 하트비트를 보낸다
- 트리를 얻으면 반환, 데드라인(30초) 초과 시 `TimeoutError("Timed out while polling the Overleaf project tree")`

#### `get_project_infos(project_id)` (264-271줄)

```python
socket_id = self._socket_handshake(project_id)
try:
    return self._project_infos_via_websocket(project_id, socket_id)
except (OSError, TimeoutError, websocket.WebSocketException):
    socket_id = self._socket_handshake(project_id)      # 새 세션 ID로 재핸드셰이크
    return self._project_infos_via_polling(project_id, socket_id)
```

폴백 시 **핸드셰이크를 다시 한다**. 첫 시도에서 소비된 세션 ID를 재사용하지 않기 위해서다. 최악의 경우 두 경로 모두 30초씩 기다릴 수 있다.

### 4.13 경로 정규화 `_normalize_project_path(file_name)` — staticmethod (273-283줄)

`olsync.safe_relative_path`와 검사 내용이 동일하되 예외 타입만 `ValueError`다. 클라이언트를 라이브러리로 따로 써도 경로 탈출이 성립하지 않도록 중복 방어한다. 테스트 `test_rejects_paths_outside_project`가 `../secret`, `/etc/passwd`, `sections/../../secret`을 검증한다.

### 4.14 `_resolve_folder(project_id, project_infos, file_name)` (285-308줄)

업로드 대상 폴더 ID와 basename을 구하고, 없는 중간 폴더를 만든다.

```python
root_folder = project_infos["rootFolder"][0]
folder_id   = root_folder["_id"]
parts       = file_name.split("/")
current_folders = root_folder.setdefault("folders", [])

for folder_name in parts[:-1]:
    match = 이름이 casefold() 기준으로 같은 폴더
    if match is None:
        match = self.create_folder(project_id, folder_id, folder_name)
        current_folders.append(match)      # 로컬 트리 캐시에 즉시 반영
    folder_id = match["_id"]
    current_folders = match.setdefault("folders", [])

return folder_id, parts[-1]
```

두 가지가 중요하다.

1. **폴더 이름 비교가 `casefold()`(대소문자 무시)다.** 원격에 `Sections/`가 있고 로컬이 `sections/`면 기존 폴더를 재사용한다. 대소문자만 다른 두 폴더를 따로 만들 수는 없다.
2. **새로 만든 폴더를 `project_infos` 캐시에 즉시 이어 붙인다.** 같은 실행에서 `sections/a.tex`, `sections/b.tex`를 연속 업로드해도 폴더 생성은 한 번만 일어난다.

### 4.15 `upload_file(project_id, project_infos, file_name)` (310-337줄)

```python
POST {base}/project/{id}/upload
params:  {"folder_id": folder_id}
headers: X-CSRF-TOKEN
data:    {"name": base_name}
files:   {"qqfile": (base_name, 파일객체, mime_type)}
```

MIME 타입은 `mimetypes.guess_type(base_name)[0]`이고 실패하면 `application/octet-stream`이다. 파일 필드 이름 `qqfile`은 Overleaf 프런트엔드가 쓰는 Fine Uploader 규약이다.

응답 처리:

- JSON 파싱 실패 → `RuntimeError("Overleaf upload returned a non-JSON response")`
- `payload.get("success")`가 거짓 → `RuntimeError(f"Upload of '{file_name}' failed: {reason}")`. `reason`은 `payload["error"]` 또는 기본 문구 `"server rejected the upload"`
- 성공 시 `True`

**업로드는 생성과 교체를 겸한다.** 같은 이름 파일이 있으면 Overleaf가 덮어쓴다. `tests/test_olclient.py::MutationTests`가 폼 필드 구성과 거부 시 예외 발생을 모두 고정한다.

### 4.16 `_find_folder(project_infos, file_name)` — staticmethod (339-355줄)

삭제용 폴더 탐색이다. `_resolve_folder`와 달리 **폴더를 만들지 않는다.** 경로 중간 폴더를 `casefold()` 비교로 따라가다 없으면 `RuntimeError(f"Folder not found while deleting '{file_name}'")`. `(폴더 객체, basename)`을 반환한다.

### 4.17 `delete_file(project_id, project_infos, file_name)` (357-389줄)

1. `folder["docs"]`에서 이름이 정확히(대소문자 구분) 같은 항목을 찾는다 → 있으면 `DELETE {base}/project/{id}/doc/{docId}`
2. 없으면 `folder["fileRefs"]`(없으면 `folder["files"]`)에서 찾는다 → 있으면 `DELETE {base}/project/{id}/file/{fileId}`
3. 둘 다 없으면 `RuntimeError(f"'{file_name}' was not found in the Overleaf file tree")`

`fileRefs`와 `files`를 모두 보는 것은 서버 버전 차이 대응이다. 요청은 `allow_redirects=False`로 보내고, `response.is_redirect`면 `RuntimeError("Overleaf redirected the delete request; run \`ols login\` again")`을 던진다. **삭제가 조용히 무시되고 성공으로 보고되는 것을 막는 장치**다. 마지막으로 `raise_for_status()` 후 `True`.

폴더 자체를 삭제하는 기능은 없다.

### 4.18 `download_pdf(project_id)` (391-456줄)

#### 1단계: 컴파일 요청

```python
editor_id = str(uuid.uuid4())
POST {base}/project/{id}/compile?enable_pdf_caching=true
headers: X-CSRF-TOKEN
json: {
    "check": "silent",
    "draft": False,
    "incrementalCompilesEnabled": True,
    "editorId": editor_id,
    "rootDoc_id": "",
    "stopOnFirstError": False,
}
```

`compile_result["status"] != "success"`면 `RuntimeError(f"Overleaf compile failed: {status}")`.

`rootDoc_id`가 빈 문자열이므로 **Overleaf 프로젝트 설정의 Main document를 그대로 따른다.** 로컬에서 루트 문서를 고를 수 없다.

#### 2단계: PDF 엔트리 선택

`compile_result["outputFiles"]`에서 `type == "pdf"`인 **첫 항목**을 고른다. 없으면 `RuntimeError("Overleaf compile produced no PDF")`.

#### 3단계: 다운로드 URL 결정 (우선순위 3단계)

```text
1) pdf_file["downloadURL"] 이 있으면
       urljoin(base + "/", downloadURL),  params = None
2) 없고 pdf_file["build"] 가 있으면
       {base}/download/project/{quote(project_id)}/build/{quote(build)}/output/{quote(path, safe='/')}
       params = {
           "compileGroup":  compile_result.get("compileGroup", "standard"),
           "popupDownload": "true",
           "editorId":      editor_id,
       }
       + clsiServerId 가 있으면 params["clsiserverid"] = clsiServerId
3) 없고 pdf_file["url"] 이 있으면
       urljoin(base + "/", url)
4) 아무것도 없으면 RuntimeError("Overleaf PDF response contained no download location")
```

2번 경로에서 `urllib.parse.quote`로 각 조각을 인코딩하되 출력 경로만 `safe='/'`를 줘 디렉터리 구분자를 보존한다. 출력 경로는 `_normalize_project_path`를 한 번 더 통과시킨다. `clsiserverid`(소문자)는 Overleaf의 CLSI 서버 어피니티 쿠키/파라미터 이름 그대로다.

`tests/test_olclient.py::CompileTests`는 `build`와 `url`이 동시에 있을 때 **build 경로가 선택되고** 네 파라미터가 정확히 붙는지를 고정한다.

#### 4단계: 내려받기

`GET`으로 요청하고 `raise_for_status()` 후 `(pdf_file["path"], download.content)`를 반환한다.

---

## 5. `olsync/olbrowserlogin.py` (231줄)

### 5.1 `CSRF_EXPRESSION` (16-23줄)

브라우저 페이지에서 평가할 JavaScript 즉시실행 함수다.

```javascript
(() => {
  const meta = document.querySelector('meta[name="ol-csrfToken"]');
  if (meta && meta.content) return meta.content;
  const input = document.querySelector('input[name="_csrf"]');
  return input ? input.value : null;
})()
```

현행 마크업(`meta[name="ol-csrfToken"]`)을 먼저, 구형 폼 필드(`input[name="_csrf"]`)를 나중에 본다. 둘 다 없으면 `null`을 반환해 호출자가 계속 폴링하게 만든다.

### 5.2 `find_browser()` (26-49줄)

탐색 순서:

1. `OVERLEAF_SYNC_BROWSER` 환경 변수
2. `google-chrome`
3. `google-chrome-stable`
4. `chromium`
5. `chromium-browser`

각각 `shutil.which()`로 PATH에서 찾는다. 전부 실패하면 플랫폼 기본 경로 두 개를 확인한다.

- macOS: `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`
- Windows: `%PROGRAMFILES%\Google\Chrome\Application\chrome.exe`

**실측 결함:** `PROGRAMFILES`가 없으면 후보가 `Google/Chrome/Application/chrome.exe`라는 상대 경로가 되어 현재 작업 디렉터리 기준으로 검사된다. 실제 피해는 없지만 의도한 동작은 아니다.

Firefox·Safari·Edge는 지원하지 않는다. CDP가 필요하기 때문이다.

### 5.3 `reserve_local_port()` (52-55줄)

`socket.socket(AF_INET, SOCK_STREAM)`을 `("127.0.0.1", 0)`에 bind해 OS가 배정한 포트 번호를 얻고, `with` 블록을 나가며 소켓을 닫는다. 닫은 뒤 Chrome이 바인딩할 때까지 짧은 TOCTOU 창이 존재한다(표준적인 관행이지만 원리적 경합).

### 5.4 `is_project_url(url, base_url)` (58-65줄)

`(scheme, netloc)`이 같고, 경로가 `/project`와 정확히 같거나 `/project/`로 시작하면 참이다. 실행해 확인한 결과:

```text
https://www.overleaf.com/project           → True
https://www.overleaf.com/project/abc       → True
https://www.overleaf.com/project/abc/edit  → True
https://www.overleaf.com/projectXYZ        → False   (접두 오탐 방지)
https://www.overleaf.com/login             → False
https://example.com/project                → False
```

`projectXYZ`가 걸러지는 것은 `startswith(project_path + "/")`로 슬래시를 요구하기 때문이다.

### 5.5 `domain_matches(host, cookie_domain)` (68-71줄)

쿠키 도메인의 선행 `.`을 제거하고 소문자화한 뒤, 호스트와 같거나 `"." + domain`으로 끝나면 참이다. **빈 도메인은 항상 거짓**이다(`bool(domain) and …`). 실행해 확인:

```text
('www.overleaf.com', '.overleaf.com')    → True
('www.overleaf.com', 'www.overleaf.com') → True
('www.overleaf.com', '.example.com')     → False
('www.overleaf.com', '')                 → False
```

### 5.6 `cdp_call(websocket_url, method, params=None, origin=None)` (74-99줄)

Chrome DevTools Protocol 호출 한 번을 수행한다.

- `websocket.create_connection(url, timeout=5, origin=origin)`
- `{"id": 1, "method": method, "params": params or {}}`를 JSON으로 전송
- `id`가 1인 응답이 올 때까지 나머지 메시지를 버리며 수신(CDP는 이벤트를 섞어 보낸다)
- 응답에 `"error"`가 있으면 `RuntimeError(f"Chrome DevTools error: {…}")`
- `finally`에서 연결을 닫는다

`origin`을 지정하는 이유는 최신 Chrome이 CDP WebSocket에 대해 Origin 검사를 하기 때문이다. 그래서 브라우저를 `--remote-allow-origins=*`로 띄우고 `http://127.0.0.1:{port}`를 origin으로 보낸다.

### 5.7 `read_debug_json(port, endpoint)` (102-108줄)

`http://127.0.0.1:{port}{endpoint}`를 `timeout=2`로 GET해 JSON을 돌려준다. 사용하는 엔드포인트는 `/json/list`(대상 목록)와 `/json/version`(브라우저 전역 대상 정보) 두 개다.

### 5.8 `collect_session(port, base_url)` (111-159줄)

로그인 결과를 회수하는 핵심 함수다. 아직 준비되지 않았으면 예외 대신 `None`을 반환해 호출자가 계속 폴링하게 한다.

1. `/json/list`에서 `type == "page"`이고, URL이 `is_project_url`을 만족하고, `webSocketDebuggerUrl`이 있는 대상을 찾는다. 없으면 `None`.
2. 그 페이지 대상에 `Runtime.evaluate`로 `CSRF_EXPRESSION`을 `returnByValue: True`로 평가한다. 값이 없으면 `None`.
3. 쿠키 수집:
   - 먼저 `/json/version`의 `webSocketDebuggerUrl`(브라우저 전역 대상)에 `Storage.getCookies`
   - `KeyError`/`RuntimeError`가 나면 페이지 대상에 `Network.getAllCookies`로 폴백
4. `urlparse(base_url).hostname`과 `domain_matches`로 **대상 서버 도메인 쿠키만** 남긴다.
5. 쿠키가 하나도 없으면 `None`, 있으면 `{"cookie": {…}, "csrf": …}` 반환.

1단계가 사실상 "로그인 완료 감지"다. 로그인 페이지에 머무는 동안에는 프로젝트 URL 대상이 없으므로 아무것도 수집하지 않는다. 4단계의 도메인 필터는 브라우저 전역 쿠키 조회가 프로필의 모든 쿠키를 돌려주기 때문에 필요하다.

### 5.9 `browser_exit_error(process, stderr_file)` (162-172줄)

브라우저가 비정상 종료했을 때 진단 가능한 예외를 만든다. stderr 임시 파일을 `flush()` → `seek(0)` → 읽기 → UTF-8 디코드(`errors="replace"`) → `strip()`하고, **4000자를 넘으면 뒤에서 4000자만** 남긴다. 메시지는 `f"Browser exited with status {returncode} before login completed."` + 개행 + stderr다.

`tests/test_olbrowserlogin.py`가 `Missing X server or $DISPLAY` 문자열이 그대로 실려 나오는지 검증한다 — 헤드리스 환경에서 가장 흔한 실패 원인이라 진단이 중요하다.

### 5.10 `login(base_url="https://www.overleaf.com", timeout=600)` (175-231줄)

```python
browser     = find_browser()          # 없으면 RuntimeError + OVERLEAF_SYNC_BROWSER 안내
port        = reserve_local_port()
profile_dir = tempfile.mkdtemp(prefix="overleaf-sync-browser-")
```

Chrome 실행 인자(고정 7개 + URL):

```text
--remote-debugging-port={port}
--remote-debugging-address=127.0.0.1
--remote-allow-origins=*
--user-data-dir={임시 프로필}
--no-first-run
--no-default-browser-check
--new-window
{base_url}/login
```

`stdout=subprocess.DEVNULL`, `stderr=tempfile.TemporaryFile()`.

폴링 루프(데드라인 `time.monotonic() + 600`, 간격 `0.5`초):

- `process.poll()`이 `None`이 아니면 종료된 것이다.
  - `returncode == 0` → 사용자가 창을 닫은 것으로 보고 `None` 반환(→ `login_handler`가 `False` → "Login failed. Please try again.")
  - 그 외 → `browser_exit_error(...)` 발생
- `collect_session(port, base_url)`이 값을 주면 즉시 반환
- `OSError`, `requests.RequestException`, `ValueError`, `websocket.WebSocketException`은 삼켜서 계속 폴링(브라우저가 아직 뜨는 중이면 정상적으로 발생한다)
- 데드라인 초과 → `TimeoutError("Timed out waiting for Overleaf browser login")`

`finally` 정리:

```python
if process is not None and process.poll() is None:
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
shutil.rmtree(profile_dir, ignore_errors=True)
```

성공·실패·예외 어느 경로로 빠져나가도 브라우저는 종료되고 임시 프로필은 삭제된다.

### 5.11 상수 정리

| 값 | 위치 | 의미 |
|---:|---|---|
| 600초 | `login(timeout=…)` | 로그인 전체 제한 시간 |
| 0.5초 | `login` 루프 | 폴링 간격 |
| 5초 | `cdp_call` | CDP WebSocket 타임아웃 |
| 2초 | `read_debug_json` | DevTools HTTP 타임아웃 |
| 5초 | `login` finally | terminate 대기, kill 후 대기 각각 |
| 4000자 | `browser_exit_error` | stderr 말미 보존 길이 |

---

## 6. 테스트 코드

### 6.1 `tests/test_olclient.py` (270줄)

**헬퍼.** `FakeResponse`는 `status_code`, `json_data`, `content`, `text`, `url`, `headers`, `is_redirect`를 받아 `ok`(200 ≤ code < 400), `json()`(데이터 없으면 `requests.JSONDecodeError`), `raise_for_status()`를 흉내 낸다. `make_client(*responses)`는 실제 `requests.Session`을 만들고 `session.request = Mock(side_effect=responses)`로 갈아끼운 뒤 `OverleafClient`에 주입한다. **URL·헤더·페이로드가 전부 검증 대상이 된다.**

| 클래스 | 테스트 | 검증 내용 |
|---|---|---|
| `ProjectListTests` | 4 | `ol-prefetchedProjectsBlob` 파싱, `ol-projects` 파싱, archived/trashed 제외 + POST 본문이 `{"sort":{"by":"lastUpdated","order":"desc"}}`인지, 404 시 대시보드 폴백(요청 2회) |
| `MutationTests` | 4 | 업로드 `params={"folder_id":"root"}` / `data={"name":"main.tex"}` / `files["qqfile"][0]=="main.tex"` / `X-CSRF-TOKEN` 헤더, 업로드 거부(`success: False`) 시 예외, 문서·바이너리 삭제 URL 분리, 경로 탈출 3종 거부 |
| `CompileTests` | 1 | `build` 경로 URL과 `compileGroup`/`popupDownload`/`editorId`/`clsiserverid` 4개 파라미터 |
| `SocketPacketTests` | 1 | `5:::{...joinProjectResponse...}` 파싱 |

`MutationTests.setUp`이 만드는 픽스처는 `rootFolder[0]`에 `docs`(`main.tex`)와 `fileRefs`(`figure.png`)가 각각 하나씩 있는 최소 트리다.

### 6.2 `tests/test_olsync.py` (123줄)

| 클래스 | 테스트 | 검증 내용 |
|---|---|---|
| `SyncPlanTests` | 3 | 양방향 판정 3분류, `--force`가 `local_is_newer == False`를 무시하고 업로드시킴(`skipped == []`), 업로드 콜백이 `False`를 반환하면 `ClickException` |
| `PathSafetyTests` | 2 | `../outside.tex` 엔트리를 가진 zip에서 `safe_zip_file_names`가 `ClickException`, `.olignore`(`*.aux`)와 심볼릭 링크가 함께 걸러져 `["main.tex"]`만 남음 |
| `AuthStoreTests` | 1 | 저장→로드 왕복 일치, 권한 `0o600`, 내용이 `{`로 시작(JSON), `.session.json.*.tmp` 잔여 없음 |

`SyncPlanTests`는 모두 `dry_run=True`(세 번째는 예외 발생 확인이라 실행 모드)로 콜백 `noop`을 쓴다. 네트워크·파일시스템 없이 규칙 전체를 검증하는 구조다.

### 6.3 `tests/test_olbrowserlogin.py` (35줄)

`BrowserLoginHelpersTests` 3개: `is_project_url` 4케이스, `domain_matches` 3케이스, `browser_exit_error`가 상태 코드와 stderr를 모두 담는지.

순수 함수만 검증한다. 브라우저를 실제로 띄우는 테스트는 없다.

### 6.4 실행 환경

테스트는 `unittest` 기반이며 `python -m pytest` 또는 `python -m unittest discover`로 돌린다. 네트워크에 접속하지 않는다.

---

## 7. 함수 호출 흐름 요약

### 7.1 `ols` (양방향 동기화)

```text
main()
├─ load_auth_store(path)                      # JSON 파싱 + 형식 검증
├─ make_client(store, server, no_verify)      # OverleafClient 생성
├─ os.chdir(sync_root)
├─ execute_action(client.get_project)
│    └─ all_projects()
│         ├─ POST /api/project
│         └─ (실패 시) GET /project → _extract_projects_from_page()
├─ get_project_id(project)
├─ execute_action(download_project)           # GET /project/{id}/download/zip
│    └─ zipfile.ZipFile(io.BytesIO(...))
├─ execute_action(get_project_infos)          # dry-run/remote-only 면 생략
│    ├─ _socket_handshake()                   # GET /socket.io/1/
│    ├─ _project_infos_via_websocket()        # 실패 시 ↓
│    └─ _project_infos_via_polling()          # 재핸드셰이크 후 xhr-polling
├─ safe_zip_file_names(archive)               # 원격 집합
├─ olignore_keep_list(olignore_path)          # 로컬 집합
├─ isoparse(project["lastUpdated"]).timestamp()
└─ sync_func(...)
     ├─ 판정 사다리 → 4개 목록
     ├─ click.prompt(...)                     # 단방향 + 비 dry-run
     ├─ 요약 출력
     └─ download → upload → delete_remote → delete_local
          ├─ write_file(name, archive.read(name), mtime=remote_mtime)
          ├─ client.upload_file()             # POST /project/{id}/upload
          ├─ client.delete_file()             # DELETE /project/{id}/doc|file/{eid}
          └─ delete_file(name)                # 로컬 unlink
```

### 7.2 `ols login`

```text
login()
└─ execute_action(login_handler)
     └─ olbrowserlogin.login()
          ├─ find_browser()
          ├─ reserve_local_port()
          ├─ tempfile.mkdtemp()
          ├─ subprocess.Popen(chrome …)
          ├─ 0.5초 간격 폴링: collect_session()
          │    ├─ read_debug_json(port, "/json/list")
          │    ├─ cdp_call(page, "Runtime.evaluate", CSRF_EXPRESSION)
          │    ├─ cdp_call(browser, "Storage.getCookies")
          │    │    └─ 실패 시 cdp_call(page, "Network.getAllCookies")
          │    └─ domain_matches() 필터
          └─ finally: terminate/kill + rmtree(프로필)
     └─ save_auth_store(path, store)          # 임시파일 0600 → fsync → os.replace
```

### 7.3 `ols download`

```text
download_pdf()
└─ execute_action(download_project_pdf)
     ├─ client.get_project(name)
     └─ client.download_pdf(project_id)
          ├─ POST /project/{id}/compile?enable_pdf_caching=true
          ├─ outputFiles 에서 type=="pdf" 첫 항목
          ├─ downloadURL → build 경로 → url 순으로 URL 결정
          └─ GET → (path, content)
     └─ output.write_bytes(content)
```

---

## 8. 미사용 코드·결함 목록 (코드 기준)

| 항목 | 위치 | 성격 |
|---|---|---|
| `self._login_url` | `olclient.py:71` | 미사용(대입만 함) |
| `cookie` 프로퍼티 | `olclient.py:83-85` | 미사용(호출처 없음) |
| zip 엔트리 백슬래시 → `KeyError` | `olsync.py:398-404` + `main()` 콜백 | 결함(재현 확인). 정규화 역매핑 없음 |
| `C:/x`가 경로 검증 통과 | `olsync.py:386-395`, `olclient.py:273-283` | 결함(재현 확인). POSIX 관점 한계 |
| 숨김 파일이 로컬 목록에서 영구 누락 | `olsync.py:597` `glob.glob("**")` | 의도된 동작이나 수렴하지 않는 상태 유발(재현 확인) |
| `project["lastUpdated"]` 직접 인덱싱 | `olsync.py:146, 244` | 키 부재 시 다듬어지지 않은 `KeyError` |
| `--version`이 `__version__`을 안 봄 | `olsync.py:86` | 설치 없이 소스 실행 시 배포판 미발견 |
| `PROGRAMFILES` 부재 시 상대 경로 | `olbrowserlogin.py:44-47` | 사소한 결함(재현 확인) |
| 포트 확보 TOCTOU | `olbrowserlogin.py:52-55` | 원리적 경합 |
| `README.md`의 `✓ Projects listed.` | `README.md:97` | 실제 출력은 `OK` 접두 |

`.gitignore`는 `.olauth`(116줄)와 `.olignore`(117줄)를 무시하도록 이미 등록되어 있다.

### 검증 방법에 관한 주석

이 문서를 쓴 환경에는 `pip`과 서드파티 의존 패키지가 없어 `pytest`로 전체 스위트를 실행하지는 못했다. 대신 서드파티 모듈(`click`, `yaspin`, `dateutil`, `requests`, `urllib3`, `websocket`, `bs4`)을 최소 스텁으로 대체하고 **실제 소스 파일을 그대로 import**해 `sync_func`, `safe_relative_path`, `safe_zip_file_names`, `olignore_keep_list`, `save_auth_store`, `load_auth_store`, `is_project_url`, `domain_matches`, `reserve_local_port`를 실행했다. 위 표에서 "재현 확인"으로 표시한 항목과 §3.14·§3.16의 출력은 그 실행 결과다. 네트워크가 필요한 경로는 코드 정독으로만 확인했으며, 그런 항목은 본문에서 값이나 형태를 인용할 때 코드 위치를 함께 밝혔다.
