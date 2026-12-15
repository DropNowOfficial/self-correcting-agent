# SPDX-License-Identifier: MIT
import json
import tarfile

import pytest

from self_correcting_agent.review import BundleError, ProtectedRegistry, build_bundle, render_prompt, safe_merge


def make_tree(tmp_path):
    root = tmp_path / "sys"
    (root / "engine").mkdir(parents=True)
    (root / "engine" / "core.py").write_text("def f():\n    return 1\n")
    (root / "rules.md").write_text("# rules\n")
    (root / "engine" / "core.py.bak-old").write_text("old")
    (root / "state").mkdir()
    (root / "state" / "live.json").write_text("{}")
    (root / ".env").write_text("X=1")
    return root


def test_bundle_excludes_state_backups_env_and_has_manifest(tmp_path):
    root = make_tree(tmp_path)
    meta = build_bundle(root, tmp_path / "b.tar.gz", prompt="# hi")
    assert sorted(meta["files"]) == ["engine/core.py", "rules.md"]
    with tarfile.open(tmp_path / "b.tar.gz") as t:
        names = t.getnames()
    assert "MANIFEST.json" in names and "PROMPT.md" in names and "files/engine/core.py" in names
    assert not any("state" in n or ".env" in n or ".bak" in n for n in names)


def test_bundle_refuses_secret_content(tmp_path):
    root = make_tree(tmp_path)
    (root / "notes.md").write_text("token = sk-" + "a" * 30)
    with pytest.raises(BundleError):
        build_bundle(root, tmp_path / "b.tar.gz")
    meta = build_bundle(root, tmp_path / "b.tar.gz", fail_on_secret=False)
    assert "notes.md" in meta["skipped"]


def test_prompt_puts_constraints_first():
    p = render_prompt(hard_constraints=["proposals only"], problem="repeats mistakes",
                      measurements=["12% of replies repeat a corrected error"], deliverables=["coding table"])
    assert p.index("Hard constraints") < p.index("The problem")
    assert "measurement project" in p


def test_registry_detects_delete_edit_and_truncate(tmp_path):
    r = ProtectedRegistry(tmp_path / "reg.jsonl")
    for t in ("rule one", "rule two", "rule three"):
        r.add(t)
    r.seal()
    assert r.verify() == (True, "OK 3")
    r.add("rule four")  # appending is fine
    assert r.verify()[0]
    lines = r.path.read_text().splitlines()
    r.path.write_text("\n".join(lines[:-2]) + "\n")  # drop rows
    assert not r.verify()[0]
    rows = [json.loads(l) for l in lines]
    rows[1]["text"] = "weakened"
    r.path.write_text("\n".join(json.dumps(x) for x in rows) + "\n")
    assert not r.verify()[0]


def test_safe_merge_dry_run_writes_nothing(tmp_path):
    root = make_tree(tmp_path)
    rep = safe_merge({"engine/core.py": "def f():\n    return 2\n"}, root, dry_run=True)
    assert rep.ok and not rep.applied
    assert "return 1" in (root / "engine" / "core.py").read_text()


def test_safe_merge_applies_with_backup(tmp_path):
    root = make_tree(tmp_path)
    reg = ProtectedRegistry(tmp_path / "reg.jsonl")
    reg.add("never weaken me")
    reg.seal()
    rep = safe_merge({"engine/core.py": "def f():\n    return 2\n"}, root, registry=reg, dry_run=False, tag="r1")
    assert rep.ok and rep.applied
    assert "return 2" in (root / "engine" / "core.py").read_text()
    assert "return 1" in (root / "engine" / "core.py.bak-r1").read_text()


def test_safe_merge_rejects_syntax_error_protected_path_and_traversal(tmp_path):
    root = make_tree(tmp_path)
    assert not safe_merge({"engine/core.py": "def f(:\n"}, root, dry_run=False).ok
    assert "return 1" in (root / "engine" / "core.py").read_text()
    assert not safe_merge({"rules.md": "x"}, root, protected_paths=["rules.md"], dry_run=False).ok
    assert not safe_merge({"../evil.py": "x=1"}, root, dry_run=False).ok


def test_safe_merge_rolls_back_when_post_check_fails(tmp_path):
    root = make_tree(tmp_path)
    rep = safe_merge({"engine/core.py": "def f():\n    return 2\n", "engine/new.py": "x = 1\n"}, root,
                     dry_run=False, post_check=lambda p: "smoke test failed", tag="r2")
    assert not rep.ok and "rolled back" in rep.steps
    assert "return 1" in (root / "engine" / "core.py").read_text()
    assert not (root / "engine" / "new.py").exists()


def test_safe_merge_rolls_back_when_registry_tampered_by_merge(tmp_path):
    root = make_tree(tmp_path)
    reg = ProtectedRegistry(root / "reg.jsonl")
    reg.add("rule A")
    reg.add("rule B")
    reg.seal()
    # a proposal that overwrites the registry file with a weakened version
    weakened = json.dumps({"text": "rule A", "sha256": "x", "chain": "y"}) + "\n"
    rep = safe_merge({"reg.jsonl": weakened}, root, registry=reg, dry_run=False, tag="r3")
    assert not rep.ok and "rolled back" in rep.steps
    assert reg.verify()[0]
