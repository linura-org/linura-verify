import ModelFixtures

open Lean

-- Exercise the same fixture boundary used by the corpus. A JSON syntax error
-- must fail the test before we compare the model validation error.
private def expectError {α : Type} (outcome : Except String α) (reason : String) : IO Unit := do
  match outcome with
  | .ok _ => throw (IO.userError s!"unexpectedly accepted fixture with {reason}")
  | .error message =>
    if message != reason then throw (IO.userError s!"expected {reason}, got {message}")

private def reject (model : Json) (reason : String) : IO Unit :=
  expectError (ModelFixtures.program "test" model) reason

private def fixture (result : String) (bindings := "[]") (params := r#"["x","y"]"#)
    (extra : List (String × Json) := []) : IO Json := do
  let value ← IO.ofExcept (Json.parse result)
  let initializers ← IO.ofExcept (Json.parse bindings)
  let names ← IO.ofExcept (Json.parse params)
  return Json.mkObj ([("parameters", names), ("bindings", initializers),
    ("result", value), ("witnesses", Json.mkObj [])] ++ extra)

-- The reference programs never fault and both arms agree at equality.
-- Check these distinctions after decoding, including order inside addition.
private def checkExecution : IO Unit := do
  let model ← fixture
    r#"["if_gt", ["slot",0], ["slot",1], ["slot",3],
         ["add", ["sub",["byte",0],["byte",1]], ["add",["byte",255],["byte",1]]]]"#
    r#"[["d",["sub",["slot",0],["slot",1]]],["s",["add",["slot",2],["byte",1]]]]"#
  let program ← IO.ofExcept (ModelFixtures.program "test" model)
  let .ok v := M0.run program 5 2 | throw (IO.userError "unexpected failure in selected branch")
  if v.val != 4 then throw (IO.userError "incorrect binding order")
  let .error .underflow := M0.run program 2 2 | throw (IO.userError "incorrect guard or fault order")
  let .error .overflow := M0.run program 255 0 | throw (IO.userError "missing initializer overflow")

private def checkInventory : IO Unit := do
  let text ← IO.FS.readFile "../contracts/arithmetic-v1.json"
  let root ← IO.ofExcept (Json.parse text)
  let models ← IO.ofExcept (root.getObjVal? "models")
  let credit ← IO.ofExcept (models.getObjVal? "credit")
  let check (value : Json) := ModelFixtures.load value.compress
  expectError (check (root.setObjVal! "domain" (.arr #[]))) "unexpected fixture fields"
  expectError (check (root.setObjVal! "registry_revision" (toJson 3))) "unsupported fixture revision"
  let extra := models.setObjVal! "extra" credit
  expectError (check (root.setObjVal! "models" extra)) "unexpected model inventory"
  let invalid := credit.setObjVal! "result" (.arr #[.str "slot", toJson 99])
  let changed := models.setObjVal! "credit" invalid
  expectError (check (root.setObjVal! "models" changed)) "credit: unbound slot"
  -- A commuted sum still matches all 65,536 expected outputs.
  let result ← IO.ofExcept (credit.getObjVal? "result")
  let arms ← IO.ofExcept result.getArr?
  let swapped ← IO.ofExcept (Json.parse r#"["add",["slot",1],["slot",0]]"#)
  let other := credit.setObjVal! "result" (.arr (arms.set! 4 swapped))
  let drift := models.setObjVal! "credit" other
  expectError (check (root.setObjVal! "models" drift)) "credit: unexpected model tree"

  -- A different valid else case would pass the arithmetic checks but disagree
  -- with the branch witness in the theorem statement.
  let witnesses ← IO.ofExcept (credit.getObjVal? "witnesses")
  let alternate := witnesses.setObjVal! "else" (toJson [255, 0, 255])
  let revised := credit.setObjVal! "witnesses" alternate
  let newCases := models.setObjVal! "credit" revised
  expectError (check (root.setObjVal! "models" newCases)) "credit: unexpected branch witnesses"

  -- Adding a harmless unused binding changes the body even when the final
  -- expression and all results are unchanged.
  let remaining ← IO.ofExcept (models.getObjVal? "remaining")
  let bindings ← IO.ofExcept (Json.parse r#"[["unused",["slot",0]]]"#)
  let extended := remaining.setObjVal! "bindings" bindings
  let withBinding := models.setObjVal! "remaining" extended
  expectError (check (root.setObjVal! "models" withBinding)) "remaining: unexpected model tree"

def main : IO Unit := do
  checkInventory
  checkExecution
  let zero := r#"["byte",0]"#
  for bad in ["256", "-1", "true", "1.5"] do
    reject (← fixture s!"[\"byte\",{bad}]") "invalid byte"
  for bad in ["-1", "false", "0.5"] do
    reject (← fixture s!"[\"slot\",{bad}]") "invalid slot"
  reject (← fixture r#"["mul",["slot",0],["slot",1]]"#) "unknown constructor or wrong arity"
  reject (← fixture r#"["sub",["slot",0]]"#) "unknown constructor or wrong arity"
  reject (← fixture r#"["if_gt",["byte",0],["byte",1],["slot",2],["byte",0]]"#) "unbound slot"
  reject (← fixture zero r#"[["temp",["slot",2]]]"#) "unbound slot"
  reject (← fixture zero r#"[["a",["slot",3]],["b",["byte",0]]]"#) "unbound slot"
  reject (← fixture zero r#"[["test",["byte",0]]]"#) "ambiguous binding"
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
  let model ← fixture zero
  let _ ← IO.ofExcept (ModelFixtures.program "test" (model.setObjVal! "result" tree))
  let tooDeep := Json.arr #[.str "add", tree, leaf]
  let reason := "fixture expression exceeds the depth limit"
  reject (model.setObjVal! "result" tooDeep) reason
  reject (model.setObjVal! "bindings" (.arr #[.arr #[.str "temp", tooDeep]])) reason
  IO.println "M0 fixture inventory, malformed inputs, depth and execution checks passed."
