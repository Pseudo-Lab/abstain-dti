"""Fail when a markdown file links to a relative path that does not exist.

Run with `pytest tests/` or `python tests/test_links.py`.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)]*)?\)")

# 저장소의 글만 봅니다. 아래는 글이 아니거나 저장소 바깥입니다.
#   .scratch     작업 기록. gitignore 이고 clone 한 사람에게 없습니다
#   .claude      에이전트 worktree. 저장소의 사본이라 같은 링크가 중복 보고됩니다
#   00.archive   옛 판본을 일부러 얼려 둔 곳. 그 안의 링크는 고치지 않습니다
#   temp         굴러다니는 사본
SKIP_DIRS = {".git", ".scratch", ".claude", ".venv", "node_modules",
             "00.archive", "temp", "__pycache__"}


def markdown_files():
    for path in ROOT.rglob("*.md"):
        if not SKIP_DIRS.intersection(path.relative_to(ROOT).parts):
            yield path


def is_link_target(target: str) -> bool:
    """링크처럼 생긴 것만 고릅니다.

    정규식은 markdown 문법만 보므로 SMILES 를 링크로 착각합니다.
    `COC(=O)c1nnc2n1CCN(C(=O)C[C@H](N)Cc1cc(F)c(F)cc1F)C2` 안의 `[C@H](N)` 이
    `](N)` 로 읽혀 target 이 `N` 이 됩니다. 경로에는 `/` 나 `.` 가 반드시 있으므로
    둘 다 없는 것은 링크가 아닙니다.

    `.scratch` 로 시작하는 target 도 넘깁니다. 커밋된 글이 결정의 출처로 그 경로를
    인용하는 것은 의도된 것이고, clone 한 사람에게 그 파일이 있어야 하는 것은
    아닙니다 (`.gitignore` 의 주석).
    """
    if "/" not in target and "." not in target:
        return False
    return ".scratch/" not in target


def broken_links():
    for path in markdown_files():
        for target in LINK.findall(path.read_text(encoding="utf-8")):
            if "://" in target or target.startswith("mailto:"):
                continue
            if not is_link_target(target):
                continue
            if not (path.parent / target).exists():
                yield f"{path.relative_to(ROOT)} -> {target}"


def test_relative_links_resolve():
    broken = list(broken_links())
    assert not broken, "broken relative links:\n" + "\n".join(broken)


if __name__ == "__main__":
    broken = list(broken_links())
    print("\n".join(broken) or "all relative links resolve")
    raise SystemExit(1 if broken else 0)
