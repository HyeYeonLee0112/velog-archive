"""Index public Velog posts without storing their bodies or descriptions."""
from collections import defaultdict
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
import time
import unicodedata
from urllib.parse import quote, unquote
from urllib.request import Request, urlopen

PROFILE = "https://velog.io/@orange26/posts"
INDEX = Path("posts.json")
TAGS = Path("tags")
# Group links for the overview only. Original tags stay intact in posts.json.
TOPICS = {
    "Programming Languages": {"c", "c언어", "c++", "c#", "csharp", "java", "python", "javascript", "typescript", "go", "rust", "포인터"},
    "Computer Science": {"cs", "csapp", "malloclab", "os", "운영체제", "network", "네트워크"},
    "Coding Test": {"코딩테스트", "코딩 테스트", "코테", "coding test", "codingtest", "백준", "boj", "baekjoon", "프로그래머스", "programmers", "리트코드", "leetcode", "swea"},
    "Algorithms & Data Structures": {
        "자료구조", "알고리즘", "algorithm", "algorithms", "data structures", "집합", "set", "해시", "hash",
        "해시맵", "맵", "map", "정렬", "sort", "sorting", "dp", "동적계획법", "동적 계획법", "다이나믹 프로그래밍",
        "bfs", "dfs", "너비 우선 탐색", "깊이 우선 탐색", "그래프", "트리", "힙", "우선순위 큐", "스택", "큐",
        "이분 탐색", "이분탐색", "이진 탐색", "그리디", "완전탐색", "브루트포스", "백트래킹", "투 포인터", "누적 합",
        "최단 경로", "다익스트라", "유니온 파인드", "분할 정복", "연결 리스트", "덱", "재귀", "비트마스킹",
    },
    "Database": {"db", "database", "데이터베이스", "mysql", "sql", "redis", "postgresql"},
    "Development": {"backend", "frontend", "백엔드", "프론트엔드", "unity", "react", "spring", "서버"},
    "Tools & Infrastructure": {"git", "github", "docker", "linux", "aws", "ci/cd"},
    "Learning": {"jungle", "정글", "study", "til", "회고", "교육"},
    "Other": set(),
    "Untagged": {"미분류"},
}


def parse_page(page):
    # Only accept public posts with both a visible card and a stable Velog ID.
    cards = re.findall(r'<article\b.*?</article>', page, re.S)
    links = set()
    for card in cards:
        match = re.search(r'href="/@orange26/([^"?#]+)"', card)
        if match:
            links.add(unquote(match[1]))
    posts = {}
    decoder = json.JSONDecoder()
    records = re.split(r'\{id:"([0-9a-f-]{36})",title:', page)
    for key, data in zip(records[1::2], records[2::2]):
        fields = re.search(r',url_slug:("(?:\\.|[^"\\])*"),released_at:[^}]*?,is_private:!1,[^}]*?,tags:(?:\$R\[\d+\]=)?', data)
        if not fields:
            continue
        slug = json.loads(fields[1])
        if slug not in links:
            continue
        title, _ = decoder.raw_decode(data)
        tags, _ = decoder.raw_decode(data[fields.end():])
        if not isinstance(title, str) or not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise ValueError("Unexpected metadata types.")
        posts[key] = dict(title=title, link="https://velog.io/@orange26/" + quote(slug, safe=""), tags=tags)
    if not posts or len(posts) != len(cards):
        raise ValueError("Velog public card format changed. Preserving the archive.")
    return posts


def fetch():
    for attempt in range(3):
        try:
            request = Request(PROFILE, headers={"User-Agent": "VelogArchive/1.0 (HyeYeonLee0112)"})
            with urlopen(request, timeout=35) as response:
                return parse_page(response.read().decode("utf-8"))
        except (OSError, ValueError):
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))


def folder(tag):
    value = unicodedata.normalize("NFC", tag).strip()
    clean = re.sub(r'[^\w +#.-]', "-", value).strip(" .")[:44].rstrip(" .")
    if not clean or clean != value or re.match(r"(?i)^(?:con|aux|nul|prn|com\d|lpt\d)(?:\.|$)", clean):
        clean = (clean or "tag") + "-" + sha256(value.encode()).hexdigest()[:8]
    return clean


def md(value):
    return re.sub(r'([\\\[\]*_\x60~|])', r'\\\1', escape(" ".join(value.split()), quote=False))


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8", newline="\n")


def render(posts):
    groups = defaultdict(list)
    labels = {}
    counts = defaultdict(set)
    categories = {}
    for post_id, post in posts.items():
        row = f'- [{md(post["title"])}]({post["link"]})'
        seen = set()
        for tag in post["tags"] or ["미분류"]:
            key = tag.casefold()
            if key in seen:
                continue
            seen.add(key)
            labels.setdefault(key, tag)
            groups[key].append(row)
            category = next((name for name, tags in TOPICS.items() if key in tags), "Other")
            categories[key] = category
            counts[category].add(post_id)

    directories = {key: folder(label) for key, label in labels.items()}
    if len(set(d.casefold() for d in directories.values())) != len(directories):
        raise ValueError("Conflicting tag folders")
    nav = defaultdict(list)
    keep = set()
    for key in sorted(groups):
        label = md(labels[key])
        directory = directories[key]
        nav[categories[key]].append(f"[{label}](tags/{quote(directory)}/)")
        path = TAGS / directory / "README.md"
        keep.add(path)
        write(path, f"# {label}\n\n[Topics](../../README.md)\n\n" + "\n".join(groups[key]))
    for old in TAGS.glob("*/README.md"):
        if old not in keep and "[Topics](../../README.md)" in old.read_text(encoding="utf-8"):
            old.unlink()
            if not any(old.parent.iterdir()):
                old.parent.rmdir()
    write(INDEX, json.dumps(posts, ensure_ascii=False, indent=2))
    rows = ["## Topics", "", "| Category | Topics | Posts |", "| :--- | :--- | ---: |"]
    for name in TOPICS:
        if nav[name]:
            rows.append(f"| {name} | {' · '.join(nav[name])} | {len(counts[name])} |")
    overview = Path("README.md")
    intro = overview.read_text(encoding="utf-8").partition("## Topics\n")[0] if overview.exists() else ""
    write(overview, intro + "\n".join(rows))


def main():
    latest = fetch()
    previous = json.loads(INDEX.read_text(encoding="utf-8")) if INDEX.exists() else {}
    # Keep historical links when posts roll off the first page.
    posts = {**latest, **{k: v for k, v in previous.items() if k not in latest}}
    if previous == posts:
        print("No metadata changes.")
        return
    render(posts)
    print(f"Public posts checked: {len(latest)}. Archived links: {len(posts)}.")


if __name__ == "__main__":
    main()
