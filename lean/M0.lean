/- The pure, checked-byte semantics. No fixture parser or IO enters this module. -/
namespace M0

abbrev Byte := Fin 256
abbrev Env (n : Nat) := Fin n → Byte

inductive Fault where
  | overflow
  | underflow
  deriving DecidableEq, Repr

abbrev Outcome := Except Fault Byte

def checkedAdd (a b : Byte) : Outcome :=
  if h : a.val + b.val < 256 then .ok ⟨a.val + b.val, h⟩ else .error .overflow

def checkedSub (a b : Byte) : Outcome :=
  if b.val > a.val then .error .underflow
  else .ok ⟨a.val - b.val, Nat.lt_of_le_of_lt (Nat.sub_le _ _) a.isLt⟩

theorem add_spec (a b : Byte) :
    match checkedAdd a b with
    | .ok v => v.val = a.val + b.val
    | .error .overflow => 256 ≤ a.val + b.val
    | .error .underflow => False := by
  by_cases h : a.val + b.val < 256
  · rw [checkedAdd, dite_eq_left h]
  · rw [checkedAdd, dite_eq_right h]
    exact Nat.le_of_not_gt h

theorem sub_spec (a b : Byte) :
    match checkedSub a b with
    | .ok v => v.val + b.val = a.val
    | .error .underflow => a.val < b.val
    | .error .overflow => False := by
  by_cases h : b.val > a.val
  · rw [checkedSub, ite_eq_left h]
    exact h
  · rw [checkedSub, ite_eq_right h]
    exact Nat.sub_add_cancel (Nat.le_of_not_gt h)

/-- The index counts slots visible at the point of use. -/
inductive Expr (n : Nat) where
  | byte (value : Byte)
  | slot (index : Fin n)
  | add (left right : Expr n)
  | sub (left right : Expr n)
  | ifGt (left right yes no : Expr n)

def Expr.eval {n : Nat} (env : Env n) : Expr n → Outcome
  | .byte v => .ok v
  | .slot i => .ok (env i)
  | .add a b => do
    let x ← eval env a
    let y ← eval env b
    checkedAdd x y
  | .sub a b => do
    let x ← eval env a
    let y ← eval env b
    checkedSub x y
  | .ifGt a b yes no => do
    let x ← eval env a
    let y ← eval env b
    if x.val > y.val then eval env yes else eval env no

/-- Once both operands return, the other arm needs no safety premise. -/
theorem Expr.eval_ifGt_ok {n : Nat} {env : Env n} {a b : Expr n} {x y : Byte}
    (ha : a.eval env = .ok x) (hb : b.eval env = .ok y) (yes no : Expr n) :
    (Expr.ifGt a b yes no).eval env =
      (if x.val > y.val then yes.eval env else no.eval env) := by
  rw [Expr.eval, ha, hb]
  rfl

/-- Append one slot without renumbering existing bindings. -/
def extend {n : Nat} (env : Env n) (v : Byte) : Env (n + 1) :=
  fun i => if h : i.val < n then env ⟨i.val, h⟩ else v

theorem extend_old {n : Nat} (env : Env n) (v : Byte) (i : Fin n) :
    extend env v i.castSucc = env i := by
  simp [extend, i.isLt]

theorem extend_new {n : Nat} (env : Env n) (v : Byte) :
    extend env v (Fin.last n) = v := by
  simp [extend]

inductive Body : Nat → Type where
  | result {n : Nat} (value : Expr n) : Body n
  | bind {n : Nat} (initial : Expr n) (rest : Body (n + 1)) : Body n

def Body.eval : {n : Nat} → Body n → Env n → Outcome
  | _, .result value, env => value.eval env
  | _, .bind initial rest, env => do
    let v ← initial.eval env
    eval rest (extend env v)

theorem Body.eval_bind_ok {n : Nat} {env : Env n} {initial : Expr n} {v : Byte}
    (h : initial.eval env = .ok v) (rest : Body (n + 1)) :
    (Body.bind initial rest).eval env = rest.eval (extend env v) := by
  rw [Body.eval, h]
  rfl

theorem Body.eval_bind_error {n : Nat} {env : Env n} {initial : Expr n} {fault : Fault}
    (h : initial.eval env = .error fault) (rest : Body (n + 1)) :
    (Body.bind initial rest).eval env = .error fault := by
  rw [Body.eval, h]
  rfl

/-- All pairs of bytes are inputs. No predicate can remove an input. -/
abbrev Program := Body 2

def run (program : Program) (a b : Byte) : Outcome :=
  program.eval fun i => if i.val = 0 then a else b

end M0
