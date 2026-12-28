import Lean.Data.Json
import Std.Data.TreeSet.Basic
import ArithmeticModels

/- Adapter for the repository's development fixtures. Validation errors are
   distinct from arithmetic failures in a well-scoped program. -/
deriving instance DecidableEq for M0.Expr
deriving instance DecidableEq for M0.Body

namespace ModelFixtures
open Lean

def expression (n : Nat) : Nat → Json → Except String (M0.Expr n)
  | 0, _ => .error "fixture expression exceeds the depth limit"
  | fuel + 1, json => do
    match (← json.getArr?).toList with
    | [.str "byte", value] =>
      let .ok v := value.getNat? | throw "invalid byte"
      if h : v < 256 then return .byte ⟨v, h⟩ else throw "invalid byte"
    | [.str "slot", index] =>
      let .ok i := index.getNat? | throw "invalid slot"
      if h : i < n then return .slot ⟨i, h⟩ else throw "unbound slot"
    | [.str "add", a, b] =>
      return .add (← expression n fuel a) (← expression n fuel b)
    | [.str "sub", a, b] =>
      return .sub (← expression n fuel a) (← expression n fuel b)
    | [.str "if_gt", a, b, yes, no] =>
      return .ifGt (← expression n fuel a) (← expression n fuel b)
        (← expression n fuel yes) (← expression n fuel no)
    | _ => throw "unknown constructor or wrong arity"

def maxDepth : Nat := 128

private def body (result : Json) (n : Nat) (names : Std.TreeSet String) :
    List Json → Except String (M0.Body n)
  | [] => do return .result (← expression n maxDepth result)
  | binding :: rest => do
    let [key, value] := (← binding.getArr?).toList | throw "invalid binding"
    let name ← key.getStr?
    if name.isEmpty || names.contains name then throw "ambiguous binding"
    let initial ← expression n maxDepth value
    let tail ← body result (n + 1) (names.insert name) rest
    return .bind initial tail

def program (entry : String) (json : Json) : Except String M0.Program := do
  if (← json.getObj?).size != 4 then throw "unexpected model fields"
  let _ ← json.getObjVal? "witnesses"
  let params ← json.getObjVal? "parameters"
  let [x, y] := (← params.getArr?).toList | throw "expected two byte parameters"
  let a ← x.getStr?
  let b ← y.getStr?
  if a.isEmpty || b.isEmpty || a == b || a == entry || b == entry then
    throw "ambiguous parameter"
  let bindings ← json.getObjVal? "bindings"
  body (← json.getObjVal? "result") 2 {entry, a, b} (← bindings.getArr?).toList

def load (text : String) : Except String (M0.Program × M0.Program) := do
  let root ← Json.parse text
  if (← root.getObj?).size != 4 then throw "unexpected fixture fields"
  let _ ← root.getObjVal? "layers"
  let profile ← root.getObjVal? "profile"
  let revision ← root.getObjVal? "registry_revision"
  if (← profile.getStr?) != "arithmetic/v1" || (← revision.getNat?) != 2 then
    throw "unsupported fixture revision"
  let models ← root.getObjVal? "models"
  if (← models.getObj?).size != 2 then throw "unexpected model inventory"
  let readProgram (name : String) (subject : M0.Program) (cases : M0.BranchCases) :
      Except String M0.Program := do
    let model ← models.getObjVal? name
    let decoded ← (program name model).mapError fun reason => s!"{name}: {reason}"
    if decoded ≠ subject then throw s!"{name}: unexpected model tree"
    let witnesses ← model.getObjVal? "witnesses"
    let triple (w : M0.Witness) := toJson [w.x.val, w.y.val, w.expected.val]
    if witnesses != Json.mkObj [("then", triple cases.onTrue), ("else", triple cases.onFalse)] then
      throw s!"{name}: unexpected branch witnesses"
    return decoded
  let credit ← readProgram "credit" Fixtures.creditModel Fixtures.creditCases
  let remaining ← readProgram "remaining" Fixtures.remainingModel Fixtures.remainingCases
  return (credit, remaining)

end ModelFixtures
