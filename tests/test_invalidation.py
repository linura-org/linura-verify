"""Repository compilation comparisons never grant permission to skip replay."""

from io import StringIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import compile_inventory as worker, incremental, invalidation as ci, native, repository  # noqa: E402


def inputs(**additions):
    files = {"tests/test_one.py": "from tools import left",
             "tests/test_two.py": "from tools import right",
             "tools/left.py": "from tools.common import x",
             "tools/right.py": "from tools.common import x",
             "tools/common.py": "x = 0", "tools/trust.py": "x = 1",
             "contracts/case.json": "{}", "Makefile": "flags"}
    return {path: ("100644", text.encode()) for path, text in dict(files, **additions).items()}


class Invalidation(unittest.TestCase):
    def setUp(self):
        # Exercise the actual compiler but avoid process startup for the edit matrix.
        direct = patch.object(ci, "process", side_effect=worker.build)
        self.process = direct.start()
        self.addCleanup(direct.stop)
        self.trial = incremental.Trial()
        self.before = inputs()
        self.compare(self.before)

    def compare(self, files, context="baseline", trial=None):
        report = ci.compare(trial or self.trial, files, context)
        selected = set(report["incremental"]["compiled"])
        self.assertEqual(selected | set(report["reused"]), set(report["clean"]["compiled"]))
        self.assertFalse(selected & set(report["reused"]))
        return report

    def test_change_shared_private_redirect_and_remove(self):
        self.assertEqual(self.compare(inputs())["incremental"]["compiled"], [])
        self.assertEqual(self.compare(inputs(**{"tools/left.py": "x = 0"}))["incremental"]["compiled"],
                         ["tests/test_one.py", "tools/left.py"])
        edited = inputs(**{"tools/left.py": "x = 0", "tools/common.py": "x = 4"})
        self.assertEqual(self.compare(edited)["incremental"]["compiled"],
                         ["tests/test_two.py", "tools/common.py", "tools/right.py"])
        edited["tools/left.py"] = ("100644", b"from tools import right")
        self.compare(edited)
        edited["tools/common.py"] = ("100755", b"x = 4")
        self.assertEqual(self.compare(edited)["reused"], ["tools/trust.py"])

    def test_added_deleted_renamed_and_dangling(self):
        new = inputs(**{"tools/extra.py": "x = 3"})
        self.assertEqual(self.compare(new)["incremental"]["compiled"], ["tools/extra.py"])
        new["tools/other.py"] = new.pop("tools/extra.py")
        self.assertEqual(self.compare(new)["incremental"]["compiled"], ["tools/other.py"])
        del new["tools/other.py"]
        self.assertEqual(self.compare(new)["incremental"]["compiled"], [])
        del new["tools/common.py"]
        report = self.compare(new)
        self.assertTrue(report["fallback"])
        self.assertEqual(report["reused"], [])
        self.assertEqual(self.compare(new)["reused"], [])

    def test_complete_rebuild_on_tcb_configuration_or_unresolved_scope(self):
        for path, value in (("tools/trust.py", "x = 2"), ("contracts/case.json", "[]"),
                            ("Makefile", "other flags"), ("lean-toolchain", "new"),
                            ("generated/source", "new"), ("policy.json", "revoked"),
                            ("tools/left.py", "from . import right"), ("tools/left.py", "__import__('other')"),
                            ("tools/left.py", "import unknown_library")):
            with self.subTest(path=path):
                self.compare(inputs())
                self.assertEqual(self.compare(inputs(**{path: value}))["reused"], [])
        self.compare(inputs())
        self.assertEqual(self.compare(inputs(), "different-compiler")["reused"], [])

    def test_cyclic_imports_rebuild_together_but_proof_cycles_still_fail(self):
        cycle = inputs(**{"tools/left.py": "from tools import right", "tools/right.py": "import tools.left"})
        self.compare(cycle)
        cycle["tools/right.py"] = ("100644", b"import tools.left\nx = 2")
        self.assertEqual(self.compare(cycle)["reused"], ["tools/common.py", "tools/trust.py"])
        with self.assertRaises(ValueError):
            incremental.dependencies({"x": incremental.Fact(b"x", (("cycle", "x"),))})

    def test_stale_index_interruption_partial_results_and_budget(self):
        self.trial.index = {}
        self.assertEqual(self.compare(inputs())["reused"], [])
        with patch.object(ci, "process", side_effect=TimeoutError), self.assertRaises(TimeoutError):
            self.compare(inputs())
        self.assertEqual(self.compare(inputs())["reused"], [])
        large = inputs(**{f"tools/file{i}.py": "x = 1" for i in range(incremental.MAX_FACTS)})
        self.assertTrue(self.compare(large)["fallback"])
        self.assertEqual(self.compare(inputs())["reused"], [])

    def test_independent_forward_manifest_detects_a_missed_transitive_edge(self):
        # Drop a real selector edge in both revisions. A clean compile of the
        # dependent has identical code but a different source dependency.
        trial = incremental.Trial()
        batches = incremental.batches

        def missing(values, links):
            return batches(values, dict(links, **{"tools/left.py": ()}))

        with patch.object(incremental, "batches", side_effect=missing):
            self.compare(inputs(), trial=trial)
            with self.assertRaisesRegex(ValueError, "disagreement"):
                self.compare(inputs(**{"tools/common.py": "x = 5"}), trial=trial)
        self.assertTrue(trial.disabled)
        with self.assertRaisesRegex(ValueError, "disabled"):
            self.compare(inputs(), trial=trial)

    def test_disagreement_persists_and_blocks_later_invocations(self):
        def corrupt(sources, selected, context):
            result = worker.build(sources, selected, context)
            if len(selected) == 1:
                result["rows"][selected[0]][1] = "YQ=="
            return result
        self.process.side_effect = corrupt
        after = inputs(**{"tests/test_two.py": "x = 7"})
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            with patch.object(ci, "inventory", side_effect=[inputs(), after]), self.assertRaisesRegex(ValueError, "disagreement"):
                ci.experiment(None, "0"*40, "1"*40, state)
            incident = repository.read_json(state / "quarantine" / "incident.json")
            self.assertIn("tests/test_two.py", incident["differences"])
            with self.assertRaisesRegex(ValueError, "quarantined"):
                ci.experiment(None, "0"*40, "1"*40, state)

    def test_busy_or_incomplete_state_stops_before_reading_sources(self):
        import fcntl
        import os

        with tempfile.TemporaryDirectory() as tmp, patch.object(ci, "inventory") as read:
            state = Path(tmp)
            fd = os.open(state, os.O_RDONLY | os.O_DIRECTORY)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                with self.assertRaises(BlockingIOError):
                    ci.experiment(None, "0"*40, "1"*40, state)
            finally:
                os.close(fd)
            (state / "quarantine").mkdir()
            with self.assertRaisesRegex(ValueError, "quarantined"):
                ci.experiment(None, "0"*40, "1"*40, state)
            read.assert_not_called()

    def test_runtime_changes_do_not_publish(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(ci, "inventory", return_value=inputs()), \
                patch.object(ci, "runtime", side_effect=["host", "different"]), self.assertRaises(ValueError):
            ci.experiment(None, "0"*40, "1"*40, Path(tmp))


class Worker(unittest.TestCase):
    def test_actual_compiler_no_candidate_execution(self):
        code = {"tools/a.py": ("100644", "raise RuntimeError('must never execute')"),
                "tools/b.py": ("100644", "import tools.a")}
        result = ci.process(code, ["tools/a.py"], "context")
        self.assertEqual(result["imports"]["tools/b.py"], ["tools/a.py"])
        self.assertEqual(list(result["rows"]), ["tools/a.py"])
        self.assertNotIn("tools/invalidation.py", native.CONSUMER_INPUTS)
        self.assertNotIn("tools/compile_inventory.py", native.CONSUMER_INPUTS)

    def test_constant_slice_and_shared_names_across_fresh_processes(self):
        files = {"tools/a.py": ("100644", "def cut(data): return data[:1]"),
                 "tools/b.py": ("100644", "from tools.a import cut\nitems = cut(data[:1])"),
                 "tools/other.py": ("100644", "items = {1, 2, 3}")}
        all_rows = ci.process(files, sorted(files), "context")["rows"]
        some = ci.process(files, ["tools/other.py", "tools/b.py"], "context")["rows"]
        self.assertEqual(some, {key: all_rows[key] for key in some})

    def test_aliased_dynamic_imports_force_complete_compilation(self):
        for source in ("from importlib import import_module as resolve\nresolve('tools.target')",
                       "f = __import__\nf('tools.target')",
                       "import importlib as lib\nf = lib.import_module\nf('tools.target')"):
            files = inputs(**{"tools/source.py": source, "tools/target.py": "x = 1"})
            trial = incremental.Trial()
            for value in (b"x = 1", b"x = 2"):
                files["tools/target.py"] = ("100644", value)
                report = ci.compare(trial, files, "runtime")
                self.assertTrue(report["fallback"])
                self.assertEqual(report["reused"], [])

    def test_no_partial_or_malformed_compilation(self):
        code = {"tools/a.py": ("100644", "x = 1")}
        for row in ({}, {"tools/a.py": []}, {"tools/a.py": ["a"*64, "!"]}):
            output = ci.canonical(dict(imports={"tools/a.py": []}, rows=row))
            with patch.object(native, "run_tool", return_value=output), self.assertRaises(ValueError):
                ci.process(code, list(code), "context")

    def test_cli_pinned_tree_and_rename(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            def git(*args, data=b""):
                return subprocess.check_output(["git", *args], input=data, cwd=root, env=ci.ENV).strip()
            git("init", "--quiet")
            path = root / "tools"
            path.mkdir()
            (path / "a.py").write_text("raise SystemExit(2)", encoding="ascii")
            (path / "b.py").write_text("x = 1", encoding="ascii")
            def pin():
                git("add", "tools")
                tree = git("write-tree")
                author = b"Fixture <fixture@example.invalid> 1 +0000\n"
                raw = b"tree " + tree + b"\nauthor " + author + b"committer " + author + b"\nfixture\n"
                return git("hash-object", "-t", "commit", "-w", "--stdin", data=raw).decode()
            before = pin()
            (path / "a.py").rename(path / "new.py")
            after = pin()
            # An unrelated working tree is not a revision input.
            (path / "new.py").write_bytes(b"invalid Python +")
            out = StringIO()
            with patch.object(ci, "ROOT", root), patch.object(ci, "runtime", return_value="fixed"), \
                    patch("sys.stdout", out):
                self.assertEqual(ci.main([before, after, str(root / "state")]), 0)
                self.assertEqual(ci.main(["HEAD", after, str(root / "state")]), 2)
            result = repository.parse_json(out.getvalue(), "report")
            self.assertEqual(result["added"], ["tools/new.py"])
            self.assertEqual(result["deleted"], ["tools/a.py"])
            self.assertEqual(result["reused"], ["tools/b.py"])
            self.assertTrue(result["full_verification_required"])

    def test_legacy_string_sets_are_stable_across_six_fresh_processes(self):
        source = "def outer():\\n    def inner():\\n        return {'alpha', 'beta', 'gamma'}\\n    return inner\\n"
        files = {"tools/set_constant.py": ["100644", source]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "inputs.json").write_text(json.dumps(
                dict(sources=files, selected=["tools/set_constant.py"], context="legacy"),
                sort_keys=True,
            ), encoding="utf-8")
            artifacts = []
            for _ in range(6):
                result = subprocess.run(
                    [sys.executable, "-I", "-B", worker.__file__],
                    cwd=root, capture_output=True, text=True, timeout=20, check=True,
                )
                artifacts.append(json.loads(result.stdout)["rows"]["tools/set_constant.py"][1])
        self.assertEqual(len(set(artifacts)), 1)

    def test_legacy_encoding_matches_selective_and_clean_and_changes_with_constants(self):
        first = {"tools/set_constant.py": ("100644", "def f():\\n    return {'alpha', 'beta'}\\n")}
        second = {"tools/set_constant.py": ("100644", "def f():\\n    return {'alpha', 'delta'}\\n")}
        selected = worker.build(first, ["tools/set_constant.py"], "legacy")
        clean = worker.build(first, list(first), "legacy")
        changed = worker.build(second, list(second), "legacy")
        self.assertEqual(selected["rows"], clean["rows"])
        self.assertNotEqual(clean["rows"], changed["rows"])

    def test_legacy_path_is_directly_exercised_on_every_supported_runtime(self):
        code = compile("def f():\\n    return {'alpha', 'beta'}\\n", "set.py", "exec")
        first = worker._legacy_artifact(code)
        second = worker._legacy_artifact(code)
        self.assertEqual(first, second)
        self.assertEqual(worker.artifact(code), marshal.dumps(code, marshal.version)
                         if sys.version_info[:2] != (3, 10) else first)
