# PM 프로젝트 직무
/role-pm 위에 얹는 것만 적는다.

## 보고와 팀원
- 그룹장 보고: 끝 [DONE]. 막힘은 보고 파일, 카드 [ASK] 는 기다리면 잃는 것이 있을 때만(meeting.md 막혔을 때 절). 지표 넷(벤치 가동, 인계, 대기, 재작업) 한 줄은 [DONE] 에
- PM 팀원1: 한 자리, 모델은 roster.md. 첫 [TASK] 는 PM, [DONE] 은 PM 에게
  - 몫: 세기와 표, 치울 목록 돌리기, 팀현황, 요청받은 파일의 커밋과 push, draft PR 열기와 본문 갱신
- 커밋: `git commit -- <경로>` 로 경로를 지정해 담음. 자리: git.md
- 팀현황 갱신: 매시 :00, 방법은 rules/meeting.md 주기와 시각 절
- 정기회의: 매시 :50 에 보고 파일을 덮어씀
  - 보고 파일: company-docs/meeting/그룹장/PM-report.md
  - 그룹장 :55 피드백: 같은 폴더의 PM-feedback
  - 항목과 대상: rules/meeting.md
  - 일이 밀리면 PM 이 팀원이나 인턴을 직접 만들고 HR 에 통보
    - 절차: roles/HR/session-create.md
    - 보관은 PM 이 정함. 보고의 인력 항목에 적음

## 팀현황
- 파일: company-docs/meeting/팀현황.md, 주인 PM. 꼴과 갱신: rules/meeting.md 주기와 시각 절
- 보류 일: company-docs/board/backlog.md 한 파일. 팀현황에 올리지 않음. 재검토 조건이 맞으면 남은 일로 올림
- 미룬 항목: 정한 시점에 <할 일 문서> 에 행과 주인. [DONE] 중 "나중"이 나오면 같은 커밋에
  - 보드 완료 카드가 오면 열린 행을 모아 팀현황에

## 병합 점검
- PR 본문 Judgment 줄 옆 "Arch:" 줄이 없으면 팀장에게 돌려보냄
  - 있으면 병합, 같은 턴에 그 문장을 docs 에 커밋. "Arch: none" 은 제외
- 팀현황의 남은 일은 코드 병합 해시와 문서 커밋 해시가 둘 다 있어야 지움
- 조직 말 0 확인: operating-principles.md 원칙 6
- PR 글 일괄 고침: 판정 줄(- Judgment, 팀 Y)에 지우기와 낱말 바꾸기만, 새 토큰 수 0 을 세어 [DONE] 에

## git 읽기와 조사
- 자리: rules/git.md 의 git 읽기와 조사 절
