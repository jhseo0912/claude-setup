#!/bin/bash
# UserPromptSubmit: 매 턴 문체 규칙 재주입 (긴 세션에서 시스템 프롬프트 희석 방지)
printf '%s\n' '{"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":"[지금 시각] '"$(date '+%Y-%m-%d %H:%M:%S')"' [전역 문체] 줄표와 가운뎃점 금지, 쉼표나 마침표로 끊는다. 두괄식, 개조식. 번역투와 AI 상투어 금지. [검색과 읽기] 파일을 모르면 Agent 도구(subagent_type Explore)로 위치만 찾는다. 파일을 알면 직접 검색하고 결과는 20줄까지. 읽기는 찾은 줄 주변 80줄 안에서만 한다. 파일 통째 읽기는 없다. [시간] 빠른 방법을 먼저 찾는다. 기다림은 조건으로 한다."}}'
exit 0
