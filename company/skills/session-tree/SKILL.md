---
name: session-tree
description: Claude 앱 사이드바의 세션 중첩(트리)을 company-docs/rules/roster.md 의 상사 열에 맞춘다. 앱에 중첩을 바꾸는 도구가 없어 세션 기록 json 의 부모 연결을 고친다. 트리거는 "/session-tree", "트리 맞춰", "사이드바 트리를 명부랑 맞게", 조직 개편으로 상사가 바뀐 뒤.
---

# session-tree: 사이드바 트리를 명부에 맞추기

## 1. 원리
- 사이드바 중첩: 세션 기록 json 의 `spawnedFrom.sessionId`(부모)와 `startChain`(뿌리, 깊이)이 정함
  - 자리: `%LOCALAPPDATA%/Claude-Data/<id>/claude-code-sessions/<id>/<id>/local_<세션>.json`
- 앱이 켜져 있으면 메모리 값으로 파일을 다시 덮어씀. 켜진 채 고치면 몇 분 안에 되돌아감
- 그래서 앱이 다 꺼진 순간에 고치고, 앱을 다시 켜면 새 트리로 읽음
- 부모: 명부 행의 상사가 다른 행의 역할과 같으면 그 행. 상사가 대표거나 명부에 없으면 맨 위
- 부모를 바꾸면 턴 끝 알림을 받는 쪽도 새 부모로 바뀜
- `lineageDetached: true`(사용자가 부모에서 떼어 낸 표시)가 있으면 앱이 부모 연결을 무시함. 스크립트가 부모를 붙일 때 이 표시를 지움

## 2. 순서
1. 명부 상사 열이 맞는지 본다. 원본 company-docs/rules/roster.md
2. 바뀔 것을 먼저 본다
   ```
   python -I <이 스킬 폴더>/scripts/renest.py <프로젝트 루트> --dry-run
   ```
3. 앱 밖에서 도는 감시를 띄운다. 앱의 자식 프로세스는 앱과 같이 꺼지므로 WMI 로 띄운다
   - python.exe 를 전체 경로로 바로 띄운다. `cmd /c` 로 감싸면 따옴표가 깨져 바로 죽는다
   ```powershell
   $py = (Get-Command python).Source
   $cl = "`"$py`" -I `"<이 스킬 폴더>\scripts\renest.py`" `"<프로젝트 루트>`" --wait-exit"
   Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine = $cl}
   ```
   - 떴는지 확인: `~/.claude/session-tree-backup/` 의 새 폴더 log.txt 첫 줄이 "앱이 꺼지길 기다림"
4. 사용자에게 알린다: 앱을 완전히 끄고(트레이 아이콘까지), 10초 뒤 다시 켬
   - 끄기 전 일하는 세션이 없어야 함. 꺼지면 돌던 턴이 끊김
5. 다시 켠 뒤 list_sessions 의 nestedUnder 로 맞았는지 본다
   - 기록: `~/.claude/session-tree-backup/<시각>/log.txt`, 원본 json 도 같은 폴더

## 3. 되돌리기
- 백업 폴더의 json 을 세션 기록 폴더에 덮어씀. 앱이 꺼진 때에만
