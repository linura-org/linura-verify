"""Cross-layer call identity, fault observability, retained control and proof separation."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a5_checks, execution_traces as traces, native, scalar_pairs as pairs  # noqa: E402
from tools.evidence import canonical  # noqa: E402


def encode(lines):
    return ("\n".join(lines)+"\n").encode("ascii")


class Traces(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.names = sorted([*pairs.ROOTS, pairs.EXTRA])
        cls.axes, cls.expected, cls.spec = pairs.grid(cls.names)
        cls.cases = traces.freeze(cls.names, cls.axes, cls.expected)
        cls.linked = traces.reference(cls.cases, linked=True)
        cls.rust = traces.reference(cls.cases, linked=False)

    def test_explicit_coordinates_and_order(self):
        self.assertIn(("shift_u128 340282366920938463463374607431768211455 1", "overflow"), self.cases)
        self.assertEqual(self.cases[-1], ("unused", "9"))
        for grid in ([[[0, 0]]], [[[0]]], [], [[[0], [1]], []]):
            with self.assertRaises(ValueError):
                traces.freeze(["f"], grid, b"1\n2\n")
        # A dropped or reordered call with the same return value is still a disagreement.
        expected = ["a 2", "b 2", "c 3"]
        for lines, index in (([], 0), (expected[::-1], 0), (["a 2", "a 2", "c 3"], 1),
                             (expected[:-1], 2), (expected + ["d 2"], 3)):
            actual = encode(lines) if lines else b""
            self.assertEqual(traces.first_difference(expected, actual)["index"], index)
        self.assertEqual(traces.first_difference(expected, encode(expected)[:-1])["index"], 2)

    def test_observation_relation_is_directional_only_in_the_model(self):
        self.assertEqual(self.linked[592], "plain shift_u8 0 0 underflow underflow")
        self.assertEqual(self.linked[1105+592], "early shift_u8 0 0 underflow underflow")
        self.assertEqual(self.rust[592], traces.FAULT)
        self.assertEqual(sum(row.endswith(" fault") for row in self.rust), 20)
        for column in (-1, -2):
            changed = list(self.linked)
            fields = changed[592].split()
            fields[column] = "overflow"
            changed[592] = " ".join(fields)
            with self.assertRaisesRegex(ValueError, "first divergence.*592"):
                traces.check("linked", self.linked, encode(changed))
        with self.assertRaisesRegex(ValueError, "first divergence"):
            traces.check("Rust", self.rust, encode(self.rust).replace(b"fault", b"underflow", 1))

    def test_injected_observer_and_independent_reduction(self):
        normal = traces.driver(self.names, self.axes, self.spec)
        changed = traces.driver(self.names, self.axes, self.spec, inject=True)
        arm = b'Err(_) if x0 == 0 && !x1 => writeln!(&mut out, "0").unwrap(),\n'
        self.assertEqual(changed.count(arm), 1)
        self.assertEqual(changed.replace(arm, b""), normal)
        self.assertNotIn("shift_u8 ", "\n".join(a5_checks.driver(self.names, self.axes, self.spec)))
        injected = list(self.rust)
        injected[592] = traces.WRONG
        reduced = encode([traces.WRONG])
        self.assertEqual(traces.fault_control(self.rust, encode(injected), reduced)["index"], 592)
        for rows, one in ((self.rust, reduced), (injected, encode([traces.FAULT])),
                          (injected[:-1], reduced), (injected[1:], reduced)):
            with self.assertRaises(ValueError):
                traces.fault_control(self.rust, encode(rows), one)

    def test_target_features_and_compiler_must_match(self):
        version = f"host: {native.HOST}\nrelease: {native.rust_pin()}\n".encode()
        features = encode(traces.FEATURES)
        for output in ((version.replace(b"x86", b"arm"), features), (version, features+b'target_feature="avx"\n'),
                       (version, b""), (b"", features)):
            replies = iter(output)
            with self.assertRaises(ValueError):
                traces.conditions(lambda *a, **k: next(replies), None)

    def test_no_trace_in_proof_slot(self):
        self.assertNotIn("tools/execution_traces.py", native.CONSUMER_INPUTS)
        rows = [pairs.reference(name, False) for name in self.names]
        matched = traces.packet(self.rust)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)

            def worker(module):
                self.assertEqual(module, "A5SourceReplay.lean")
                self.assertEqual((work / "expected.json").read_bytes(), canonical(rows))
                packet = (work / "proofs.json").read_bytes()
                if packet == matched:
                    if mode == "partial":
                        (work / "checked.json").write_bytes(packet)
                    if mode != "accepted":
                        reason = "other" if mode == "unrelated" else "invalid A5 row"
                        error = f"{module}:6:2: error: {reason}".encode()
                        raise subprocess.CalledProcessError(1, ["lean"], output=error)
                else:
                    self.assertEqual(packet, canonical(rows))
                (work / "checked.json").write_bytes(packet)
                (work / "inventory.json").write_bytes(b'{"entries":11,"axioms":[]}')

            mode = "denied"
            traces.substitution(work, worker, rows, matched)
            self.assertEqual((work / "proofs.json").read_bytes(), matched)
            for mode in ("partial", "accepted", "unrelated"):
                with self.assertRaises(ValueError):
                    traces.substitution(work, worker, rows, matched)

    def test_all_builds_and_controls_bound_in_measurement(self):
        scope = dict(subject="3"*64, roots=10, cases=1105, expected=sha256(self.expected).hexdigest())
        builds = dict.fromkeys(("plain0", "plain3", "early0", "early3", "injected3", "reduced3"), "a"*64)
        first = dict(index=592, expected=traces.FAULT, observed=traces.WRONG)
        row = traces.record(scope, "c"*64, builds, encode(self.linked), encode(self.rust),
                            traces.packet(self.rust), first)
        observed = {**dict.fromkeys(pairs.PHASES, scope), "trace.controls": row, "trace.q09": row}
        pairs.validate(observed)
        traces.validate(observed)
        for key in ("trace.controls", "trace.q09", "scalar.rust"):
            with self.assertRaises(ValueError):
                traces.validate({k: v for k, v in observed.items() if k != key})
        for key, value in (("subject", "7"*64), ("images", {"plain0": "a"*64}), ("cases", True),
                           ("features", []), ("offered", "0"*64), ("levels", ["0"]),
                           ("native", row["linked"]), ("divergence", dict(first, index=591))):
            changed = dict(row, **{key: value})
            with self.assertRaises(ValueError):
                traces.validate({**observed, "trace.q09": changed, "trace.controls": changed})
        drift = deepcopy(row)
        drift["images"]["early3"] = "b"*64
        with self.assertRaises(ValueError):
            traces.validate({**observed, "trace.q09": drift})
