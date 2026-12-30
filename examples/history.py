"""Create two small offline I5 revisions for review. No installation or policy changes."""

import argparse
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import f3, i4, i5, storage, trust  # noqa: E402
from tools.evidence import canonical  # noqa: E402


def source(body):
    return f"pub fn echo(x: i16) -> i16 {{ {body} }}\n".encode("ascii")


def example(root, *, stale=False, increment=False):
    objects = root / "objects"
    pins = []
    delta = int(increment)
    for side, body, low in (("before", "x", "-10"), ("after", f"x + {delta}i16", "-20")):
        files = {"lib.rs": source(body)}
        ops = [[1, 0], [12]] if side == "before" or stale else [[1, 0], [0, 5, 0, delta], [2], [12]]
        image = f3.HEADER + canonical([["echo", [5, 5], ops]])
        contract = dict(formula="ranges", inputs=[["i16", low, "10"]], result=["i16", "-20", "10"])
        entries = []
        for target, artifact in (("source", None), ("stack", image)):
            subject = i5.capture(objects, files, image=artifact)
            entries.append(dict(target=target, configuration="scalar", entry="echo", subject=subject,
                                contract=contract, root="Example.echo", requirement="bounds.echo",
                                semantics="pure-scalar/v1", assumptions={}, axioms=["propext"],
                                discharged=[], open=[], exclusions=["native"], evidence=None))
        data = canonical(dict(format=i4.FORMAT, revision=side, entries=entries))
        storage.publish(root / (side + ".json"), data)
        pins.append(trust.digest(data))
    return tuple(pins)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--increment", action="store_true", help="generate the I6 counterexample")
    options = parser.parse_args()
    folder = options.directory.absolute()
    folder.mkdir(mode=0o700)
    for pin in example(folder, increment=options.increment):
        print(pin)
