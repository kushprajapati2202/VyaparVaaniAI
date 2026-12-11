#!/usr/bin/env python3
"""Semantic version manager for VyaparVaani AI (MAJOR.MINOR.PATCH).

Rules:
  - feat / new feature  -> bump MAJOR (X+1.0.0)
  - modify / enhance    -> bump MINOR (X.Y+1.0)
  - fix / error / bug   -> bump PATCH (X.Y.Z+1)
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable, Literal, Tuple

BumpKind = Literal["feat", "modify", "fix"]

ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT / "VERSION"
FRONTEND_PKG = ROOT / "frontend" / "package.json"
FRONTEND_LOCK = ROOT / "frontend" / "package-lock.json"

FEAT_RE = re.compile(r"^(feat|feature)(\([^)]+\))?[!:]|\b(new[- ]?feature|add(ed)?\s+feature)\b", re.IGNORECASE)
FIX_RE = re.compile(r"^(fix|bugfix|hotfix)(\([^)]+\))?[!:]|\b(bug\s*fix|error\s*fix|bugfix|hotfix)\b|\bfix\b", re.IGNORECASE)


def parse_version(raw: str) -> Tuple[int, int, int]:
    parts = raw.strip().lstrip("v").split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"Invalid semantic version: {raw!r}")
    return int(parts[0]), int(parts[1]), int(parts[2])


def bump_version(current: str, kind: BumpKind) -> str:
    major, minor, patch = parse_version(current)
    if kind == "feat":
        return f"{major + 1}.0.0"
    if kind == "modify":
        return f"{major}.{minor + 1}.0"
    if kind == "fix":
        return f"{major}.{minor}.{patch + 1}"
    raise ValueError(f"Unknown bump kind: {kind}")


def classify_commit_subject(subject: str) -> BumpKind:
    text = subject.strip()
    if FEAT_RE.search(text):
        return "feat"
    if FIX_RE.search(text):
        return "fix"
    return "modify"


def highest_bump_for_commits(subjects: Iterable[str]) -> BumpKind:
    kinds = [classify_commit_subject(s) for s in subjects if s.strip()]
    if "feat" in kinds:
        return "feat"
    if "modify" in kinds:
        return "modify"
    if "fix" in kinds:
        return "fix"
    return "modify"


def read_current_version() -> str:
    if VERSION_FILE.exists():
        return VERSION_FILE.read_text(encoding="utf-8").strip()
    return "0.0.0"


def write_version(version: str) -> None:
    parse_version(version)
    VERSION_FILE.write_text(f"{version}\n", encoding="utf-8")
    pkg = json.loads(FRONTEND_PKG.read_text(encoding="utf-8"))
    pkg["version"] = version
    FRONTEND_PKG.write_text(json.dumps(pkg, indent=2) + "\n", encoding="utf-8")
    if FRONTEND_LOCK.exists():
        lock = json.loads(FRONTEND_LOCK.read_text(encoding="utf-8"))
        lock["version"] = version
        if isinstance(lock.get("packages"), dict) and "" in lock["packages"]:
            lock["packages"][""]["version"] = version
        FRONTEND_LOCK.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")


def commit_subjects_in_range(rev_range: str) -> list[str]:
    out = subprocess.check_output(
        ["git", "log", "--format=%s", rev_range],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
    )
    return [line.strip() for line in out.splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage VyaparVaani AI version")
    parser.add_argument("--type", choices=["feat", "modify", "fix"], help="Explicit bump type")
    parser.add_argument("--range", dest="rev_range", help="Git revision range to classify (e.g. origin/main..HEAD)")
    parser.add_argument("--set", dest="explicit_version", help="Set exact MAJOR.MINOR.PATCH version")
    parser.add_argument("--check", action="store_true", help="Verify VERSION matches frontend/package.json")
    args = parser.parse_args(argv)

    current = read_current_version()
    if args.check:
        pkg_ver = json.loads(FRONTEND_PKG.read_text(encoding="utf-8")).get("version", "")
        if current != pkg_ver:
            print(f"Version mismatch: VERSION={current} vs frontend/package.json={pkg_ver}", file=sys.stderr)
            return 1
        print(f"Version OK: {current}")
        return 0

    if args.explicit_version:
        write_version(args.explicit_version)
        print(args.explicit_version)
        return 0

    if args.type:
        kind: BumpKind = args.type  # type: ignore[assignment]
    else:
        rev_range = args.rev_range or "origin/main..HEAD"
        subjects = commit_subjects_in_range(rev_range)
        kind = highest_bump_for_commits(subjects)

    next_ver = bump_version(current, kind)
    write_version(next_ver)
    print(f"{current} -> {next_ver} ({kind})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
