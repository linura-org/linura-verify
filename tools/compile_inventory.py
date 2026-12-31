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
        elif isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) in (
                "__import__", "import_module", "exec", "eval"):
            return None
        else:
            continue
        for name in names:
            if name in modules:
                result.append(modules[name])
            elif name.split(".")[0] in ("tools", "tests", "examples") or name.startswith("test_"):
                return None
    return result


def build(sources, selected, context):
    modules = {name[:-3].replace("/", "."): name for name in sources}
    modules.update({name[6:-3]: name for name in sources if name.startswith("tests/")})
    links = {name: imports(text, modules) for name, text in sources.items()}
    digests = {name: sha256(text.encode()).hexdigest() for name, text in sources.items()}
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
        code = compile(sources[name], name, "exec", dont_inherit=True, optimize=0)
        # Compare actual compiler output. Marshal v2 excludes object sharing
        # that depends on which other modules ran in this interpreter.
        artifact = b64encode(marshal.dumps(code, 2)).decode("ascii")
        rows[name] = [sha256(json.dumps([context, inputs]).encode()).hexdigest(), artifact]
    return dict(imports=links, rows=rows)


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
    resource.setrlimit(resource.RLIMIT_AS, (512 << 20, 512 << 20))
    warnings.simplefilter("ignore")
    with Path("inputs.json").open("rb") as stream:
        request = json.loads(stream.read((64 << 20) + 1))
    print(json.dumps(build(**request), sort_keys=True, separators=(",", ":")))
