import SourceClaims

/- F1. A structured stack target. The two stack indices describe the exact
   input and output depths. Both arms must leave the same stack shape. -/
namespace F1
open M0

def Stack : Nat → Type
  | 0 => Unit
  | d + 1 => Byte × Stack d

inductive Op where
  | add | sub | wrap

def wrap (x y : Byte) : Byte :=
  ⟨(x.val + y.val) % 256, Nat.mod_lt _ (by decide)⟩

def Op.apply : Op → Byte → Byte → Outcome
  | .add => checkedAdd
  | .sub => checkedSub
  | .wrap => fun x y => .ok (F1.wrap x y)

inductive Code (n : Nat) : Nat → Nat → Type where
  | push {d} (value : Byte) : Code n d (d + 1)
  | load {d} (index : Fin n) : Code n d (d + 1)
  | op {d} (kind : Op) : Code n (d + 2) (d + 1)
  | branch {d k} (yes no : Code n d k) : Code n (d + 2) k
  | seq {i j k} (first : Code n i j) (second : Code n j k) : Code n i k

private def pushStack {d} (s : Stack d) (v : Byte) : Stack (d + 1) := (v, s)

def put {d} (s : Stack d) (value : Outcome) : Except Fault (Stack (d + 1)) := do
  let v ← value
  return pushStack s v

def Code.exec {n} (env : Env n) : {i j : Nat} → Code n i j → Stack i → Except Fault (Stack j)
  | _, _, .push v, s => .ok (v, s)
  | _, _, .load i, s => .ok (env i, s)
  | _, _, .op kind, s => put s.2.2 (kind.apply s.2.1 s.1)
  | _, _, .branch yes no, s =>
    if s.2.1.val > s.1.val then yes.exec env s.2.2 else no.exec env s.2.2
  | _, _, .seq a b, s => do
    let next ← a.exec env s
    b.exec env next

inductive Block : Nat → Type where
  | ret {n} (code : Code n 0 1) : Block n
  | store {n} (code : Code n 0 1) (next : Block (n + 1)) : Block n

private def emptyStack : Stack 0 := ()

def Block.exec : {n : Nat} → Block n → Env n → Outcome
  | _, .ret code, env => do
    let s ← code.exec env emptyStack
    return s.1
  | _, .store code next, env => do
    let s ← code.exec env emptyStack
    next.exec (extend env s.1)

def run (target : Block 2) (x y : Byte) : Outcome :=
  target.exec fun i => if i.val = 0 then x else y

def Executes (target : Block 2) (x y : Byte) (r : Outcome) (events : List String) : Prop :=
  run target x y = r ∧ events = []

/-- Compile each expression once. Branch arms share the following code. -/
def emit {n} : Expr n → (d : Nat) → Code n d (d + 1)
  | .byte v, _ => .push v
  | .slot i, _ => .load i
  | .add a b, d => .seq (emit a d) (.seq (emit b (d + 1)) (.op .add))
  | .sub a b, d => .seq (emit a d) (.seq (emit b (d + 1)) (.op .sub))
  | .ifGt a b yes no, d =>
    .seq (emit a d) (.seq (emit b (d + 1)) (.branch (emit yes d) (emit no d)))

def lower : {n : Nat} → Body n → Block n
  | _, .result value => .ret (emit value 0)
  | _, .bind initial rest => .store (emit initial 0) (lower rest)

/-- A compiled expression preserves the whole stack below its result.
    This includes the left operand while evaluating the right one. -/
theorem emit_correct {n} (e : Expr n) (env : Env n) (d : Nat) (s : Stack d) :
    (emit e d).exec env s = put s (e.eval env) := by
  induction e generalizing d with
  | byte _ => rfl
  | slot _ => rfl
  -- Reduce one bind at a time. Rewriting under the continuation would
  -- introduce function extensionality into the checked proof.
  | add a b ha hb =>
    rw [emit, Code.exec, ha, Expr.eval]
    cases a.eval env with
    | error _ => rfl
    | ok u =>
      change (Code.seq (emit b (d + 1)) (.op .add)).exec env (pushStack s u) = _
      rw [Code.exec, hb]
      cases b.eval env <;> rfl
  | sub a b ha hb =>
    rw [emit, Code.exec, ha, Expr.eval]
    cases a.eval env with
    | error _ => rfl
    | ok u =>
      change (Code.seq (emit b (d + 1)) (.op .sub)).exec env (pushStack s u) = _
      rw [Code.exec, hb]
      cases b.eval env <;> rfl
  | ifGt a b yes no ha hb ht hf =>
    rw [emit, Code.exec, ha, Expr.eval]
    cases a.eval env with
    | error _ => rfl
    | ok u =>
      change (Code.seq (emit b (d + 1)) (.branch (emit yes d) (emit no d))).exec env
        (pushStack s u) = _
      rw [Code.exec, hb]
      cases b.eval env with
      | error _ => rfl
      | ok v =>
        change (if u.val > v.val then (emit yes d).exec env s else (emit no d).exec env s) =
          put s (if u.val > v.val then yes.eval env else no.eval env)
        rw [ht, hf]
        split <;> rfl

theorem lower_correct {n} (body : Body n) (env : Env n) :
    (lower body).exec env = body.eval env := by
  induction body with
  | result e =>
    rw [lower, Block.exec, Body.eval]
    rw [emit_correct e env 0 emptyStack]
    cases e.eval env <;> rfl
  | bind e rest ih =>
    rw [lower, Block.exec, Body.eval]
    rw [emit_correct e env 0 emptyStack]
    cases e.eval env with
    | error _ => rfl
    | ok v => exact ih (extend env v)

def compile (f : R0.Function) : Block 2 := lower f.body.lower

/-- Both directions include the complete outcome and trace for every input.
    Evaluation is structurally total on each side. -/
def Preserves (f : R0.Function) (target : Block 2) : Prop :=
  ∀ x y r events, Executes target x y r events ↔ R0.Executes f x y r events

theorem preserves (f : R0.Function) : Preserves f (compile f) := by
  intro x y r events
  unfold Executes run compile R0.Executes R0.Function.run
  rw [lower_correct, f.body.preserve]

theorem transfer {source target : Byte → Byte → Outcome → List String → Prop}
    {spec : Nat → Nat → Nat} (sourceProof : R0.Behavior source spec)
    (bridge : ∀ x y r t, target x y r t ↔ source x y r t) : R0.Behavior target spec := by
  intro x y
  obtain ⟨v, value, obs⟩ := sourceProof x y
  exact ⟨v, value, fun r t => (bridge x y r t).trans (obs r t)⟩

theorem transport (f : R0.Function) (target : Block 2) (spec : Nat → Nat → Nat)
    (source : R0.Behavior (R0.Executes f) spec) (bridge : Preserves f target) :
    R0.Behavior (Executes target) spec :=
  transfer source bridge

end F1
