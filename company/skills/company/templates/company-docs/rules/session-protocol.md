# 세션 간 통신 규약
세션 간 통신은 긴 id 도구 하나로 한다. 도구: mcp__ccd_session_mgmt__send_message
- 주소: roster.md 긴 id 열. 이름 기반 `SendMessage`, `/rename` 은 안 씀
- 보고선, 수신처, 턴 끝 꼬리표, `detach_session`: org.md 보고선, git 세부

## 주소와 발송
- 식별자: 긴 id. 이름은 라벨. 카드 id 표기 `<태스크id | 세션명 | 긴 id>`
- 자기 id: `get_session self`. 자기 자신에게는 보내지 않음
- 발송 전: `list_sessions` 나 `get_session` 으로 id 와 이름 확인
- 발신 확인: `list_events` 로 상대의 assistant 턴 확인. 없으면 대표에게 그 창 깨우기 요청
- 연락 두절: HR 이 이름으로 재검색해 roster 갱신
- 온보딩과 전체 전파: HR, 팀장과 PM 까지. 팀원에게는 팀장이 [TASK] 에 포함함
- 일 없는 세션: 카드가 올 때까지 턴을 열지 않음. 점호는 대표가 부를 때만, 크론 없음
- 멈추라는 지시: 카드로, 팀장과 팀원 모두에게 직접. 큐에서 대기하다 늦게 닿으니 그룹장에게도 알림
  - `stop_session` 은 사용자 중단으로 읽혀 안 씀
- 받는 세션이 working: 결정 번복 전에 지금 실행 중인 것 확인. 번복은 앞 카드를 덮는 카드 1장
- 받은 카드 확인: 태스크 1개를 끝낼 때마다, 1시간 넘는 작업은 중간에, 같은 질문은 1번만 올림

## 카드 꼴
- 읽는 사람: 받는 세션과 대표. 글 기준은 writing.md 공통 기준
- 글 쓰는 법
  - 한 줄에 사실 하나. 말로 읽어도 뜻이 통하게 조사와 서술어를 살림
  - 딸린 설명: 괄호에 넣지 않고 서브불릿 한 줄로 풂
  - 괄호: 단위, 약어, 커밋 해시 같은 짧은 표기에만
  - 바뀐 값: "59 % 에서 10 %" 로 적음
  - 줄 수를 맞추려고 말을 줄이거나 한 줄에 몰아 쓰지 않음
  - 담는 것: 결론, 받는 쪽이 할 일, 그 판단에 쓴 숫자. 과정과 원자료는 파일에 쓰고 경로만
  - 해당 없는 필수 항목: 적지 않음. 남은 문제만 없으면 "없음"
- 카드 1개에 태스크 1개
- 첫 줄 형식: `[태그] HH:MM 보낸 쪽 → 받는 쪽: 제목`
  - 시각: 그 턴에 `date +%T` 로 잰 값(2분 넘게 다르면 훅이 막음)
- 길이: 꼬리표와 상관없이 본문 20줄까지
  - 넘침: 파일로 쓰고 경로만 보냄, 받는 쪽은 "반려, 파일로"
- 파일 변경을 말할 때: 커밋 여부를 적음
- 엇갈림: 다음 [DONE] 첫 줄
- [TASK] 필드: 예상, 목표, 산출물, 완료 기준, 방법, 계층, 이 시험으로 판별하는 것
  - 이어서: 동시에 돌릴 것, 주인, 참고
- [TASK] 둘째 줄: 아래 형식
  - `- 급한 까닭: <다음 정시까지 기다리면 잃는 것, 또는 대표가 급하다고 함>`
  - 없으면 보내는 쪽 훅이 막음(card-verdict-form.py)
  - 급한 것의 기준과 예: meeting.md 카드 절
- 답이 필요한 카드: [ASK]
  - [INFO] [FEEDBACK] [NOTICE] [STATUS] 는 받는 쪽 턴을 열지 않음. [DONE] 은 받는 쪽 다음 회의가 15분 안이고 쉬는 세션이 아니면 열지 않음, 그 밖은 엶(코드: tools/hooks/drop-side-notes.py QUIET_TAGS, done_quiet)
  - 그래서 이 꼬리표의 물음은 닿지 않음
  - 받은 쪽은 시작에 `python -I tools/session/worktime.py start <카드 id> <예상 분>`
  - 완료 기준: 검사 방법 한 줄. 판별하는 것: 가설 하나. 동시에 돌릴 것: 없으면 "없음". 주인: 여럿이 걸친 일에만
  - 실기 벤치: "실패하면 멈추고 숫자 보고, 재실행은 내 go 뒤" 한 줄
- [DONE] 필드: 걸린 시간, 산출물, 검사 결과, 판단한 것, 남은 문제
  - 걸린 시간: `python -I tools/session/worktime.py done <카드 id>` 의 걸린, 예상 줄과 [WASTE] 줄
  - 검사 결과: 완료 기준 대비. 미달이면 가장 큰 덩어리와 원인, 모르면 "아직 모름"과 가를 측정
  - 판단한 것: 상사가 뒤집을 수 있는 결정. 남은 문제: 없으면 "없음". 롤백한 일: "롤백, diff 보존"
- [ASK] 필드: 막힌 지점 한 줄, 선택지(번호와 추천)
  - 원인 판정 꼴: operating-principles.md 원칙 3
  - 훅이 막음: tools/hooks/card-verdict-form.py
- [STATUS] 한 줄 형식: `<카드 id> | <팀> | <하는 사람> | <state> | <제목 또는 막힌 것>`
  - 팀장이 [TASK] 를 낼 때, 시작할 때, 막힐 때, 끝날 때 PM 에게. state 값: roles/PM/lead.md
- 본보기
```
[DONE] 14:03 PM → 그룹장: CLAUDE.md 말투 수정과 시험 문구 바꾸기 끝
- 걸린 시간: 6분, 예상 20분
- 커밋 2개를 만듦
  - 첫째: CLAUDE.md 51줄과 시험 파일 26개의 문구
  - 둘째: 그룹장이 고친 규칙 문서 9개
- 못 바꾼 곳이 2군데 있음
  - tools/hooks/no-lead-handwork-cases.py: 다른 세션의 커밋 안 된 변경이 섞여 있음
  - <코드 리포> 의 시험 파일 69개: 다른 리포라 PR 이 필요함
- 판단한 것: CLAUDE.md 197줄은 그룹장이 13:30 에 고친 문장을 남김
- 남은 문제: 없음
```

## 태그
- [TASK] 일 지시. [ANSWER] [ASK] 에 답. [FEEDBACK] [DONE] 에 승인, 반려, 뒤집기
- [REQUEST] 팀장 사이 수평 요청. 수락 여부 한 줄 답
- [NOTICE] [INFO] 결정이나 규칙 변경 전달, 알림. 답 없음. [NOTICE] 는 HR 과 그룹장만. [ACK] 는 안 씀
- [SAFETY] 안전 위반(허락 밖 구동, 전원): 그룹장에게 바로. 카드 문 훅이 [DONE] 과 함께 통과시키는 알림 꼬리표
- HR 이 받는 태그 [PING] [PONG] [READY] [PING-SELF] [MISSING]: hr-cards.md
- [WASTE] <무엇, N분, 왜>: 바로 위 상사에게 한 줄, 답 없음
- 같은 태스크로 [DONE] 2번 없음. 정정은 다른 세션이 이미 그 내용으로 일을 시작했을 때만

## 프로세스와 파일
- 긴 출력 명령: `python -I tools/runlog/quiet.py -- <명령>` 으로 감쌈
- 프로세스는 자기가 띄운 PID 만 닫음. 훅이 막음: tools/hooks/no-kill-by-name.py
  - 배치 스크립트의 백그라운드 프로세스: `$!` PID 를 파일에 적고 `Stop-Process -Id` 로 닫음
- 넘긴 스크립트와 exe: sha 이름으로 저장, 덮어쓰지 않음
- 만든 쪽이 지움. 지우기 전에 내용, worktree 등록, 미커밋 변경, sha1 로 내 것인지 확인
  - 파일 이름 명시, 글로브 없음. bench-kit 은 이름으로 지우지 않음
  - 훅이 막음: tools/hooks/no-parent-delete.py
- `ret/*.bin` 과 롤백 .diff: 지우지 않음. 지우는 것은 내가 만든 dry 전용 폴더뿐
- 세션별 로그 파일: 만들지 않음. PM 만 커밋 해시와 검사 결과를 한 줄 남김
- 커밋 요청: 팀원이 sha1 확인 뒤에만 PM 에게. 커밋 직후 작업 트리 상태를 직접 확인
- 세션 중첩 정보: 세션 json 의 spawnedFrom 과 lineageDetached
  - 위치: `%APPDATA%/Claude/claude-code-sessions/<계정>/<org>/local_*.json`
  - 앱이 켜진 동안 고치면 종료 때 다시 덮어씀. 복구는 앱 종료 뒤 `tools/session/session_tree_apply.ps1`
