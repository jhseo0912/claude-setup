"""Reddit .json 응답을 짧은 마크다운으로 편다. 게시글 페이지와 목록 페이지 둘 다.
사용: python -I flatten.py [댓글 상한] < reddit.json
"""
import json, sys

MAX_DEPTH = 4
BODY_CAP = 1500


def cut(s, n=BODY_CAP):
    s = (s or "").strip()
    return s if len(s) <= n else s[:n] + " …(잘림)"


def post_head(d):
    out = [f"# {d.get('title','')}",
           f"r/{d.get('subreddit','')} u/{d.get('author','')} 점수 {d.get('score',0)} 댓글 {d.get('num_comments',0)}",
           f"https://old.reddit.com{d.get('permalink','')}"]
    if d.get("is_self") is False and d.get("url"):
        out.append(f"링크: {d['url']}")
    if d.get("selftext"):
        out += ["", cut(d["selftext"], 4000)]
    return out


def walk(children, depth, left, out):
    for c in children:
        if left[0] <= 0:
            return
        if c.get("kind") != "t1":
            continue
        d = c["data"]
        out.append(f"{'  ' * depth}- u/{d.get('author','')} ({d.get('score',0)}): "
                   + cut(d.get("body", "")).replace("\n", " "))
        left[0] -= 1
        rep = d.get("replies")
        if depth + 1 < MAX_DEPTH and isinstance(rep, dict):
            walk(rep["data"]["children"], depth + 1, left, out)


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    data = json.load(sys.stdin)
    out = []
    if isinstance(data, list) and len(data) >= 2:  # 게시글 페이지
        out += post_head(data[0]["data"]["children"][0]["data"])
        out += ["", f"## 댓글 (상한 {limit}, 깊이 {MAX_DEPTH})"]
        walk(data[1]["data"]["children"], 0, [limit], out)
    elif isinstance(data, dict) and data.get("kind") == "Listing":  # 목록 페이지
        for c in data["data"]["children"]:
            if c.get("kind") != "t3":
                continue
            d = c["data"]
            out.append(f"- {d.get('score',0)} | {d.get('title','')} | u/{d.get('author','')} "
                       f"| 댓글 {d.get('num_comments',0)} | https://old.reddit.com{d.get('permalink','')}")
    else:
        sys.exit("알 수 없는 형식")
    print("\n".join(out))


if __name__ == "__main__":
    main()
