# company

세션 여러 개를 회사처럼 나눠 일하는 세트입니다. 한 프로젝트에서 2026-11부터 2026-12까지 다듬어 쓰는 판을, 프로젝트 고유 내용을 빼고 옮겼습니다.
정시 사이에는 각자 자율로 일하고, 정시에만 보고와 피드백을 파일로 주고받습니다. 급한 것만 카드로 보냅니다.

## 구성

| 자리 | 내용 |
|---|---|
| `skills/company` | `/company init`. 아래 전부를 프로젝트에 깔고 훅을 연결 |
| `skills/company/templates` | company-docs, 프로젝트 CLAUDE.md 절, 출력 스타일 |
| `skills/company/scripts` | `fill.py` 자리표시자 채우기, `wire-hooks.py` 훅 연결 |
| `skills/meeting` | 정시 보고와 피드백, 다음 정시 예약 |
| `skills/manual-compact` | 압축 문서를 쓰고 스스로 비우기 |
| `skills/session-tree` | 사이드바 세션 트리를 명부 상사 열에 맞추기 |
| `skills/role-*` | 그룹장, HR, PM, 팀장, 팀원 직무 |
| `hooks/py/` | 프로젝트 훅 21개. init 이 `tools/hooks/` 로 복사 |
| `tools/session/` | 세션 도구 16개. init 이 `tools/session/` 로 복사 |
| `hooks/post-compact.sh` | 전역 hook. compact 뒤 역할과 명부 자리를 다시 알림 |

## 설치
- 루트 install.sh 가 스킬을 `~/.claude/skills/` 로, 훅과 세션 도구를 `~/.claude/skills/company/` 안으로 복사
- 프로젝트 훅은 `/company init` 이 프로젝트 `.claude/settings.json` 에 연결

## 프로젝트에서 시작
1. 프로젝트 폴더에서 `/company init <프로젝트> <접두어>`
2. 묻는 것에 답함: 팀 이름과 소유 경로, 보호 브랜치, 위험 작업, 구조 기준 문서, 리포 이름
3. 대표가 `방향성/대표.md` 를 채움. 그룹장이 `방향성/그룹.md` 를 채움
4. 대표가 HR 창에서 `roles/HR/session-create.md` 절차로 그룹장, PM, 팀장 세션을 만듦

## 제도
| 제도 | 원본 |
|---|---|
| 정기회의 | `rules/meeting.md`, `rules/meeting-cycle.md`, 스킬 meeting |
| 방향성과 사례집 | `방향성/`, `사례집/` |
| 글 기준 | 전역 CLAUDE.md, `rules/writing.md` |
| 카드 | `rules/session-protocol.md` |
| 수동 압축 | 스킬 manual-compact, `rules/hr-cards.md` |
| 일 주는 방식 | `rules/work-plan.md`, `rules/operating-principles.md` |
| 허락 파일 | `permits/README.md` |
| 조직 | `rules/org.md`, `rules/roster.md`, `roles/` |

## 훅
- 정기회의 대상 팀은 `rules/roster.md` 의 팀장 행에서 읽음
- 쓰지 않는 말은 전역 `~/.claude/CLAUDE.md` 의 두 줄에서 매번 읽음
- 연결 표는 `skills/company/scripts/wire-hooks.py` 에 있음
