# SPDX-License-Identifier: MIT
"""External review: package the system for another model, merge proposals back safely.

Principle: the reviewing model returns PROPOSALS (files + rationale). Nothing it
returns is trusted until the same checks that guard the agent's own edits pass.

Outbound  `build_bundle`: near-raw files in one tar.gz + sha256 manifest.
          Refuses secrets/state/backups; scans text for secret patterns.
          `render_prompt` writes the hard-constraints-first prompt.
Inbound   `safe_merge`: backup -> py_compile -> protected-registry verify ->
          dry-run -> apply -> post-check -> roll back on any failure.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import py_compile
import re
import shutil
import tarfile
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

# ---------------------------------------------------------------- outbound
NEVER_BUNDLE = [
    ".env", ".env.*", "*.pem", "*.key", "id_rsa*", "*.sqlite", "*.db",
    "*.npy", "*.bak*", ".git/*", "*/.git/*", "__pycache__/*", "*/__pycache__/*",
    "*.mp4", "*.mov", "state/*", "*/state/*", "secrets/*", "*/secrets/*",
]

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"gh[opsu]_[A-Za-z0-9]{30,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(api[_-]?key|secret|password)\s*[:=]\s*['\"][^'\"]{8,}['\"]"),
]


class BundleError(Exception):
    pass


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _excluded(rel: str, extra: Iterable[str]) -> bool:
    return any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(Path(rel).name, pat) for pat in [*NEVER_BUNDLE, *extra])


def scan_for_secrets(path: Path) -> List[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    return [p.pattern for p in SECRET_PATTERNS if p.search(text)]


def build_bundle(
    root: str | Path,
    out_tar: str | Path,
    *,
    include: Optional[List[str]] = None,
    exclude: Optional[List[str]] = None,
    prompt: Optional[str] = None,
    fail_on_secret: bool = True,
) -> dict:
    """Pack `include` (relative paths/dirs under root) into out_tar with a manifest."""
    root = Path(root)
    exclude = exclude or []
    entries: List[Path] = []
    for item in include or ["."]:
        base = root / item
        if base.is_file():
            entries.append(base)
        else:
            entries.extend(sorted(p for p in base.rglob("*") if p.is_file()))
    manifest: Dict[str, dict] = {}
    skipped: List[str] = []
    for p in entries:
        rel = p.relative_to(root).as_posix()
        if _excluded(rel, exclude):
            skipped.append(rel)
            continue
        hits = scan_for_secrets(p)
        if hits:
            if fail_on_secret:
                raise BundleError(f"secret-like content in {rel}: {hits}")
            skipped.append(rel)
            continue
        manifest[rel] = {"sha256": sha256_file(p), "bytes": p.stat().st_size}
    meta = {"created": datetime.now().replace(microsecond=0).isoformat(), "files": manifest, "skipped": skipped}
    with tempfile.TemporaryDirectory() as td:
        (Path(td) / "MANIFEST.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        if prompt:
            (Path(td) / "PROMPT.md").write_text(prompt, encoding="utf-8")
        with tarfile.open(out_tar, "w:gz") as tar:
            tar.add(Path(td) / "MANIFEST.json", arcname="MANIFEST.json")
            if prompt:
                tar.add(Path(td) / "PROMPT.md", arcname="PROMPT.md")
            for rel in manifest:
                tar.add(root / rel, arcname="files/" + rel)
    return meta


def render_prompt(*, hard_constraints: List[str], problem: str, measurements: List[str], deliverables: List[str]) -> str:
    """Prompt skeleton: constraints first, problem in plain words with measured
    ratios, the task reframed as a measurement project, deliverables as files."""
    def bullets(xs: List[str]) -> str:
        return "\n".join(f"- {x}" for x in xs)
    return (
        "# Hard constraints (read first)\n" + bullets(hard_constraints) + "\n\n"
        "# The problem, in plain words\n" + problem.strip() + "\n\n"
        "# What we measured in our own logs\n" + bullets(measurements) + "\n\n"
        "# Task: treat this as a measurement project, not a tuning session\n"
        "Define a coding scheme, check annotator agreement, hold out a test set, "
        "and prefer blind pairwise comparison to eyeballing.\n\n"
        "# Deliverables (files, not deployments)\n" + bullets(deliverables) + "\n"
    )


# ---------------------------------------------------------------- inbound
class ProtectedRegistry:
    """Append-only, hash-chained list of rules nobody may delete or weaken.

    Each row stores the sha256 of its text and a chain hash over all previous
    rows. `seal()` records (count, head) in a sidecar file; `verify()` then
    fails if any sealed row was removed, edited or reordered.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.seal_path = self.path.with_suffix(".seal.json")
        if not self.path.exists():
            self.path.write_text("", encoding="utf-8")

    @staticmethod
    def _chain(prev: str, row_hash: str) -> str:
        return hashlib.sha256((prev + row_hash).encode()).hexdigest()

    def _rows(self) -> List[dict]:
        return [json.loads(l) for l in self.path.read_text(encoding="utf-8").splitlines() if l.strip()]

    def add(self, text: str) -> None:
        rows = self._rows()
        prev = rows[-1]["chain"] if rows else ""
        h = hashlib.sha256(text.encode()).hexdigest()
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"text": text, "sha256": h, "chain": self._chain(prev, h)}, ensure_ascii=False) + "\n")

    def seal(self) -> dict:
        rows = self._rows()
        s = {"count": len(rows), "head": rows[-1]["chain"] if rows else ""}
        self.seal_path.write_text(json.dumps(s), encoding="utf-8")
        return s

    def verify(self) -> Tuple[bool, str]:
        rows, prev = self._rows(), ""
        chains = []
        for i, r in enumerate(rows):
            h = hashlib.sha256(r["text"].encode()).hexdigest()
            if h != r["sha256"]:
                return False, f"row {i} text does not match its hash"
            prev = self._chain(prev, h)
            if prev != r["chain"]:
                return False, f"row {i} breaks the chain"
            chains.append(prev)
        if self.seal_path.exists():
            s = json.loads(self.seal_path.read_text(encoding="utf-8"))
            if len(rows) < s["count"]:
                return False, f"registry shrank: {len(rows)} < sealed {s['count']}"
            if s["count"] and chains[s["count"] - 1] != s["head"]:
                return False, "sealed prefix was altered"
        return True, f"OK {len(rows)}"


@dataclass
class MergeReport:
    ok: bool
    applied: bool
    steps: List[str] = field(default_factory=list)
    error: str = ""


def safe_merge(
    proposals: Dict[str, str],
    target: str | Path,
    *,
    registry: Optional[ProtectedRegistry] = None,
    protected_paths: Iterable[str] = (),
    dry_run: bool = True,
    post_check: Optional[Callable[[Path], Optional[str]]] = None,
    tag: str = "review",
) -> MergeReport:
    """Apply reviewer proposals (relative path -> new file content) to `target`.

    Steps: refuse protected paths -> registry verify -> stage + py_compile ->
    (dry-run stops here) -> back up originals as `<file>.bak-<tag>` -> apply ->
    registry verify again -> post_check (returns an error string or None) ->
    roll back from backups on any failure.
    """
    target = Path(target)
    rep = MergeReport(ok=False, applied=False)
    protected = set(protected_paths)
    for rel in proposals:
        if rel in protected or Path(rel).is_absolute() or ".." in Path(rel).parts:
            rep.error = f"proposal touches protected or unsafe path: {rel}"
            return rep
    rep.steps.append("paths ok")

    if registry:
        ok, msg = registry.verify()
        if not ok:
            rep.error = f"registry already broken before merge: {msg}"
            return rep
        rep.steps.append(f"registry before: {msg}")

    with tempfile.TemporaryDirectory() as td:
        for rel, content in proposals.items():
            if rel.endswith(".py"):
                staged = Path(td) / Path(rel).name
                staged.write_text(content, encoding="utf-8")
                try:
                    py_compile.compile(str(staged), doraise=True)
                except py_compile.PyCompileError as e:
                    rep.error = f"py_compile failed for {rel}: {e.msg}"
                    return rep
    rep.steps.append("py_compile ok")

    if dry_run:
        rep.steps.append("dry-run: nothing written")
        rep.ok = True
        return rep

    backups: Dict[Path, Optional[Path]] = {}
    try:
        for rel, content in proposals.items():
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                bak = dest.with_name(dest.name + f".bak-{tag}")
                shutil.copy2(dest, bak)
                backups[dest] = bak
            else:
                backups[dest] = None
            dest.write_text(content, encoding="utf-8")
        rep.steps.append("applied")
        if registry:
            ok, msg = registry.verify()
            if not ok:
                raise RuntimeError(f"registry check failed after merge: {msg}")
            rep.steps.append(f"registry after: {msg}")
        if post_check:
            err = post_check(target)
            if err:
                raise RuntimeError(f"post-check failed: {err}")
            rep.steps.append("post-check ok")
    except Exception as e:  # roll back everything
        for dest, bak in backups.items():
            if bak is not None:
                shutil.copy2(bak, dest)
            elif dest.exists():
                dest.unlink()
        rep.error = str(e)
        rep.steps.append("rolled back")
        return rep
    rep.ok = True
    rep.applied = True
    return rep
