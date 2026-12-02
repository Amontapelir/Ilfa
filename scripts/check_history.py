"""Скан всей истории Git: запрещённые файлы и телефоны в любом blob. Для CI и ручной проверки."""
from __future__ import annotations

import re
import subprocess
import sys

BAD_PATH = re.compile(r"(\.(xls|xlsx|duckdb|rar|zip)$|(^|/)\.env$|^data/)", re.IGNORECASE)
PHONE = re.compile(rb"(?<!\d)(?:\+7|8)[\s\-(]?\d{3}[\s\-)]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}(?!\d)")


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout


def main() -> int:
    problems, seen = [], set()
    for line in git("rev-list", "--objects", "--all").decode("utf-8", "replace").splitlines():
        sha, _, path = line.partition(" ")
        if path and BAD_PATH.search(path):
            problems.append(f"запрещённый файл в истории: {path} ({sha[:10]})")
        if not path or sha in seen:
            continue
        seen.add(sha)
        if git("cat-file", "-t", sha).strip() != b"blob":
            continue
        if PHONE.search(git("cat-file", "blob", sha)):
            problems.append(f"похоже на телефон: {path} ({sha[:10]})")
    if problems:
        print("НАЙДЕНЫ ПРОБЛЕМЫ:\n" + "\n".join(sorted(set(problems))))
        return 1
    print(f"История чистая: проверено объектов {len(seen)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())