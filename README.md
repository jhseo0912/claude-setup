# claude-setup

Claude Code 전역 설정입니다. 새 기기나 새 계정에서 `bash install.sh` 한 번이면 그대로 돌아옵니다.

- 전역 CLAUDE.md: 글 기준, 일하는 순서, 검색과 읽기, 문서 규칙
- 매 턴 문체를 다시 알려 주는 hook과 md가 일기장이 되는 것을 막는 hook
- 리포에 든 일반 스킬 8종
- 세션 여러 개를 회사처럼 나눠 일하는 세트 company/: 역할 스킬, 정기회의, 규칙 문서, 훅 21개
- 함께 깔리는 외부 스킬 2종

## 설치

```bash
git clone https://github.com/jhseo0912/claude-setup.git
cd claude-setup
bash install.sh
```

- 필요한 것: Claude Code, hook 등록에 쓸 node, company 훅에 쓸 python 3
- `~/.claude/`에 파일 복사 + settings.json에 전역 hook 등록
- 기존 `~/.claude/CLAUDE.md`는 `.bak`으로 백업
- settings.json은 hook만 추가, 나머지 설정은 그대로
- 예전 판이 남긴 것은 지움: role-pipeline, role-secretary, group-lead-sheet 훅, caveman과 i-have-adhd 플러그인 등록
- 새 Claude Code 세션부터 적용

## 사용

전역 규칙은 모든 프로젝트에 자동으로 붙고, 스킬은 이름으로 부릅니다.

| 스킬 | 언제 | 하는 일 |
|---|---|---|
| `/commit` | 커밋할 때 | diff만 본 haiku가 커밋 메시지 작성 |
| `/wrap` | 작업을 끝낼 때 | 지식은 문서로 옮기고 부산물은 지운 뒤 커밋 |
| `/distill` | md가 비대해졌을 때 | 늘어진 기록을 네 종류로 추려냄 |
| `/readme` | README가 코드와 어긋날 때 | 갱신 후 haiku에게 읽혀 검증 |
| `/release` | 태그를 끊을 때 | 깨지는 변경을 앞세운 릴리스 노트 |
| `/night-run` | 자리를 비울 때 | 사용량 안에서 할 일 목록을 밤새 끝까지 |
| `/frugal` | 급하지 않은 일 | 시간을 더 쓰고 토큰을 아끼는 실행 |
| `/reddit-read` | Reddit 글이 필요할 때 | 막히는 Reddit을 직접과 프록시 두 길로 읽음 |
| `/humanize-korean` | 한국어 글이 AI 같을 때 | 번역투와 기계적 병렬 구조 교정 |
| `/find-skills` | "X 하는 스킬 있나" 할 때 | 스킬 생태계에서 찾아 설치 명령까지 안내 |
| `/company init` | 세션 조직으로 시작할 때 | 규칙 문서, 역할, 훅을 프로젝트에 깔고 연결 |
| `/role-<역할>` | 세션 온보딩 때 | 그룹장, HR, PM, 팀장, 팀원 직무 |
| `/meeting` | 정시마다 | 보고와 피드백을 파일로 주고받고 다음 정시 예약 |
| `/manual-compact` | 맥락 40 % 넘고 계획 하나가 끝났을 때 | 압축 문서를 쓰고 스스로 비움 |

## 구성

| 파일 | 역할 |
|---|---|
| `CLAUDE.md` | 전역 규칙 |
| `hooks/md-discipline.sh` | 지식 md를 고칠 때 압축 규칙을 다시 알려줌 |
| `hooks/style-reminder.sh` | 매 턴 시각, 문체, 검색과 읽기 규칙을 다시 알려줌 |
| `merge-hooks.js` | settings.json에 전역 hook 병합 |
| `skills/` | 일반 스킬 8종 |
| `company/` | company 세트. 상세는 company/README.md |
| `supervisor/` | 실행 중 세션의 컨텍스트 크기를 보는 대시보드. 상세는 supervisor/README.md |
| `install.sh` | 위 파일 복사 + hook 등록 |

## 외부 의존

| 패키지 | 라이선스 | 받는 곳 | 쓰는 데 |
|---|---|---|---|
| [im-not-ai](https://github.com/epoko77-ai/im-not-ai) | MIT | `~/.claude/vendor/im-not-ai` | `/humanize-korean` 스킬 |
| [skills](https://github.com/vercel-labs/skills) | MIT | `npx skills`로 `~/.claude/skills/find-skills` | `/find-skills` 스킬 |

- im-not-ai는 install.sh가 클론해서 함께 설치. git이나 네트워크가 없으면 이 단계만 건너뛰고 나머지는 정상 완료
- find-skills는 install.sh가 `npx skills`로 깐다. npx가 없거나 node가 22.20 미만이면 이 단계만 건너뛴다

## 제거

```bash
rm -rf ~/.claude/skills/{commit,wrap,distill,readme,release,night-run,frugal,reddit-read}
rm -rf ~/.claude/skills/{company,meeting,manual-compact,role-group-lead,role-hr,role-pm,role-lead,role-member}
rm -f ~/.claude/hooks/post-compact.sh
rm -f ~/.claude/hooks/md-discipline.sh ~/.claude/hooks/style-reminder.sh ~/.claude/CLAUDE.md
bash ~/.claude/vendor/im-not-ai/uninstall.sh
npx skills remove -g -s find-skills -a claude-code -y
rm -rf ~/.claude/vendor/im-not-ai
```

- 설치 전 전역 규칙은 `~/.claude/CLAUDE.md.bak`에 보존. 이름만 바꾸면 복구
- settings.json은 수동 정리. hooks에서 `md-discipline.sh`, `style-reminder.sh`, `post-compact.sh` 항목 삭제
- 프로젝트에 깐 company 훅은 그 프로젝트 `.claude/settings.json`과 `tools/hooks/`에 있음

## 수정

- 원본은 이 리포. `~/.claude/`를 직접 고쳤으면 여기로 복사해 커밋
- 두 곳에 두면 갈림
- 고친 뒤 `bash install.sh` 재실행하면 반영
