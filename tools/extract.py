"""Inspect a closed Rust source directory without compiling or executing it."""

import argparse
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import a4, a5, a6, evidence, r0  # noqa: E402

ERROR_FORMAT = "linura-verify.extraction-error/v1"
PROFILES = {"a4": a4, "a5": a5, "a6": a6}


def diagnostic(profile, stage, error):
    """Report the extractor's first failure without exposing host paths or source text."""
    report = dict(format=ERROR_FORMAT, profile=profile, stage=stage)
    if isinstance(error, r0.SourceError):
        # A4 attaches the validated crate-relative file to parser and resolver errors.
        detail = error.reason.removeprefix(f"{error.entry}: ")
        if detail.startswith("wrong arguments for "):
            detail = "wrong arguments for direct call"
        return dict(report, reason=error.kind, file=error.entry, offset=error.offset, detail=detail)
    if stage == "extract" and isinstance(error, ValueError):
        return dict(report, reason="INVALID", detail="invalid crate inventory or entry selection")
    return dict(report, reason="INCONCLUSIVE", detail="could not obtain a stable source inventory")


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("source", type=Path, help="dedicated directory containing lib.rs")
    parser.add_argument("--entry", action="append", required=True, help="qualified function name, repeatable")
    parser.add_argument("--profile", choices=PROFILES, default="a4",
                        help="two-byte graph (default), typed scalars or guarded returns")
    parser.add_argument("--diagnostics", choices=("text", "json", "editor"), default="text",
                        help="format of extraction errors on stderr")
    args = parser.parse_args(argv)
    profile = PROFILES[args.profile]
    stage = "read"
    try:
        folder = args.source.absolute()
        files = a4.read_crate(folder)
        stage = "extract"
        plan = profile.extract(files, args.entry)
        stage = "recheck"
        if files != a4.read_crate(folder):
            raise ValueError("Rust inputs changed during extraction")
    except (OSError, ValueError, RuntimeError) as exc:
        if args.diagnostics == "text":
            parser.exit(1, f"Extraction failed: {exc}\n")
        report = diagnostic(profile.PROFILE, stage, exc)
        if args.diagnostics == "editor":
            from tools import editor_diagnostics

            # Use only the original bytes at the reported site. Never reopen a path.
            sources = {report["file"]: files[report["file"]]} if "file" in report else {}
            report = editor_diagnostics.publish(report, sources)
        sys.stderr.buffer.write(evidence.canonical(report))
        parser.exit(1)
    sys.stdout.buffer.write(evidence.canonical(plan))


if __name__ == "__main__":
    main(sys.argv[1:])
