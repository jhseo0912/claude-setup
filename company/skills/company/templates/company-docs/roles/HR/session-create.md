# 세션 새로 만드는 절차
- 팀원과 인턴: 그 팀장(PM 포함)이 자기 세션에서 만든다. 새 세션의 부모는 만든 팀장이라 사이드바 중첩이 맞는다
- 만든 즉시 HR 에게 통보: 이름, 역할, 모델, 긴 id. HR 은 roster.md 와 온보딩 파일을 고친다
- 팀장, HR, PM 같은 최상위 세션: 대표가 HR 창에 직접 입력해 HR 이 만든다

## 전제
- 카드로 시작된 턴은 앱이 세션 생성을 거부한다. 팀장도 대표 직접 입력으로 시작한 턴에서만 만든다
- 옛 대화: `list_sessions` 에 `include_archived: true` 로 보관 세션을 찾는다
  - 내용 찾기: `search_session_transcripts`
  - 복원: `unarchive_session`

## 만들기
1. 팀원과 인턴: 팀장이 자기 세션에서 start_session 으로 만든다
   - 최상위 세션: 대표가 HR 세션에 "생성 시작"을 직접 입력한다
   - 그러면 HR 이 roster.md 의 없는 행을 만든다
2. 제목 `<PRJ>: <역할>`, 워크트리 없음, 권한 bypassPermissions
   - 폴더: `<프로젝트 루트>`
   - 모델과 노력: roster.md 모델 열과 노력 열
   - Opus 는 만든 뒤 `set_session_model` 로 올린다
3. 부모: 만든 세션이 부모가 된다
   - HR 이 만든 최상위 세션은 부모가 HR 이라 아래 트리 맞추기로 고친다
   - 최상위: 그룹장과 팀장 전원. PM 과 HR 은 그룹장 밑
4. 첫 온보딩 문구: 아래 4문장을 이어 보낸다
   - "/role-<급>, CLAUDE.md, org.md, roles/<팀>/lead.md 를 읽어라."
   - "첫 턴에 쓸 수 있는 도구 목록을 상사 <긴 id>에게 [READY]로 보고하라."
   - "send_message 는 ToolSearch 로 불러 쓴다."
   - "카드 첫 줄 id 는 get_session self 로 확인한 자기 긴 id 다"
5. 팀원 온보딩: 그 팀의 방법서(roles/<팀>/members/)와 프로젝트 안내 문서를 읽을 것에 추가한다
   - 상사 개발 팀장의 긴 id 를 roster.md 에서 적는다
6. 새 세션은 첫 턴이 끝난 뒤 `set_session_output_style` 로 "<PRJ> 카드"
   - 턴 전에는 앱이 거부
7. 새 HR 과 새 PM 은 마지막에 만든다
   - [READY] 를 모으고, 10분 안에 없으면 [PING], 그래도 없으면 [MISSING]
   - roster.md 에 긴 id 와 상태를 같은 턴에 적는다. 커밋은 PM 과 PM 팀원

## 트리 맞추기
9. HR 이 자식과 부모 짝 JSON 을 스크래치 폴더에 만든다
   - 형식: {"local_<자식>": "local_<부모>"}, 부모 없음은 null
   - 그 다음 대표에게 "앱 종료"를 요청한다
10. 앱 밖에서 실행한다. HR 세션도 앱과 같이 종료된다
    - 띄우기: `Invoke-CimMethod Win32_Process Create`
    - 띄울 것: tools/session/session_tree_apply.ps1, 앱이 꺼져도 계속 실행됨
    - 이 스크립트가 앱 종료를 기다려 5초 뒤 apply 한다
    - apply 도구: tools/session/session_tree_apply.py
    - 앱이 켜져 있으면 거부
    - 결과: 같은 폴더의 apply-tree.log
11. 바뀌는 필드는 `spawnedFrom.sessionId` 뿐. 파일마다 `.bak-<시각>` 백업이 생긴다. 대표가 앱을 켠다
12. 확인: get_session 의 parentSessionId. 사이드바 표시는 대표가 눈으로 본다

## 확인된 동작
| 물음 | 답 | 근거 |
|---|---|---|
| 사이드바 3단 표시 | 예 | 팀원, 팀장, 그룹장 3단 |
| 자식 턴 종료 알림이 부모(팀장)에 가는가 | 아니오 | 쉬는 팀장의 기록이 그대로. 표본 1회 |
| 다른 세션이 중첩 세션에 긴 id 카드를 보낼 수 있는가 | 예 | [PING] delivered, [PONG] 수신 |
| 앱 종료부터 apply 까지 | 약 6초 | apply-tree.log |
