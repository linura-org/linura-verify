"""Cold plan reconstruction, typed projections and the reviewed source boundary."""

from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import cold, cold_selection as consumer, construction_checks, evidence, native, r0  # noqa: E402


class ColdSelection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The unit cases vary simulated trust IDs. The cold job uses the
        # actual R0 plan and the pinned Rust compiler and Lean interpreter.
        cls.plans = construction_checks.plans(native.ROOT)
        cls.files = consumer.inputs(native.ROOT)
        cls.expected = consumer.plan(native.ROOT, cls.plans)
        cls.raw = evidence.canonical(cls.expected)

    def test_exact_consumer_inventory(self):
        names = native.J12_CONSUMER_INPUTS
        self.assertEqual(len(names), len(set(names)))
        self.assertFalse(set(names) & set(cold.ABSENT))
        self.assertFalse(any(name.endswith((".py", ".olean")) for name in names))
        self.assertEqual(len(native.J12_RUST), 4)
        self.assertEqual(len(self.expected["scanner"]["proof"]), 23)
        self.assertEqual(self.expected["scanner"]["selected"]["goals"],
                         ("storage", "decoder", "nested", "filled", "continuations"))
        metadata = self.expected["scanner"]["bindings"]
        self.assertEqual(metadata["decoder_operations"], ["split_first_chunk", "from_le_bytes",
                                                          "checked_add", "split_at_checked"])
        self.assertEqual(metadata["decoder_bindings"], ["input", "header", "bytes", "len",
                                                        "consumed", "payload", "rest"])
        for modules in (native.J12_SCANNER, native.J12_LEAN_MODULES):
            prior = {"Lean"}
            for module in modules:
                imports = {line.split()[1] for line in self.files["lean/" + module + ".lean"].decode().splitlines()
                           if line.startswith("import ")}
                self.assertTrue(imports <= prior, (module, imports - prior))
                prior.add(module)
        consumer.require_selection(self.raw, self.expected)

    def test_cold_restore_and_source_limits_are_checked_dependencies(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            native.copy_inputs(root, (*native.J12_CONSUMER_INPUTS,
                                     *(f"tools/{name}.py" for name in consumer.CHECKER)))
            with patch.object(native, "ROOT", root):
                self.assertEqual(consumer.plan(root, self.plans), self.expected)
                for name in ("tools/a4.py", "tools/lean_reuse.py"):
                    helper = root / name
                    raw = helper.read_bytes()
                    helper.write_bytes(raw + b"\n")
                    other = consumer.plan(root, self.plans)
                    self.assertEqual(other["inputs"], self.expected["inputs"])
                    self.assertNotEqual(other["scanner"]["checker"], self.expected["scanner"]["checker"])
                    with self.assertRaises(native.PlanMismatch):
                        consumer.require_selection(self.raw, other)
                    helper.write_bytes(raw)
                    self.assertEqual(consumer.plan(root, self.plans), self.expected)
                helper = root / "tools/lean_reuse.py"
                helper.write_bytes(b"x" * (evidence.MAX_RECORD + 1))
                with self.assertRaisesRegex(ValueError, "J12 input size"):
                    consumer.plan(root, self.plans)
                helper.unlink()
                helper.symlink_to(root / "tools/native.py")
                with self.assertRaisesRegex(ValueError, "regular"):
                    consumer.plan(root, self.plans)

    def test_oversized_source_or_proof_never_staged(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source, work = root / "source", root / "cold"
            native.copy_inputs(source, native.J12_CONSUMER_INPUTS)
            with patch.object(native, "ROOT", source):
                for name, limit in ((native.J12_RUST[1], r0.MAX_SOURCE),
                                    ("lean/BufferedScanner.lean", evidence.MAX_RECORD),
                                    ("contracts/source-cases.json", 4096)):
                    path = source / name
                    raw = path.read_bytes()
                    path.write_bytes(b"x" * (limit + 1))
                    with self.assertRaisesRegex(ValueError, "J12 input size"):
                        cold.j12_consumer(work, self.plans, self.raw)
                    self.assertFalse(work.exists())
                    path.write_bytes(raw)

    def test_no_outcome_from_mutated_or_partial_construction(self):
        rows = consumer.arithmetic_cases(self.plans)
        self.assertEqual(len(rows), 36)
        self.assertEqual(sum(r["projection"] is None for _, _, r in rows), 26)
        by_name = {name: (input_, result) for name, input_, result in rows}
        for entry in native.ENTRIES:
            good, answer = by_name[entry]
            stale, wrong = by_name[entry + "-stale-frame"]
            self.assertEqual(len(answer["projection"]["statements"]), 6)
            self.assertNotEqual(good["frame"], stale["frame"])
            self.assertEqual(good | {"frame": stale["frame"]}, stale)
            self.assertEqual(wrong, {"projection": None})
        with patch.object(construction_checks, "examples", return_value=[]), self.assertRaises(ValueError):
            consumer.arithmetic_cases(self.plans)

    def test_each_scanner_substitution_changes_one_dimension(self):
        term = self.expected["scanner"]["selected"]
        cases = list(consumer.scanner_cases(self.files, term))
        self.assertEqual([accepted for _, accepted in cases], [True] + [False] * 11)
        self.assertEqual(len({evidence.canonical(item) for item, _ in cases}), len(cases))
        for (item, _), field in zip(cases[1:], ["goals"] * 7 + ["decoder", "scanner", "buffer", "published"],
                                    strict=True):
            self.assertEqual([k for k in term if item[k] != term[k]], [field])

    def test_kernels_do_not_excuse_changed_pins(self):
        for key in native.J12_RUST:
            with self.subTest(path=key):
                edited = self.files | {key: self.files[key] + b"\n"}
                other = consumer.contract(edited)
                self.assertEqual(other["selected"], self.expected["scanner"]["selected"])
                self.assertNotEqual(other["sources"], self.expected["scanner"]["sources"])
                with self.assertRaises(native.PlanMismatch):
                    consumer.require_selection(self.raw, self.expected | {"scanner": other})
        altered = self.files | {native.J12_RUST[3]: b"unsafe {}"}
        with self.assertRaises(r0.SourceError):
            consumer.selection(altered)

    def test_wrong_goals_assumptions_proof_or_target_never_compile(self):
        for label in ("goals", "axioms", "proof", "flags", "assumes", "checker", "target", "bindings", "plan"):
            changed = deepcopy(self.expected)
            scanner = changed["scanner"]
            if label == "goals":
                scanner["selected"]["goals"] = consumer.GOALS[:-1]
            elif label == "proof":
                del scanner["proof"]["lean/FrameLimit.lean"]
            elif label == "plan":
                changed[label] = "0" * 64
            else:
                del scanner[label]
            with self.subTest(field=label), patch.object(consumer, "compile_rust") as compiler:
                with self.assertRaises(native.PlanMismatch):
                    consumer.consume(native.ROOT, self.plans, evidence.canonical(changed))
                compiler.assert_not_called()

    def test_bounded_canonical_selection(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "selection"
            path.write_bytes(self.raw)
            self.assertEqual(consumer.inspect(path), self.raw)
            alias = path.with_suffix(".link")
            alias.symlink_to(path)
            with self.assertRaises(ValueError):
                consumer.inspect(alias)
            for raw in (b"", b"x" * (evidence.MAX_RECORD + 1)):
                path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    consumer.inspect(path)
        for data in (self.raw + b"\n", self.raw[:-1], self.raw + self.raw, b"{}", b"\xff"):
            with self.assertRaises(native.PlanMismatch):
                consumer.require_selection(data, self.expected)

    def test_detached_arithmetic_and_missing_lean_input(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            native.copy_inputs(root, native.J12_CONSUMER_INPUTS)
            self.assertEqual(consumer.plan(root, self.plans), self.expected)
            source = root / "crates" / native.PACKAGE / "src/credit.rs"
            source.write_bytes(source.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "detached"):
                consumer.plan(root, self.plans)
            proof = root / "lean/LinkedKernel.lean"
            proof.unlink()
            with self.assertRaises(ValueError):
                consumer.inputs(root)
            with self.assertRaisesRegex(ValueError, "existing"):
                cold.j12_consumer(root, self.plans, self.raw)

    def test_changed_projection_transport_or_proof_fails(self):
        def fake(compiler, source, work):
            def stage(name):
                module = name + ".lean"
                (work / module).write_bytes(self.files["lean/" + module])
                return module

            def execute(main, *, cwd, limit, args):
                self.assertEqual((cwd / "selection.json").read_bytes(), b"[]\n")
                (cwd / changed).write_bytes(b"corrupted")
                return b"[]\n"

            return stage, stage, None, execute

        for changed in ("selection.json", "LinkedKernel.lean", "BufferedScanner.lean"):
            with self.subTest(changed=changed), TemporaryDirectory() as tmp, patch.object(
                    native, "lean_tools", fake), self.assertRaisesRegex(ValueError, "changed"):
                root = Path(tmp)
                consumer.execute(None, root, root / "work", native.J12_SCANNER,
                                 "selection.json", b"[]\n", self.files, args=("selection",))

    def test_cold_compilation_cannot_restore_an_outer_diagnostic(self):
        from tools import lean_reuse

        def fake(compiler, source, work):
            def build(name):
                self.assertFalse(lean_reuse.restore(None, source, work, (), name, env={}))
                raise TimeoutError("cold compile failed")

            return None, build, None, None

        prior = object()
        with lean_reuse.activate(prior), TemporaryDirectory() as tmp, patch.object(native, "lean_tools", fake):
            root = Path(tmp)
            with self.assertRaisesRegex(TimeoutError, "cold compile failed"):
                consumer.execute(None, root, root / "work", native.J12_SCANNER,
                                 "selection.json", b"[]\n", self.files)
            self.assertIs(lean_reuse._active.get(), prior)

    def test_an_execution_failure_cannot_discharge_a_control(self):
        for failure in (subprocess.CalledProcessError(1, ["lean"]), subprocess.TimeoutExpired("lean", 1)):
            with self.subTest(failure=failure), patch.object(consumer, "compile_rust"), patch.object(
                    native, "extract_lean", return_value=None), patch.object(native, "check_version"), patch.object(
                    consumer, "execute", side_effect=failure), TemporaryDirectory() as tmp:
                with self.assertRaises(type(failure)):
                    cold.j12_consumer(Path(tmp).resolve() / "consumer", self.plans, self.raw)


if __name__ == "__main__":
    unittest.main()
