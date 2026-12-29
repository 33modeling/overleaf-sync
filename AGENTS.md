> **작업 순서** · 이 문서와 [프로젝트 안내](./README.md)를 먼저 읽는다. 수정할 파일까지 경로를 따라 하위 지침을 확인하고, 기존 변경 사항과 이번 작업의 검증 범위를 구분한다.

<!-- repo-navigation:begin -->
# 에이전트 작업 가이드 · overleaf-sync

This tool provides an easy way to synchronize Overleaf projects from and to your local computer.

- 원격과 로컬이 동시에 바뀐 문서, 한쪽에만 있는 파일, 유니코드 경로를 임시 트리로 비교한다. 충돌과 삭제 동작은 실제 프로젝트에 연결하지 않고 방향별로 구분해 검증한다.
- 작업 전 읽을 문서 · `README.md`, `docs/ARCHITECTURE.md`, `docs/CODE.md`, `docs/USAGE.md`.

## 변경 지점 찾기

- 환경·빌드 설정 · `pyproject.toml`, `requirements.txt`. 버전과 작업 디렉터리를 확인하고 기존 잠금 파일을 유지한다.
- `olsync/olsync.py` · `run`, `load_auth_store`, `main`, `download_pdf` · `json.dump`, `read_text`
- `olsync/olclient.py` · `create_folder`, `download_project`, `upload_file`, `download_pdf` · `requests`, `WebSocket`
- `olsync/olbrowserlogin.py` · `domain_matches`, `cdp_call`, `read_debug_json`, `find_browser` · `subprocess`, `requests`, `json.dump`
- `olsync/__init__.py`
- 자료·설정 — `USAGE_KO.md` · `1. 동작 구조`, `2. 주의사항`, `3. 설치`, `5. Overleaf 프로젝트 준비` · `WebSocket`

## 함께 추적할 참조

- `olsync/olsync.py`에서 참조하는 경로 · `olsync/olclient.py`, `olsync/olbrowserlogin.py`.
- `tests/test_olsync.py`에서 참조하는 경로 · `olsync/olsync.py`.
- `tests/test_olclient.py`에서 참조하는 경로 · `olsync/olclient.py`.
- `tests/test_olbrowserlogin.py`에서 참조하는 경로 · `olsync/olbrowserlogin.py`.
- 이름이나 형식을 바꾸기 전에 참조 측의 기본값과 경로 해석을 확인한다. 직접 적힌 참조만으로 동적 로딩이나 모든 호출 관계가 드러나지는 않는다.
- 작성 당시 변경 이력에서 함께 살펴볼 파일 · `olsync/olclient.py`, `tests/test_olclient.py`, `USAGE_KO.md`. 작업 시점에는 `git log -5 --oneline -- .`에서 범위를 다시 확인한다.

## 작업 순서와 회귀 기준

- `olsync/olsync.py`의 `main` 본문에서 `load_auth_store`, `make_client`, `execute_action`, `get_project_id` 호출을 확인한다. 반환 형식이나 예외 처리를 바꾸면 이 호출부의 분기도 검토한다.
- `olsync/olbrowserlogin.py`의 `login` 본문에서 `find_browser`, `reserve_local_port`, `browser_exit_error`, `collect_session` 호출을 확인한다. 반환 형식이나 예외 처리를 바꾸면 이 호출부의 분기도 검토한다.
- 대표 입력 한 건으로 변경 전 결과를 남긴다. 정상 입력과 빈 값, 경계값을 비교한다. 성공 후 같은 동작을 다시 수행했을 때 이전 결과와 상태가 섞이지 않는지 확인한다.
- 입출력 형식을 바꿀 때 이전 형식의 작은 예시도 다시 읽는다. 원본을 수정하지 말고 임시 출력으로 누락과 중복, 인코딩을 대조한다.
- `olsync/olclient.py` · 느린 응답, 실패 응답, 이전 요청이 나중에 도착한 경우를 대역으로 확인한다. 외부 연결 없이 재현 가능하게 한다.
- `olsync/olsync.py` · 저장 직전 실패를 가정해 원본 보존 여부를 확인한다. 새 결과를 다시 읽어 키와 항목 수를 대조한다.

## 검증과 인계

- `tests/test_olsync.py`에서 `olsync/olsync.py` 참조를 확인한다. 검토할 사례 · `test_zip_path_traversal_is_rejected`.
- `tests/test_olclient.py`에서 `olsync/olclient.py` 참조를 확인한다. 검토할 사례 · `test_extracts_legacy_project_array`, `test_rejects_paths_outside_project`.
- `tests/test_olbrowserlogin.py`에서 `olsync/olbrowserlogin.py` 참조를 확인한다. 검토할 사례 · `test_accepts_dashboard_and_editor_urls`, `test_browser_exit_error_includes_stderr`.
- 빠른 구문 검사 · `python3 -m py_compile olsync/olsync.py`, `python3 -m py_compile olsync/olclient.py`. 파싱 성공만으로 동작을 판정하지 않는다.
- 검사 후보 · `tests/test_olsync.py` — `SyncPlanTests`, `test_zip_path_traversal_is_rejected`.
- 검사 후보 · `tests/test_olclient.py` — `test_extracts_legacy_project_array`, `setUp`.
- 검사 후보 · `tests/test_olbrowserlogin.py` — `test_accepts_dashboard_and_editor_urls`, `test_browser_exit_error_includes_stderr`.
- 작업 전후 `git status --short`로 기존 변경을 구분한다. `git diff --cached --check`와 `git diff --cached --stat`으로 커밋 범위를 확인한다. 실행한 검사와 미실행 사유를 구분하고 인증값과 개인 자료는 제외한다.
<!-- repo-navigation:end -->

<!-- guide-maintenance:begin -->
## 작업 지침을 갱신할 때

- 동기화 방향을 바꾸면 임시 사본으로 양쪽 변경과 충돌을 검사한다. 사용자가 편집한 원문이 보존돼야 한다. (`olsync/olsync.py`, `USAGE_KO.md`)
- 원본이나 생성 경로가 바뀌면 이 문서의 해당 경로와 검증 방법을 갱신한다. 실행 명령은 작업 위치와 통과 기준을 함께 적고 배포 단계가 있으면 반영 대상까지 확인한다.
- 새 저장소를 만들면 그 코드와 설정을 조사해 첫 커밋에 루트 `AGENTS.md`를 포함한다. 목적, 편집 원본과 생성물, 검증한 명령과 통과 기준, 해당하는 배포 절차를 적고 첫 푸시 후 원격 파일을 확인한다.
<!-- guide-maintenance:end -->
