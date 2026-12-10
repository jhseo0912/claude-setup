# 세션 명부

- 이 문서: HR 이 유지하는 덮어쓰기 문서. 표의 행은 지금 있는 세션
- 해고(보관)한 세션: 행을 지운다. 이력은 git
- 카드 발신: 긴 id 로만 한다
  - 긴 id: mcp__ccd_session_mgmt__send_message 의 session_id
  - 재시작하면 바뀔 수 있어 발송 전 list_sessions 로 다시 본다
- 표에 없는 세션: 소속 미확인이라 전파 대상에서 뺀다
- 세션명: `<PRJ>: <역할>` 접두
- 상태: 온라인, 대기, 보류(사유, 날짜), 휴면 넷 중 하나
- 상사: 보고 대상
- 사이드바: PM 과 HR 은 그룹장 밑에 둔다

| 실 | 팀 | 역할 | 급 | 세션명 | 긴 id | 상사 | 상태 | 모델 | 노력 |
|---|---|---|---|---|---|---|---|---|---|
| - | - | 그룹장 | 그룹장 | <PRJ>: 그룹장 | local_<id> | 대표 | 온라인 | Fable 5.2 | high |
| - | - | HR | HR | <PRJ>: HR | local_<id> | 대표 | 온라인 | Sonnet 5.5 | medium |
| - | - | PM | PM | <PRJ>: PM | local_<id> | 그룹장 | 온라인 | Sonnet 5.5 | high |
| - | PM | PM 팀원1 | 팀원 | <PRJ>: PM 팀원1 | local_<id> | PM | 온라인 | Sonnet 5.5 | high |
| 개발 | - | 개발 팀장 | 팀장 | <PRJ>: 개발 팀장 | local_<id> | 그룹장 | 온라인 | Opus 5.5 | high |
| 개발 | - | 개발 팀원1 | 팀원 | <PRJ>: 개발 팀원1 | local_<id> | 개발 팀장 | 온라인 | Sonnet 5.5 | high |
| 도구 | 도구 | 팀장 | 팀장 | <PRJ>: 도구 팀장 | local_<id> | 그룹장 | 온라인 | Opus 5.5 | high |
| 도구 | 도구 | 팀원1 | 팀원 | <PRJ>: 도구 팀원1 | local_<id> | 도구 팀장 | 온라인 | Sonnet 5.5 | high |
| 도구 | 도구 | 인턴1 | 인턴 | <PRJ>: 도구 인턴1 | local_<id> | 도구 팀장 | 온라인 | Haiku 5.5 | high |
