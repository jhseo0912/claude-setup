---
name: company
description: 세션 여러 개를 회사처럼 나눠 일하는 프로젝트를 시작한다. company-docs 규칙 문서, 역할 파일, 방향성 문서, 정기회의 파일 자리, 훅과 세션 도구를 프로젝트에 깔고 훅을 연결한다. 트리거는 "/company init <프로젝트>", "회사 구조로 시작", "세션 조직 만들어줘".
---

# company init

인자는 프로젝트 이름과 세션 제목 접두어다. 접두어는 대문자 약어이고 세션 제목 `<PRJ>: <역할>`, 기록 폴더 `~/.<prj>/` 에 쓰인다.
없으면 폴더 이름과 그 대문자 약어를 기본안으로 묻는다.

## 1. 멈출 때
- 프로젝트 루트에 `company-docs/` 가 이미 있으면 멈추고 묻는다. 덮어쓰지 않는다

## 2. 한 번에 묻기
아래를 한 질문으로 묶어 묻는다. 모르는 것은 비워도 된다. 나중에 채울 자리로 보고에 남긴다.
1. 팀 이름과 팀마다 소유 경로
2. 보호 브랜치. 기본 main
3. 위험 작업의 이름. 대표 허락 없이는 못 하는 일. 예: 모터 켜기, 배포
4. 구조 기준 문서와 결정 문서 자리
5. 코드 리포 폴더, 운영 리포 이름, 공용 체크아웃 폴더, GitHub 조직. 코드와 운영이 한 리포면 코드 리포만
6. 만드는 제품을 한 줄로. 방향성 2장과 CLAUDE.md 첫 줄에 들어감

## 3. 복사
이 스킬 폴더 기준 경로다.

| 원본 | 프로젝트 자리 |
|---|---|
| `templates/company-docs/` | `company-docs/` |
| `templates/CLAUDE.md.section` | `CLAUDE.md` 끝에 붙임. 없으면 새로 만듦 |
| `templates/.claude/output-styles/prj-card.md` | `.claude/output-styles/<prj>-card.md` |
| `hooks/` | `tools/hooks/` |
| `tools/session/` | `tools/session/` |

- `.gitignore` 에 `company-docs/work/` 를 더한다
- 빈 자리 폴더를 만든다: `company-docs/compact/`, `board/`, `metrics/`, `meeting/그룹장/`, 팀마다 `meeting/<팀>/`

## 4. 채우기
자리표시자는 스크립트로 채운다. 손으로 고치지 않는다.
```
python -I <이 스킬 폴더>/scripts/fill.py <프로젝트 루트> --name <프로젝트> --prefix <PRJ> \
  [--code-repo <폴더>] [--ops-repo <리포>] [--shared <폴더>] [--owner <조직>] \
  [--doc '<제품 한 줄>=<답>'] [--doc '<프로젝트 한 줄>=<답>'] [--doc '<구조 기준 문서>=<경로>'] ...
```
- 끝에 찍힌 "남음" 줄은 2절 답에 있으면 `--doc` 로 다시 돌린다. 없으면 보고의 남은 빈칸에 넣는다
- 팀 이름은 손으로 넣는다
  - `rules/roster.md` 표: 예시 팀 행을 지우고 팀마다 팀장 행과 팀원1 행
  - `rules/org.md` 조직도와 소유 경로 표
  - `roles/<팀>/lead.md`: 팀마다 `roles/개발/lead.md` 꼴을 본으로 만든다. 사용자 팀에 없는 예시 폴더는 지운다
- 보호 브랜치와 위험 작업 이름은 `CLAUDE.md` 사고 제약 절과 `permits/README.md` 에 넣는다
- 정기회의 대상 팀은 훅이 `rules/roster.md` 의 팀장 행에서 읽는다. 훅을 고치지 않는다

## 5. 훅 연결
```
python -I <이 스킬 폴더>/scripts/wire-hooks.py <프로젝트 루트>
```
- 프로젝트 `.claude/settings.json` 에 훅 15개를 넣는다. 사용자의 다른 훅과 설정은 그대로 둔다
- 다시 돌려도 같은 결과다

## 6. 보고
표 하나로 낸다. 만든 파일 수, 채운 값, 남은 빈칸과 그 파일.
이어서 세 줄을 안내한다.
- 방향성 2장은 대표와 그룹장이 채울 문서다. `방향성/대표.md` 는 대표가, `방향성/그룹.md` 는 그룹장이 쓴다
- 첫 세션은 HR 이다. 대표가 HR 창에서 `roles/HR/session-create.md` 절차로 그룹장, PM, 팀장을 만든다
- 정기회의 주기는 `rules/meeting-cycle.md` 의 숫자 4줄이다. 훅이 읽는다
