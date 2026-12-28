import M0

/- Resolved source syntax. The front end checks names and spans. Each use
   retains the declaration position it resolves to, including in dead arms. -/
namespace R0

inductive Term (n : Nat) where
  | literal (v : M0.Byte)
  | use (slot : Fin n)
  | plus (a b : Term n)
  | minus (a b : Term n)
  | branch (a b yes no : Term n)

inductive Block : Nat → Type where
  | tail {n} (value : Term n) : Block n
  | localVar {n} (name : String) (value : Term n) (rest : Block (n + 1)) : Block n

structure Function where
  name : String
  first : String
  second : String
  body : Block 2

def Term.lower {n} : Term n → M0.Expr n
  | .literal v => .byte v
  | .use i => .slot i
  | .plus a b => .add a.lower b.lower
  | .minus a b => .sub a.lower b.lower
  | .branch a b t f => .ifGt a.lower b.lower t.lower f.lower

def Block.lower : {n : Nat} → Block n → M0.Body n
  | _, .tail e => .result e.lower
  | _, .localVar _ v rest => .bind v.lower rest.lower

/-- Interpret the resolved source directly. Checked byte primitives and the
    observation of a fault are shared with M0. No translation runs here. -/
def Term.eval {n} (env : M0.Env n) : Term n → M0.Outcome
  | .literal v => .ok v
  | .use i => .ok (env i)
  | .plus a b => do
    let x ← a.eval env
    let y ← b.eval env
    M0.checkedAdd x y
  | .minus a b => do
    let x ← a.eval env
    let y ← b.eval env
    M0.checkedSub x y
  | .branch a b t f => do
    let x ← a.eval env
    let y ← b.eval env
    if x.val > y.val then t.eval env else f.eval env

def Block.eval : {n : Nat} → Block n → M0.Env n → M0.Outcome
  | _, .tail v, env => v.eval env
  | _, .localVar _ v rest, env => do
    let value ← v.eval env
    rest.eval (M0.extend env value)

private def binary (a b : M0.Outcome) (op : M0.Byte → M0.Byte → M0.Outcome) : M0.Outcome := do
  let x ← a
  let y ← b
  op x y

private def selectArm (a b t f : M0.Outcome) : M0.Outcome :=
  binary a b fun x y => if x.val > y.val then t else f

theorem Term.preserve {n} (e : Term n) (env : M0.Env n) :
    e.eval env = e.lower.eval env := by
  induction e with
  | literal _ => rfl
  | use _ => rfl
  | plus a b ha hb =>
    change binary (a.eval env) (b.eval env) M0.checkedAdd =
      binary (a.lower.eval env) (b.lower.eval env) M0.checkedAdd
    rw [ha, hb]
  | minus a b ha hb =>
    change binary (a.eval env) (b.eval env) M0.checkedSub =
      binary (a.lower.eval env) (b.lower.eval env) M0.checkedSub
    rw [ha, hb]
  | branch a b t f ha hb ht hf =>
    change selectArm (a.eval env) (b.eval env) (t.eval env) (f.eval env) =
      selectArm (a.lower.eval env) (b.lower.eval env) (t.lower.eval env) (f.lower.eval env)
    rw [ha, hb, ht, hf]

theorem Block.preserve {n} (b : Block n) (env : M0.Env n) :
    b.eval env = b.lower.eval env := by
  induction b with
  | tail v => exact v.preserve env
  | localVar name v rest ih =>
    rw [Block.eval, Block.lower, M0.Body.eval, ← v.preserve]
    cases v.eval env with
    | error _ => rfl
    | ok value => exact ih (M0.extend env value)

abbrev Names (n : Nat) := Fin n → String

def parens (needed : Bool) (s : String) : String :=
  if needed then "(" ++ s ++ ")" else s

private def digit (n : Nat) : String :=
  if n = 0 then "0" else if n = 1 then "1" else if n = 2 then "2" else
  if n = 3 then "3" else if n = 4 then "4" else if n = 5 then "5" else
  if n = 6 then "6" else if n = 7 then "7" else if n = 8 then "8" else "9"

def decimal (v : M0.Byte) : String :=
  let n := v.val
  (if 100 ≤ n then digit (n / 100) else "") ++
    (if 10 ≤ n then digit (n / 10 % 10) else "") ++ digit (n % 10)

/-- A canonical source spelling. Parenthesize nested operations so checked
    subtraction cannot silently reassociate. -/
def Term.render {n} (names : Names n) (pad : String) (operand : Bool) : Term n → String
  | .literal v => decimal v ++ "u8"
  | .use i => names i
  | .plus a b => parens operand (a.render names pad true ++ " + " ++ b.render names pad true)
  | .minus a b => parens operand (a.render names pad true ++ " - " ++ b.render names pad true)
  | .branch a b t f =>
    let next := pad ++ "    "
    parens operand ("if " ++ a.render names pad true ++ " > " ++ b.render names pad true ++
      " {\n" ++ next ++ t.render names next false ++ "\n" ++ pad ++ "} else {\n" ++
      next ++ f.render names next false ++ "\n" ++ pad ++ "}")

def Block.render : {n : Nat} → Block n → Names n → String
  | _, .tail e, names => "    " ++ e.render names "    " false ++ "\n"
  | n, .localVar name e rest, names =>
    "    let " ++ name ++ ": u8 = " ++ e.render names "    " false ++ ";\n" ++
    rest.render (fun i => if h : i.val < n then names ⟨i.val, h⟩ else name)

def Function.render (f : Function) : String :=
  "pub fn " ++ f.name ++ "(" ++ f.first ++ ": u8, " ++ f.second ++ ": u8) -> u8 {\n" ++
    f.body.render (fun i => if i.val = 0 then f.first else f.second) ++ "}\n"

def Function.run (f : Function) (a b : M0.Byte) : M0.Outcome :=
  f.body.eval fun i => if i.val = 0 then a else b

/-- A completed execution in the effect-free fragment. The evaluator is
    structurally recursive, including on both branches and unused locals. -/
def Executes (f : Function) (a b : M0.Byte) (result : M0.Outcome) (events : List String) : Prop :=
  f.run a b = result ∧ events = []

structure Corresponds (source : String) (f : Function) (p : M0.Program) : Prop where
  exactSource : f.render = source
  exactTree : f.body.lower = p
  progress : ∀ a b, ∃ result events, Executes f a b result events
  preservation : ∀ a b result events, Executes f a b result events →
    result = M0.run p a b ∧ events = []

theorem bridge (source : String) (f : Function) (p : M0.Program)
    (bytes : f.render = source) (tree : f.body.lower = p) : Corresponds source f p := by
  refine ⟨bytes, tree, fun a b => ⟨_, [], rfl, rfl⟩, ?_⟩
  intro a b result events execution
  refine ⟨?_, execution.2⟩
  rw [← execution.1, ← tree]
  exact f.body.preserve _

#print axioms Function.render
#print axioms Term.preserve
#print axioms Block.preserve
#print axioms Corresponds
#print axioms bridge

end R0
