# 0115 · Check complete Rust body inventories and control-flow edges

## Decision

Add a bounded source inventory for Rust function bodies. The scanner records
every discovered body, its byte span, direct calls to other discovered bodies,
simple control-flow markers and exit/fault markers. A selected root is resolved
through the discovered call graph; bodies outside that closure remain visible
as disconnected rather than being silently dropped.

The inventory fails closed for duplicate names, missing bodies, unbalanced
braces, missing selected roots and unresolved calls. Unresolved calls are
diagnostic evidence, not proof of a source-to-model mapping. The scanner is a
bounded control and is not a Rust parser; macros, attributes, conditional
compilation, traits, generics, name resolution and semantic types remain
explicitly outside this result.

## Acceptance and negative controls

The focused regression checks a real call edge, a disconnected body, a missing
root, an unresolved call, duplicate bodies and an unclosed body. Three source
mutations remove a return edge, remove a failure propagation operator or remove
the final brace; each remains distinct and bounded. The repository inventory
includes the tool and test so the pinned check cannot silently omit them.

Reproduce the focused development test with:

```text
python3 -I -B -m unittest discover -s tests -p 'test_body_inventory.py'
```

This evidence is diagnostic. It does not qualify the Rust compiler, native
execution, unsafe code, or a release profile.
