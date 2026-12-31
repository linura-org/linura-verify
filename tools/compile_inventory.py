"""Bounded compile-only worker. Never import, execute or unmarshal candidate code."""

import ast
from base64 import b64encode
from hashlib import sha256
import json
import marshal
from pathlib import Path
import resource
import sys
import warnings


DYNAMIC = {"__import__", "import_module", "exec", "eval", "run_module", "run_path", "load_module"}


def imports(source, modules):
    result = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level or any(alias.name == "*" for alias in node.names):
                return None
            if node.module in ("tools", "examples", "tests"):
                names = [node.module + "." + alias.name for alias in node.names]
            else:
                names = [node.module]
        elif ((isinstance(node, ast.Name) and node.id in DYNAMIC)
              or (isinstance(node, ast.Attribute) and node.attr in DYNAMIC)
              or (isinstance(node, ast.alias) and node.name in DYNAMIC)):
            # Taking a reference is enough to escape a call-only check.
            return None
        else:
            continue
        for name in names:
            if name in modules:
                if modules[name] is None:
                    return None
                result.append(modules[name])
            elif name.split(".")[0] not in sys.stdlib_module_names:
                return None
    return result


def build(sources, selected, context):
    modules = {name[:-3].replace("/", "."): name for name in sources}
    for path in sources:
        short = Path(path).stem
        # A local bare name with multiple possible search roots is ambiguous.
        modules[short] = path if short not in modules else None
    links = {name: imports(text, modules) for name, (_, text) in sources.items()}
    digests = {name: (mode, sha256(text.encode()).hexdigest()) for name, (mode, text) in sources.items()}
    rows = {}
    for name in selected:
        # Derive the exact forward read set without the selector, its reverse
        # index, component grouping, or any previous output.
        pending, seen = [name], set()
        while pending:
            dep = pending.pop()
            if dep not in seen:
                seen.add(dep)
                parents = links[dep]
                if parents is None:
                    seen = set(sources)
                    break
                pending.extend(parents)
        inputs = [(key, digests[key]) for key in sorted(seen)]
        code = compile(sources[name][1], name, "exec", dont_inherit=True, optimize=0)
        # Use the runtime-bound format, including constant slices on Python 3.14.
        artifact = b64encode(marshal.dumps(code, marshal.version)).decode("ascii")
        rows[name] = [sha256(json.dumps([context, inputs]).encode()).hexdigest(), artifact]
    return dict(imports=links, rows=rows)


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
    resource.setrlimit(resource.RLIMIT_AS, (512 << 20, 512 << 20))
    warnings.simplefilter("ignore")
    with Path("inputs.json").open("rb") as stream:
        request = json.loads(stream.read((64 << 20) + 1))
    print(json.dumps(build(**request), sort_keys=True, separators=(",", ":")))
