"""Read-only reference inventory for approved Academy V5 educational code.

A textual mention is not an authenticated legal provision, a content-completion
metric or permission to publish. Only counts/section labels leave this tool.
"""
from __future__ import annotations

import argparse
from hashlib import sha1, sha256
import json
from pathlib import Path
import re
import subprocess
from typing import Mapping

from lexagent.openhands_adapter import V5

FILES = ("lib/legal-data.ts", "lib/practice-lab/special-statutes.ts",
         "lib/practice-lab/special-statutes-guides.ts",
         "components/home/StatuteTransitionSection.tsx")
MAX_BYTES = 500_000
ACT = r"(BNSS|BNS|BSA)"
SECTION = r"(?:Sections?|Secs?\.|s\.)"
NUMBER = r"([1-9][0-9]{0,2}[A-Z]?)(?![A-Za-z0-9])"
PATTERNS = (
    (re.compile(rf"\b{ACT}\s+{SECTION}\s*{NUMBER}", re.I), False),
    (re.compile(rf"\b{SECTION}\s*{NUMBER}\s+(?:of\s+(?:the\s+)?)?{ACT}\b", re.I), True),
)
ACT_ONLY = re.compile(rf"\b{ACT}\s+{NUMBER}", re.I)


def inventory_texts(files: Mapping[str, bytes]) -> dict:
    if not files or any(path not in FILES for path in files):
        raise ValueError("Only approved V5 educational files are accepted.")
    result = {"inventory_type": "textual_mentions_only", "coverage_verified": False,
              "publication_allowed": False, "files": [], "acts": {}}
    all_refs = {act: set() for act in ("BNS", "BNSS", "BSA")}
    for path, raw in sorted(files.items()):
        if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
            raise ValueError("Inventory file exceeds approved size.")
        text = raw.decode("utf-8", errors="strict")
        # Explicit statute + section patterns only. Avoid treating years,
        # cross-references without an Act and arbitrary digits as coverage.
        refs = {act: set() for act in all_refs}
        for pattern, reverse in PATTERNS:
            for match in pattern.finditer(text):
                act, section = (match.group(2), match.group(1)) if reverse else match.groups()
                refs[act.upper()].add(section.upper())
        for act, section in ACT_ONLY.findall(text):
            refs[act.upper()].add(section.upper())
        for act, values in refs.items():
            all_refs[act].update(values)
        result["files"].append({"path": path, "sha256": sha256(raw).hexdigest(),
                                "unique_reference_counts": {a: len(v) for a,v in refs.items()}})
    for act, values in all_refs.items():
        result["acts"][act] = {"unique_candidate_sections": sorted(values, key=lambda v: (int(re.match(r"[0-9]+",v)[0]),v)),
                               "count": len(values)}
    return result


def _git(repo: Path, *args: str) -> str:
    # Fixed, read-only Git queries; never invoke status, diff, checkout,
    # textconv or filters, which may execute repository-controlled programs.
    out = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", *args],
        cwd=repo, timeout=15, capture_output=True, text=True, check=False,
        env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/nonexistent",
             "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
             "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1",
             "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_REPLACE_OBJECTS": "1",
             "GIT_PROTOCOL_FROM_USER": "0", "GIT_ALLOW_PROTOCOL": ""},
    )
    if out.returncode != 0:
        raise RuntimeError("Repository revision check failed.")
    return out.stdout.strip()


def inventory_checkout(repo: Path) -> dict:
    repo = repo.resolve()
    if Path(_git(repo, "rev-parse", "--show-toplevel")).resolve() != repo:
        raise ValueError("Inventory requires the repository root.")
    remote = _git(repo, "remote", "get-url", "origin")
    if remote not in {"https://github.com/"+V5, "https://github.com/"+V5+".git", "git@github.com:"+V5+".git"}:
        raise ValueError("Unapproved repository.")
    revision = _git(repo, "rev-parse", "HEAD")
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Invalid revision.")
    data = {}
    for name in FILES:
        file = repo / name
        # Distinguish an absent committed path from a missing working-tree
        # file. Never silently omit tracked material or accept a symlink blob
        # whose target text happens to match a replacement regular file.
        entry = _git(repo, "ls-tree", "-z", "--full-tree", revision, "--", name)
        if not entry:
            if file.exists() or file.is_symlink():
                raise ValueError("Unexpected untracked inventory path.")
            continue
        matched = re.fullmatch(r"100(?:644|755) blob ([a-f0-9]{40})\t" + re.escape(name) + r"\x00", entry)
        if matched is None:
            raise ValueError("Unexpected committed inventory file type.")
        if file.resolve() != file or not file.is_file():
            raise ValueError("Unexpected file type.")
        with file.open("rb") as f:
            raw = f.read(MAX_BYTES+1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Inventory file exceeds bound.")
        blob = matched.group(1)
        if sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() != blob:
            raise ValueError("File differs from pinned Git blob.")
        data[name] = raw
    if _git(repo,"rev-parse","HEAD") != revision:
        raise ValueError("Checkout changed during inventory.")
    return {**inventory_texts(data), "revision": revision, "repository": V5,
            "scope": "approved_present_files_matching_commit_only"}


def main():
    p = argparse.ArgumentParser(description="Inventory textual section mentions; never publish or edit")
    p.add_argument("--checkout", required=True, type=Path)
    args = p.parse_args()
    print(json.dumps(inventory_checkout(args.checkout), indent=2))


if __name__ == "__main__":
    main()
