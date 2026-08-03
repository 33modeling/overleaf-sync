# Overleaf-Sync 한국어 사용 가이드

이 문서는 `33modeling/overleaf-sync` 포크 기준이다. 이 도구는 Overleaf의 유료 Git/GitHub 기능을 사용하지 않고, 로컬 디렉터리와 Overleaf 프로젝트를 동기화한다.

## 1. 동작 구조

이 도구가 GitHub와 Overleaf를 직접 연결하는 것은 아니다.

```text
GitHub <-> 로컬 Git 저장소 <-> overleaf-sync <-> Overleaf
```

- GitHub 반영: `git pull`, `git commit`, `git push`
- Overleaf 반영: `ols`
- 논문만 동기화: `ols --path /저장소/paper`
- Overleaf 무료 계정 사용 가능

`influence-staleness` 저장소에서는 다음 디렉터리만 Overleaf 프로젝트 루트로 사용한다.

```text
/home/kms/dev/influence-staleness/paper
```

따라서 Overleaf에서는 `paper/main.tex`가 아니라 프로젝트 루트의 `main.tex`로 보인다.

## 2. 주의사항

이 프로그램은 Overleaf의 비공개 웹 API를 사용하는 비공식 도구다. Overleaf가 내부 API를 변경하면 다시 수정해야 할 수 있다.

- 처음에는 반드시 복제하거나 새로 만든 Overleaf 프로젝트에서 시험한다.
- 실제 반영 전에 항상 `--dry-run`을 실행한다.
- `.olauth` 파일은 로그인 세션이므로 Git에 커밋하거나 공유하지 않는다.
- 양쪽에서 같은 파일을 동시에 편집하지 않는다.
- 이 도구의 시간 비교는 파일별 Overleaf 시간이 아니라 프로젝트 전체 수정 시간을 이용한다. 충돌 판단이 완전한 Git 수준은 아니다.
- Overleaf 수정 직후 다운로드 ZIP에 반영되기까지 시간이 걸릴 수 있다. 누락되면 1~2분 후 다시 실행한다.

## 3. 설치

Python 3.10 이상, GUI 환경, Google Chrome 또는 Chromium이 필요하다. 최초 로그인 때 임시 브라우저 창이 열린다.

### 방법 A: pipx

```bash
pipx install "git+https://github.com/33modeling/overleaf-sync.git"
ols --version
```

이미 설치했다면 다음 명령으로 포크의 최신 버전으로 갱신한다.

```bash
pipx install --force "git+https://github.com/33modeling/overleaf-sync.git"
```

### 방법 B: 가상환경

```bash
python3 -m venv ~/.local/share/overleaf-sync-venv
~/.local/share/overleaf-sync-venv/bin/pip install --upgrade pip
~/.local/share/overleaf-sync-venv/bin/pip install \
  "git+https://github.com/33modeling/overleaf-sync.git"
~/.local/share/overleaf-sync-venv/bin/ols --version
```

이 경우 아래 예시의 `ols`를 다음 경로로 바꿔 실행한다.

```text
~/.local/share/overleaf-sync-venv/bin/ols
```

### 포크 개발 버전 설치

포크를 직접 수정하거나 테스트할 때 사용한다.

```bash
git clone https://github.com/33modeling/overleaf-sync.git
cd overleaf-sync
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/ols --version
```

## 4. 최초 로그인

인증 파일은 논문 디렉터리 밖에 저장하는 것을 권장한다.

```bash
mkdir -p ~/.config/overleaf-sync
ols login --path ~/.config/overleaf-sync/overleaf.com.json
```

1. 별도의 임시 Chrome/Chromium 창이 열린다.
2. Overleaf 공식 로그인 화면에서 직접 로그인한다.
3. 이메일·비밀번호, Google, ORCID, 기관 SSO 중 평소 방식을 사용한다.
4. 프로젝트 목록이나 프로젝트 편집 화면이 열리면 창이 자동으로 닫힌다.
5. 인증 쿠키와 CSRF 토큰이 JSON으로 저장되고 파일 권한은 `600`으로 설정된다.
6. 로그인용 임시 브라우저 프로필은 창이 닫힌 뒤 삭제된다.

비밀번호는 도구가 읽거나 저장하지 않는다. 저장된 세션 파일 자체는 계정 접근 권한을 가지므로 비밀번호처럼 취급해야 한다.

로그인 결과 확인:

```bash
ols list --store-path ~/.config/overleaf-sync/overleaf.com.json
```

여기에서 동기화할 Overleaf 프로젝트 이름을 정확히 확인한다. 이름은 대소문자와 공백까지 일치해야 한다.

## 5. Overleaf 프로젝트 준비

가장 안전한 초기 구성은 다음과 같다.

1. Overleaf에서 빈 프로젝트를 새로 만든다.
2. 프로젝트 이름을 확인한다.
3. 기존 예제 `main.tex`는 그대로 두어도 된다. 최초 강제 업로드 때 교체된다.
4. GitHub에서 전체 코드 저장소를 Import하지 않는다.
5. 동기화 후 Overleaf의 Main document를 루트 `main.tex`로 지정한다.

이 방식에서는 로컬 `paper/`의 내용만 Overleaf 루트에 배치된다. Python 코드, 데이터, 실험 출력은 올라가지 않는다.

## 6. 제외 파일 설정

`/home/kms/dev/influence-staleness/paper/.olignore` 예시:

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
*.zip
_minted-*
```

`.olignore`는 `.gitignore`와 완전히 같지 않고 Python `fnmatch` 패턴을 사용한다. 디렉터리를 제외할 때는 다음처럼 작성한다.

```gitignore
build/*
out/*
```

숨김 파일과 심볼릭 링크는 기본적으로 업로드하지 않는다.

## 7. 동기화 모드

| 명령 | 방향 | 용도 |
|---|---|---|
| `ols` | 양방향 | 양쪽 변경을 시간 기준으로 비교 |
| `ols --local-only` | 로컬 → Overleaf | 로컬 논문을 Overleaf에 반영 |
| `ols --remote-only` | Overleaf → 로컬 | 공동 저자의 Overleaf 변경을 가져오기 |
| `ols --dry-run ...` | 변경 없음 | 실행 계획만 확인 |
| `ols --force --local-only` | 강제 로컬 → Overleaf | 검토 후 로컬을 기준본으로 덮어쓰기 |
| `ols --force --remote-only` | 강제 Overleaf → 로컬 | 검토 후 Overleaf를 기준본으로 덮어쓰기 |

`--force`는 반드시 `--local-only` 또는 `--remote-only`와 함께 사용한다. 삭제는 강제로 처리하지 않고 별도로 질문한다.

출력 표기:

```text
DOWN  Overleaf에서 로컬로 다운로드
UP    로컬에서 Overleaf로 업로드
ASK   반대편에만 있어 삭제 여부 확인 필요
SKIP  시간 기준으로 건너뜀
DEL   사용자가 확인한 삭제
SAME  내용이 동일함
```

## 8. influence-staleness 논문 최초 업로드

아래의 `<Overleaf 프로젝트 이름>`을 `ols list`에서 확인한 실제 이름으로 바꾼다.

### 8.1 로컬 컴파일

```bash
cd /home/kms/dev/influence-staleness/paper
latexmk -C main.tex
latexmk -pdf -interaction=nonstopmode -halt-on-error main.tex
```

인용과 참조 경고 확인:

```bash
rg -n "undefined|Citation.*undefined|There were undefined references|Fatal error" \
  main.log
```

위 `rg` 명령이 아무것도 출력하지 않아야 한다. PDF와 참고문헌 생성 확인:

```bash
test -s main.pdf
test -s main.bbl
rg -c '\\bibitem' main.bbl
```

현재 논문은 정상 빌드 시 `main.bbl`에 47개의 `\\bibitem`이 생성된다.

### 8.2 업로드 계획 확인

```bash
ols \
  --local-only \
  --force \
  --dry-run \
  --name "<Overleaf 프로젝트 이름>" \
  --path /home/kms/dev/influence-staleness/paper \
  --store-path ~/.config/overleaf-sync/overleaf.com.json
```

확인할 내용:

- `src/`, `data/`, `runs/`가 표시되지 않아야 한다.
- `main.tex`, `references.bib`, `sections/`, 스타일 파일은 `UP` 또는 `SAME`이어야 한다.
- `main.pdf`, `main.aux`, `main.bbl`, `main.log`는 표시되지 않아야 한다.
- 예상하지 못한 `DEL` 대상이 없어야 한다.

### 8.3 실제 업로드

```bash
ols \
  --local-only \
  --force \
  --name "<Overleaf 프로젝트 이름>" \
  --path /home/kms/dev/influence-staleness/paper \
  --store-path ~/.config/overleaf-sync/overleaf.com.json
```

업로드가 끝나면 Overleaf에서 다음을 확인한다.

1. 루트에 `main.tex`와 `references.bib`가 있다.
2. `sections/` 디렉터리가 있다.
3. Main document가 루트 `main.tex`다.
4. Recompile 후 인용이 `(?)` 또는 `(???)`로 나오지 않는다.

## 9. 권장 일상 작업 순서

Overleaf에서 공동 저자가 편집할 수 있다면 작업 시작 전에 원격 변경을 먼저 가져온다.

### 9.1 Overleaf 변경 확인

```bash
ols \
  --remote-only \
  --dry-run \
  --name "<Overleaf 프로젝트 이름>" \
  --path /home/kms/dev/influence-staleness/paper \
  --store-path ~/.config/overleaf-sync/overleaf.com.json
```

계획이 맞으면 `--dry-run`만 빼고 실행한다. 가져온 뒤 Git diff를 확인한다.

```bash
git -C /home/kms/dev/influence-staleness diff -- paper
```

### 9.2 논문 수정 및 컴파일

```bash
cd /home/kms/dev/influence-staleness/paper
latexmk -pdf -interaction=nonstopmode -halt-on-error main.tex
```

컴파일 실패 시 Overleaf에 올리지 않는다.

### 9.3 Overleaf 업로드

먼저 강제 옵션 없이 계획을 본다.

```bash
ols \
  --local-only \
  --dry-run \
  --name "<Overleaf 프로젝트 이름>" \
  --path /home/kms/dev/influence-staleness/paper \
  --store-path ~/.config/overleaf-sync/overleaf.com.json
```

수정한 파일이 `SKIP`으로 나오고 로컬 버전을 기준으로 삼아야 한다면 diff를 다시 확인한 뒤 `--force`를 추가한다.

```bash
ols \
  --local-only \
  --force \
  --name "<Overleaf 프로젝트 이름>" \
  --path /home/kms/dev/influence-staleness/paper \
  --store-path ~/.config/overleaf-sync/overleaf.com.json
```

### 9.4 GitHub 반영

```bash
cd /home/kms/dev/influence-staleness
git status --short
git diff -- paper
git add paper
git commit -m "Update paper"
git push origin master
```

`paper/` 외의 사용자 변경이 있으면 함께 stage하지 않는다.

## 10. 삭제 질문 처리

단방향 동기화에서 한쪽에만 파일이 있으면 다음 선택을 요구한다.

- `d`: 대상 쪽 파일을 삭제한다.
- `i`: 삭제하지 않고 무시한다. 기본값이다.

확실하지 않으면 Enter를 눌러 `i`를 선택한다. 삭제가 필요하면 Git과 Overleaf 양쪽의 상태를 확인한 후 다시 실행한다.

## 11. PDF 다운로드

Overleaf에서 직접 컴파일한 PDF를 내려받으려면 다음을 실행한다.

```bash
ols download \
  --name "<Overleaf 프로젝트 이름>" \
  --download-path /home/kms/dev/influence-staleness/paper \
  --store-path ~/.config/overleaf-sync/overleaf.com.json
```

로컬 검증은 Overleaf 다운로드 PDF가 아니라 `latexmk`로 만든 PDF를 기준으로 먼저 수행한다.

## 12. 문제 해결

### 로그인이 끝나도 창이 닫히지 않음

프로젝트 목록 또는 프로젝트 편집 화면까지 이동한다. 그래도 닫히지 않으면 창을 닫고 verbose 모드로 다시 로그인한다. Chrome을 자동으로 찾지 못하면 실행 파일 경로를 지정한다.

```bash
export OVERLEAF_SYNC_BROWSER=/usr/bin/google-chrome
ols login -v --path ~/.config/overleaf-sync/overleaf.com.json
```

### 세션 만료 또는 프로젝트 조회 실패

기존 인증 파일을 교체해 다시 로그인한다.

```bash
ols login --path ~/.config/overleaf-sync/overleaf.com.json
```

교체 질문에 `y`를 입력한다.

### 프로젝트 이름을 찾지 못함

```bash
ols list --store-path ~/.config/overleaf-sync/overleaf.com.json
```

출력된 이름을 `--name`에 그대로 사용한다. 로컬 디렉터리 이름과 Overleaf 프로젝트 이름이 같으면 `--name`을 생략할 수 있다.

### `Project details could not be queried`

업로드와 원격 삭제에는 Overleaf 파일 트리가 필요하다. 다음을 순서대로 확인한다.

1. 다시 로그인한다.
2. VPN이나 프록시가 WebSocket을 차단하는지 확인한다.
3. `-v`를 추가해 WebSocket 및 폴링 오류를 확인한다.
4. `--remote-only --dry-run`으로 다운로드 쪽 조회가 되는지 분리해서 확인한다.

### 인용이 `(?)` 또는 `(???)`로 표시됨

Overleaf 프로젝트 루트에 다음 파일이 모두 있어야 한다.

```text
main.tex
references.bib
iclr2026_conference.bst
iclr2026_conference.sty
```

Main document는 루트 `main.tex`로 설정한다. 그 후 Recompile from scratch를 실행한다.

### 예전 `.olauth`를 읽지 못함

1.2.0은 Python pickle을 사용했지만 이 포크는 보안을 위해 JSON만 사용한다. 기존 파일을 삭제하고 다시 로그인한다.

### API 변경으로 갑자기 실패함

포크를 최신 버전으로 다시 설치하고 verbose 로그를 확인한다.

```bash
pipx install --force "git+https://github.com/33modeling/overleaf-sync.git"
ols --version
```

## 13. 복구

Overleaf에서 잘못 덮어썼다면 Git에 저장된 정상 논문을 다시 컴파일한 후 로컬 기준으로 강제 업로드한다.

```bash
git -C /home/kms/dev/influence-staleness status --short
git -C /home/kms/dev/influence-staleness log --oneline -- paper
```

로컬 파일을 되돌리는 명령은 다른 미커밋 변경을 지울 수 있으므로 자동으로 실행하지 않는다. 필요한 파일과 커밋을 확인한 뒤 복구한다.

## 14. 권장 운영 원칙

1. GitHub의 `master`를 장기 보관 기준으로 사용한다.
2. Overleaf는 공동 편집과 온라인 컴파일 용도로 사용한다.
3. 동기화 전에는 항상 `--dry-run`을 실행한다.
4. 업로드 전에는 로컬 `latexmk` 컴파일을 통과시킨다.
5. 업로드 직후 Overleaf에서 한 번 다시 컴파일한다.
6. 인증 파일은 저장소 밖에 두고 공유하지 않는다.
