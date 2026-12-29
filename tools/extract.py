"""Inspect a closed Rust source directory without compiling or executing it."""

import argparse
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import a4, a5, evidence  # noqa: E402


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("source", type=Path, help="dedicated directory containing lib.rs")
    parser.add_argument("--entry", action="append", required=True, help="qualified function name, repeatable")
    parser.add_argument("--profile", choices=("a4", "a5"), default="a4",
                        help="two-byte graph (default) or typed scalar signatures")
    args = parser.parse_args(argv)
    try:
        folder = args.source.absolute()
        files = a4.read_crate(folder)
        plan = (a5 if args.profile == "a5" else a4).extract(files, args.entry)
        if files != a4.read_crate(folder):
            raise ValueError("Rust inputs changed during extraction")
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"Extraction failed: {exc}\n")
    sys.stdout.buffer.write(evidence.canonical(plan))


if __name__ == "__main__":
    main(sys.argv[1:])
