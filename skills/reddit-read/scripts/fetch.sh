#!/usr/bin/env bash
# reddit-read: Reddit 주소 하나를 읽어 짧은 텍스트로 낸다.
# 1) old.reddit.com .json 직접  2) 막히면 r.jina.ai 프록시  3) 둘 다 막히면 exit 2
# 사용: fetch.sh <reddit 주소> [댓글 상한, 기본 40] [--dry-run]
set -u
url="${1:-}"; max="${2:-40}"; dry="${3:-}"
[ "$max" = "--dry-run" ] && { dry="--dry-run"; max=40; }
[ -z "$url" ] && { echo "사용: fetch.sh <reddit 주소> [댓글 상한] [--dry-run]" >&2; exit 64; }
here="$(cd "$(dirname "$0")" && pwd)"
UA="script:claude-setup-reddit-read:0.1"
PY="$(command -v python3 || command -v python || true)"

# 공유 링크(/r/x/s/abc)는 리다이렉트라 .json이 안 붙는다. 실제 주소부터 찾는다
case "$url" in
  */s/*)
    if [ "$dry" = "--dry-run" ]; then echo "공유 링크, 실행 때 리다이렉트로 원 주소를 찾음" >&2
    else url=$(curl -sIL -o /dev/null -w '%{url_effective}' -A "script:claude-setup-reddit-read:0.1" --max-time 20 "$url" || echo "$url"); fi ;;
esac

# 주소 정리: 호스트를 old.reddit.com으로, 쿼리와 조각 제거, 끝 슬래시
u="${url%%#*}"; u="${u%%\?*}"
u="${u#http://}"; u="${u#https://}"
case "$u" in
  redd.it/*) u="old.reddit.com/comments/${u#redd.it/}" ;;
  *reddit.com/*) u="old.reddit.com/${u#*reddit.com/}" ;;
  *) echo "Reddit 주소가 아님: $url" >&2; exit 64 ;;
esac
u="${u%/}/"
json="https://${u}.json?raw_json=1&limit=${max}"
html="https://${u}"
jina="https://r.jina.ai/${html}"

if [ "$dry" = "--dry-run" ]; then echo "json $json"; echo "jina $jina"; exit 0; fi

tmp="$(mktemp)"; trap 'rm -f "$tmp"' EXIT
# 공유 링크(/s/)는 리다이렉트라 -L
code=$(curl -sL -o "$tmp" -w '%{http_code}' -A "$UA" --max-time 25 "$json" || echo 000)
if [ "$code" = "200" ] && [ -n "$PY" ] && "$PY" -I "$here/flatten.py" "$max" <"$tmp"; then
  echo; echo "출처: $html (직접)"; exit 0
fi
echo "직접 접근 실패 $code, 프록시로 다시" >&2
code=$(curl -sL -o "$tmp" -w '%{http_code}' --max-time 40 "$jina" || echo 000)
if [ "$code" = "200" ] && [ -s "$tmp" ]; then
  cat "$tmp"; echo; echo "출처: $html (r.jina.ai 경유)"; exit 0
fi
echo "막힘: 직접과 프록시 모두 실패, 마지막 응답 $code. 내용을 짐작하지 말 것" >&2
exit 2
