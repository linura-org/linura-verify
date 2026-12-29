import F2Artifact
import ModelFixtures

/- A4 reads data only. The existing byte decoder and the indices of the
   F2 table check expression slots, local returns and earlier callees. -/
namespace A4
open Lean

def term {n} : M0.Expr n → R0.Term n
  | .byte v => .literal v
  | .slot i => .use i
  | .add a b => .plus (term a) (term b)
  | .sub a b => .minus (term a) (term b)
  | .ifGt a b t f => .branch (term a) (term b) (term t) (term f)

def arithmetic (result : Json) (n : Nat) : List Json → Except String (R0.Block n)
  | [] => do return .tail (term (← ModelFixtures.expression n ModelFixtures.maxDepth result))
  | row :: rest => do
    let [name, value] := (← row.getArr?).toList | throw "invalid binding"
    let e ← ModelFixtures.expression n ModelFixtures.maxDepth value
    return .localVar (← name.getStr?) (term e) (← arithmetic result (n + 1) rest)

def index (n : Nat) (j : Json) : Except String (Fin n) := do
  let i ← j.getNat?
  if h : i < n then return ⟨i, h⟩ else throw "unbound index"

def calls (m n : Nat) : List Json → Except String (F2.Body F2.Slots m n)
  | [] => .error "missing tail call"
  | row :: rest => do
    let [callee, x, y] := (← row.getArr?).toList | throw "invalid edge"
    let i ← index m callee
    let args := (← index n x, ← index n y)
    if rest.isEmpty then return .tail i args
    return .call i args (← calls m (n + 1) rest)

abbrev Program := Σ m : Nat, F2.Source m

def extend (p : Program) (row : Json) : Except String Program := do
  let ⟨m, prior⟩ := p
  match (← row.getArr?).toList with
  | [.str name, .str x, .str y, .arr bindings, result] =>
    if bindings.size ≥ 64 then throw "too many locals"
    let f : R0.Function := ⟨name, x, y, ← arithmetic result 2 bindings.toList⟩
    return ⟨m + 1, .leaf prior f⟩
  | [.str _, .arr edges] =>
    if edges.size > 64 then throw "too many calls"
    return ⟨m + 1, .link prior (← calls m 2 edges.toList)⟩
  | _ => throw "invalid function"

def decode (data : String) : Except String (String × Program) := do
  let rows ← (← Json.parse data).getArr?
  if rows.isEmpty || rows.size > 128 then throw "wrong function count"
  let mut names := ""
  for row in rows do
    let name ← (← row.getArrVal? 0).getStr?
    if name.isEmpty || name.contains '\n' then throw "invalid export"
    names := names ++ name ++ "\n"
  let program ← rows.foldlM extend ⟨0, .empty⟩
  return (names, program)

def image {m} (s : F2.Source m) (names : String) := "A4/v1\n" ++ names ++ "\n" ++ F2.render (F2.compile s)

def Checked (m : Nat) (s : F2.Source m) (names bytes : String) : Prop :=
  image s names = bytes ∧ F2.Matches (F2.interpret s) (F2.run (F2.compile s))

theorem check (m : Nat) (s : F2.Source m) (names bytes : String) (binding : image s names = bytes) :
    Checked m s names bytes :=
  ⟨binding, F2.preserves s⟩

end A4
