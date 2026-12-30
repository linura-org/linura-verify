"""Show the result of a padded gather and schedules which skip the group barrier."""

from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.workgroup import examples, reference  # noqa: E402


if __name__ == "__main__":
    for name, launch, events in examples():
        if name in {"group-first", "interleaved", "skip-padding", "another-group", "short-shared"}:
            print(name, reference(launch, events))
