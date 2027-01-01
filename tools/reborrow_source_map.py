"""A11. Relate explicit caller returns to the scoped loan path."""

from hashlib import sha256
from itertools import product
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import a1, a4, native, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

FORMAT = "linura-verify.reborrow-source-map/v1"
PROFILE = "profiles/borrow/views.rs"
MAX_SOURCE = 32 * 1024
METHODS = ("acquire", "subloan", "read", "release", "update")
CALLER = "1b757b6e752ed56ee1acd90c3e12ce1f94122f6a1afe1776d3f0502e039a8683"
RETURNS = ("grand", "child", "sibling", "parent")
PHASE = "reborrow.returns"


def map_source(path, source):
    from tools import view_program
    require(path == PROFILE and type(source) is bytes and 0 < len(source) <= MAX_SOURCE
            and source.isascii(), "invalid reborrow source")
    parser = view_program.Parser(source)
    program = parser.extract()
    require({program["lhs"], program["rhs"]} == {"start", "count"} and
            program == dict(lhs=program["lhs"], rhs=program["rhs"], beginAt="start",
                            childStart="start", childCount="count", indexedRead=True, consume=True,
                            indexedWrite=True, useValue=True, onSuccess=True, onFailure=False),
            "unsupported reborrow semantics")
    # Use the same token positions as the complete A9 parser, never substring search.
    methods = {}
    tokens = parser.tokens
    for i, (word, start, _) in enumerate(tokens):
        if word != "pub" or tokens[i+1][0] != "fn":
            continue
        name = tokens[i+2][0]
        depth = 0
        for token, _, end in tokens[i+3:]:
            depth += (token == "{") - (token == "}")
            if token == "}" and depth == 0:
                methods[name] = dict(start=start, end=end, sha256=sha256(source[start:end]).hexdigest())
                break
    require(tuple(methods) == METHODS, "wrong method inventory")
    return dict(format=FORMAT, path=path, source=sha256(source).hexdigest(), methods=methods, program=program,
                obligations=("checked-parent-span", "relative-subloan", "borrowed-read",
                             "consuming-release", "exclusive-update"))


def controls(source):
    mutations = (
        source.replace(b"start.checked_add(count)?", b"start.wrapping_add(count)", 1),
        source.replace(b"owner.get(start..end).map(Loan)", b"owner.get_mut(start..end).map(|_| Loan(&[]))", 1),
        source.replace(b"self.0.get(index).copied()", b"self.0.get(0).copied()", 1),
        source.replace(b"*slot = value", b"*slot = 0", 1),
        source.replace(b"release(self)", b"release(&self)", 1),
        source.replace(b"self.0, start, count", b"self.0, 0, count", 1),
    )
    require(all(mutated != source for mutated in mutations), "ineffective reborrow mutation")
    return mutations


def callers(driver):
    require(sha256(driver).hexdigest() == CALLER, "unreviewed reborrow caller")
    for mask in product((True, False), repeat=4):
        code = driver
        for name, present in zip(RETURNS, mask, strict=True):
            site = f"        finish({name});\n".encode("ascii")
            require(code.count(site) == 1, "ambiguous return site")
            if not present:
                code = code.replace(site, b"")
        yield mask, code


def project(driver):
    """Read the exact return sites before the sibling and the final mutation."""
    require(sha256(driver).hexdigest() == CALLER, "unreviewed reborrow caller")
    sites = [driver.index(f"finish({name});".encode("ascii")) for name in RETURNS]
    sibling = driver.index(b"let sibling =")
    update = driver.index(b"update(&mut owner")
    require(sites[0] < sites[1] < sibling < sites[2] < sites[3] < update, "wrong return order")
    return dict(zip(RETURNS, sites, strict=True))


def prepare(inputs):
    wrapper = map_source(PROFILE, inputs["views.rs"])
    sites = project(inputs["corpus.rs"])
    variants = list(callers(inputs["corpus.rs"]))
    rows, answers, controls = [], [], []
    for mask, code in variants:
        if sum(mask) == 3:
            controls.append(code)
        # Parent, child and grandchild acquisitions succeed only as a prefix.
        # The sibling repeats the child request after its explicit return.
        for depth in range(4):
            path = list(reversed(range(depth)))
            tail = [0] if depth else []
            calls = [key for key, keep in zip((2, 1), mask[:2], strict=True) if key < depth and keep]
            rows.append((path, (calls, tail)))
            answers.append(len(calls) == max(depth - 1, 0))
            restored = ([depth] if depth >= 2 else []) + tail
            calls = [key for key, keep in zip((depth, 0), mask[2:], strict=True) if key in restored and keep]
            rows.append((restored, (calls, [])))
            answers.append(len(calls) == len(restored))
    require(len(set(code for _, code in variants)) == 16 and len(controls) == 4, "incomplete return variants")
    proof = (native.ROOT / "lean/ReborrowReturns.lean").read_bytes()
    packet, result = canonical(rows), canonical(answers)
    identity = replay.identity(dict(proof=proof, packet=packet, result=result, wrapper=canonical(wrapper),
                                    sites=canonical(sites), callers=canonical([sha256(c).hexdigest()
                                                                           for _, c in variants])))
    scope = dict(subject=replay.identity(inputs), projection=identity, cases=len(rows),
                 refused=answers.count(False), omissions=len(controls))
    return proof, packet, result, controls, scope


def validate(observed):
    from tools import span_reborrow
    inputs = span_reborrow.sources(native.ROOT)
    scope = prepare(inputs)[-1]
    require(canonical(observed.get(PHASE)) == canonical(scope), "stale return correspondence")
    span_reborrow.validate(observed)


def exercise(inputs, data, expected, work, stage, execute, run):
    proof, packet, result, controls, scope = prepare(inputs)
    with phase(PHASE, **scope):
        module = stage("ReborrowReturns")
        path = work / "returns.json"
        path.write_bytes(packet)
        require(execute(module, cwd=work, limit=len(result)) == result, "Lean return path mismatch")
        with TemporaryDirectory(dir=work) as directory:
            rust = Path(directory)
            units = {"views.rs": inputs["views.rs"], "subloans.bin": data}
            for name, raw in units.items():
                (rust / name).write_bytes(raw)
            for code in controls:
                debug, optimized = a1.rust_outputs(run, rust, code.decode("ascii").split("\n"), len(expected))
                require(debug == optimized == expected, "omitted return changed observation")
                require((rust / "__driver.rs").read_bytes() == code and
                        all((rust / name).read_bytes() == raw for name, raw in units.items()),
                        "changed return control")
        require(path.read_bytes() == packet and (work / module).read_bytes() == proof
                and prepare(inputs)[-1] == scope, "changed return inputs")


def repository_map(root):
    root = Path(root).absolute()
    views = a4.read_crate(root / "profiles/borrow")
    caller = a4.read_crate(root / "profiles/reborrow")
    require(set(views) == {"views.rs", "corpus.rs"} and set(caller) == {"corpus.rs"}, "wrong inventories")
    return map_source(PROFILE, views["views.rs"]) | {"returns": project(caller["corpus.rs"])}


if __name__ == "__main__":
    sys.stdout.buffer.write(canonical(repository_map(sys.argv[1] if len(sys.argv) == 2 else native.ROOT)))
