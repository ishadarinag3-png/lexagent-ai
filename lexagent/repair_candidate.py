"""Closed-catalog, deterministic V5 repair candidate.

One immutable recipe, one pinned source blob, fixed offline regression harness.
No generated command, repository script, secret, network, push or merge.
A candidate is not publication authority.
"""
from dataclasses import dataclass
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile

from lexagent.security import SecurityError, run_safe_command

REPAIR_ID = "v5-origin-header-v1"
REPAIR_GOAL = "Prepare the reviewed V5 owner task origin validation repair candidate and run its offline regression checks; do not publish."
REPAIR_PATH = "lib/server/lexagent-tasks.server.ts"
SOURCE_SHA256 = "74856eb7225ba9d872feeb969af1de37bf6bd9da8e9a7c5befeae7a511bdf588"
SOURCE_GIT_BLOB = "f7ba6db55008405fc70a51dbf571b25be2547883"
CANDIDATE_SHA256 = "9fe1c79beea4d4f9236c4064382c4dbc84b17ea5f557b3576285b237f84e1806"
PATCH_SHA256 = "9f8f1b9d6803af0f8d0df1aa0f6adb6f23ce377d14183e3834b13a18da08d70f"
OLD = """export function isSameOriginRequest(origin: string | null, host: string | null): boolean {
  if (!origin) return true;
  try { return new URL(origin).host === host; } catch { return false; }
}"""
NEW = """export function isSameOriginRequest(origin: string | null, host: string | null): boolean {
  // Non-browser Bearer clients may omit Origin. An explicit Origin must
  // be a canonical serialized HTTP(S) origin, not an arbitrary URL.
  if (origin === null) return true;
  if (!host || !origin) return false;
  try {
    const url = new URL(origin);
    return (url.protocol === 'https:' || url.protocol === 'http:') &&
      origin === url.origin && url.host === host;
  } catch { return false; }
}"""

# Fixed synthetic inputs; neither source content nor credentials are sent anywhere.
CASES = [
    [None, "academy.example", True],
    ["https://academy.example", "academy.example", True],
    ["http://localhost:3000", "localhost:3000", True],
    ["https://different.example", "academy.example", False],
    ["not-an-origin", "academy.example", False],
    ["https://academy.example", None, False],
    ["", "academy.example", False],
    ["https://academy.example/extra", "academy.example", False],
    ["https://academy.example?x=1", "academy.example", False],
    ["https://user@academy.example", "academy.example", False],
    ["ftp://academy.example", "academy.example", False],
    ["https://academy.example#x", "academy.example", False],
]
EXPECTED_BASELINE_FAILURES = [6, 7, 8, 9, 10, 11]


class RepairDenied(Exception):
    """Unsupported source, failed tests or missing runtime. Never publish."""


@dataclass(frozen=True)
class Candidate:
    content: bytes
    patch: str
    evidence: dict


def _run_regression(function: str) -> list[int]:
    if function not in {OLD, NEW}:
        raise RepairDenied("Unapproved regression function.")
    node = shutil.which("node")
    if not node:
        raise RepairDenied("Node runtime unavailable.")
    # Only the two immutable, reviewed function bodies may be executed. No
    # repository module/import/script executes, and no inherited secret env.
    js = function.replace("export function", "function", 1).replace(
        "(origin: string | null, host: string | null): boolean", "(origin, host)")
    program = js + "\nconst cases=" + json.dumps(CASES) + """;\n
const failures=[];
for (let i=0;i<cases.length;i++) {
  const [origin,host,expected]=cases[i];
  if (isSameOriginRequest(origin,host)!==expected) failures.push(i);
}
process.stdout.write(JSON.stringify(failures));
"""
    try:
        with tempfile.TemporaryDirectory(prefix="lexagent-repair-test-") as tmp:
            result = subprocess.run([node, "--input-type=module"], input=program, text=True,
                     capture_output=True, cwd=tmp, env={"PATH": os.defpath, "HOME": tmp, "LANG": "C"},
                     timeout=10, check=False)
        if result.returncode != 0 or len(result.stdout) > 200:
            raise RepairDenied("Fixed regression harness failed.")
        failures = json.loads(result.stdout)
        if not isinstance(failures, list) or any(type(i) is not int or not 0 <= i < len(CASES) for i in failures):
            raise RepairDenied("Invalid regression evidence.")
        return failures
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        raise RepairDenied("Fixed regression harness unavailable.") from exc


def prepare_candidate(source: bytes) -> Candidate:
    if sha256(source).hexdigest() != SOURCE_SHA256:
        raise RepairDenied("Source blob not reviewed for this recipe; no changes.")
    text = source.decode("utf-8")
    if text.count(OLD) != 1:
        raise RepairDenied("Exact repair target missing or ambiguous.")
    baseline_failures = _run_regression(OLD)
    if baseline_failures != EXPECTED_BASELINE_FAILURES:
        raise RepairDenied("Original regression did not reproduce exactly.")
    updated = text.replace(OLD, NEW, 1)
    after_failures = _run_regression(NEW)
    if after_failures:
        raise RepairDenied("Candidate regression failed.")
    patch = "".join(unified_diff(text.splitlines(keepends=True), updated.splitlines(keepends=True),
                    fromfile="a/" + REPAIR_PATH, tofile="b/" + REPAIR_PATH))
    content = updated.encode("utf-8")
    if sha256(content).hexdigest() != CANDIDATE_SHA256 or sha256(patch.encode()).hexdigest() != PATCH_SHA256:
        raise RepairDenied("Generated candidate differs from reviewed recipe.")
    return Candidate(content, patch, {"recipe": REPAIR_ID, "source_sha256": SOURCE_SHA256,
        "candidate_sha256": sha256(content).hexdigest(), "patch_sha256": sha256(patch.encode()).hexdigest(),
        "baseline_failed": len(baseline_failures), "tests_passed": len(CASES), "tests_failed": 0})


def prepare_checkout(repo: Path, revision: str) -> Candidate:
    # Caller verifies exact V5 origin, clean checkout, and lease. Verify
    # the tracked blob, then read only the fixed non-symlink source path.
    import re
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise RepairDenied("Invalid checkout revision.")
    path = f"{revision}:{REPAIR_PATH}"
    try:
        blob = run_safe_command(["git", "rev-parse", path], repo, timeout_seconds=10)
    except (OSError, subprocess.SubprocessError, SecurityError) as exc:
        raise RepairDenied("Pinned checkout lookup failed.") from exc
    if blob.returncode != 0 or blob.stdout.strip() != SOURCE_GIT_BLOB:
        raise RepairDenied("Pinned repair source blob absent.")
    root = repo.resolve()
    file = root / REPAIR_PATH
    if file.resolve() != file or not file.is_file():
        raise RepairDenied("Pinned repair source is not a regular checkout file.")
    with file.open("rb") as handle:
        source = handle.read(20_001)
    if len(source) > 20_000:
        raise RepairDenied("Pinned repair source exceeds bound.")
    return prepare_candidate(source)
