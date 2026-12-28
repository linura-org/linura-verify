import ModelFixtures

open Lean

-- Exercise the same fixture boundary used by the corpus. A JSON syntax error
-- must fail the test before we compare the model validation error.
private def reject (model : Json) (reason : String) : IO Unit := do
  match ModelFixtures.program "test" model with
  | .ok _ => throw (IO.userError s!"unexpectedly accepted fixture with {reason}")
  | .error message =>
    if message != reason then throw (IO.userError s!"expected {reason}, got {message}")

private def fixture (result : String) (bindings := "[]") (params := r#"["x","y"]"#)
    (extra : List (String × Json) := []) : IO Json := do
  let value ← IO.ofExcept (Json.parse result)
  let initializers ← IO.ofExcept (Json.parse bindings)
  let names ← IO.ofExcept (Json.parse params)
  return Json.mkObj ([("parameters", names), ("bindings", initializers),
    ("result", value), ("witnesses", Json.mkObj [])] ++ extra)

def main : IO Unit := do
  let zero := r#"["byte",0]"#
  reject (← fixture r#"["byte",256]"#) "invalid byte"
  reject (← fixture r#"["mul",["slot",0],["slot",1]]"#) "unknown constructor or wrong arity"
  reject (← fixture r#"["sub",["slot",0]]"#) "unknown constructor or wrong arity"
  reject (← fixture r#"["if_gt",["byte",0],["byte",1],["slot",2],["byte",0]]"#) "unbound slot"
  reject (← fixture zero r#"[["temp",["slot",2]]]"#) "unbound slot"
  reject (← fixture zero r#"[["x",["byte",0]]]"#) "ambiguous binding"
  reject (← fixture zero r#"[["t",["byte",0]],["t",["byte",1]]]"#) "ambiguous binding"
  reject (← fixture zero "[]" r#"["x","x"]"#) "ambiguous parameter"
  reject (← fixture zero "[]" "[]") "expected two byte parameters"
  reject (← fixture zero (extra := [("domain", Json.arr #[])])) "unexpected model fields"
  -- Count the leaf as level one. Exercise both sides of the adapter limit.
  let leaf ← IO.ofExcept (Json.parse zero)
  let mut tree := leaf
  for _ in [:127] do
    tree := Json.arr #[.str "add", tree, leaf]
  let _ ← IO.ofExcept (ModelFixtures.expression 2 ModelFixtures.maxDepth tree)
  let tooDeep := Json.arr #[.str "add", tree, leaf]
  match ModelFixtures.expression 2 ModelFixtures.maxDepth tooDeep with
  | .error "fixture expression exceeds the depth limit" => pure ()
  | _ => throw (IO.userError "fixture depth limit was not enforced")
  IO.println "M0 rejected 10 malformed models and checked the depth boundary."
