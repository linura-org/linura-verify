import A5Scalar

/- F3. A typed operand stack for A5. A cell holds either a scalar or
   a fully indexed argument frame. Neither can stand in for the other. -/
namespace F3
open A5

inductive Cell where
  | scalar (t : Nat)
  | args (ts : List Nat)

def Payload : Cell → Type
  | .scalar t => Value t
  | .args ts => Frame ts

abbrev Shape := List Cell

def Stack : Shape → Type
  | [] => Unit
  | c :: s => Payload c × Stack s

inductive Slot : List Nat → Nat → Type where
  | here {t ts} : Slot (t :: ts) t
  | next {t u ts} (i : Slot ts t) : Slot (u :: ts) t

def Slot.read : {ctx : List Nat} → {t : Nat} → Slot ctx t → Frame ctx → Value t
  | _, _, .here, env => env.1
  | _, _, .next i, env => i.read env.2

inductive Op where
  | add | sub | gt

def Op.result (t : Nat) : Op → Nat
  | .add => t
  | .sub => t
  | .gt => 1

def applyOp {t} (op : Op) (a b : Value t) : Result (Op.result t op) :=
  match op with
  | .add => checked t (a.val + b.val)
  | .sub => checked t (a.val - b.val)
  | .gt => checked 1 (if a.val ≤ b.val then 0 else 1)

/-- A linked call holds the earlier entry's target block. Its index is
    retained for the external image. Callees always start on an empty stack. -/
inductive Instr : List Nat → Shape → Shape → Type where
  | push {ctx s t} (v : Value t) : Instr ctx s (.scalar t :: s)
  | load {ctx s t} (i : Slot ctx t) : Instr ctx s (.scalar t :: s)
  | op {ctx s t} (k : Op) :
      Instr ctx (.scalar t :: .scalar t :: s) (.scalar (Op.result t k) :: s)
  | branch {ctx s r} (yes no : Instr ctx s r) : Instr ctx (.scalar 1 :: s) r
  | store {ctx s r t} (next : Instr (t :: ctx) s r) : Instr ctx (.scalar t :: s) r
  | empty {ctx s} : Instr ctx s (.args [] :: s)
  | pair {ctx s t ts} : Instr ctx (.args ts :: .scalar t :: s) (.args (t :: ts) :: s)
  | invoke {ctx s ts t} (index : Nat) (callee : Instr ts [] [.scalar t]) :
      Instr ctx (.args ts :: s) (.scalar t :: s)
  | seq {ctx i j k} (first : Instr ctx i j) (next : Instr ctx j k) : Instr ctx i k

abbrev Eval (α : Type) := Except M0.Fault α

private def bottom : Stack [] := ()

private def pushCell {s : Shape} {c : Cell} (st : Stack s) (v : Payload c) : Stack (c :: s) :=
  (v, st)

def put {s : Shape} {c : Cell} (st : Stack s) (value : Eval (Payload c)) : Eval (Stack (c :: s)) := do
  let v ← value
  return (v, st)

def exec : {ctx : List Nat} → {i j : Shape} → Instr ctx i j → Frame ctx → Stack i → Eval (Stack j)
  | _, _, _, .push v, _, st => .ok (v, st)
  | _, _, _, .load i, env, st => .ok (i.read env, st)
  | _, _, _, .op k, _, st => put st.2.2 (applyOp k st.2.1 st.1)
  | _, _, _, .branch yes no, env, st =>
    if 1 ≤ st.1.val then exec yes env st.2 else exec no env st.2
  | _, _, _, .store next, env, st => exec next (st.1, env) st.2
  | _, _, _, .empty, _, st => .ok ((), st)
  | _, _, _, .pair, _, st => .ok ((st.2.1, st.1), st.2.2)
  | _, _, _, .invoke _ callee, _, st => do
    let result ← exec callee st.1 bottom
    return (result.1, st.2)
  | _, _, _, .seq first next, env, st => do
    let mid ← exec first env st
    exec next env mid

/-- The A5 assembler carries each source denotation with its lowering.
    Correctness quantifies over the entire untouched operand stack. -/
structure Lowered (ctx : List Nat) (c : Cell) where
  run : Frame ctx → Eval (Payload c)
  emit : (s : Shape) → Instr ctx s (c :: s)
  sound : ∀ env s (st : Stack s), exec (emit s) env st = put (c := c) st (run env)

abbrev Scalar (ctx : List Nat) (t : Nat) := Lowered ctx (.scalar t)
abbrev Arguments (ctx ts : List Nat) := Lowered ctx (.args ts)

variable {ctx ts : List Nat} {t u : Nat}

def literal (v : Value t) : Scalar ctx t :=
  ⟨fun _ => .ok v, fun _ => .push v, fun _ _ _ => rfl⟩

def read (i : Slot ctx t) : Scalar ctx t :=
  ⟨fun env => .ok (i.read env), fun _ => .load i, fun _ _ _ => rfl⟩

def binary (k : Op) (left right : Scalar ctx t) : Scalar ctx (Op.result t k) where
  run env := do
    let a ← left.run env
    let b ← right.run env
    applyOp k a b
  emit s := .seq (left.emit s) (.seq (right.emit _) (.op k))
  sound := by
    intro env s st
    rw [exec, left.sound]
    cases left.run env with
    | error _ => rfl
    | ok a =>
      change exec (.seq (right.emit (.scalar t :: s)) (.op k)) env (pushCell (c := .scalar t) st a) = _
      rw [exec, right.sound]
      cases right.run env <;> rfl

def branch (test : Scalar ctx 1) (yes no : Scalar ctx t) : Scalar ctx t where
  run env := do
    let flag ← test.run env
    if 1 ≤ flag.val then yes.run env else no.run env
  emit s := .seq (test.emit s) (.branch (yes.emit s) (no.emit s))
  sound := by
    intro env s st
    rw [exec, test.sound]
    cases test.run env with
    | error _ => rfl
    | ok flag =>
      change (if 1 ≤ flag.val then exec (yes.emit s) env st else exec (no.emit s) env st) =
        put (c := .scalar t) st (if 1 ≤ flag.val then yes.run env else no.run env)
      split
      · exact yes.sound env s st
      · exact no.sound env s st

def store (init : Scalar ctx t) (body : Scalar (t :: ctx) u) : Scalar ctx u where
  run env := do
    let v ← init.run env
    body.run (v, env)
  emit s := .seq (init.emit s) (.store (body.emit s))
  sound := by
    intro env s st
    rw [exec, init.sound]
    cases init.run env with
    | error _ => rfl
    | ok v => exact body.sound (v, env) s st

def empty : Arguments ctx [] :=
  ⟨fun _ => .ok (), fun _ => .empty, fun _ _ _ => rfl⟩

def pair (first : Scalar ctx t) (rest : Arguments ctx ts) : Arguments ctx (t :: ts) where
  run env := do
    let head ← first.run env
    let tail ← rest.run env
    return (head, tail)
  emit s := .seq (first.emit s) (.seq (rest.emit _) .pair)
  sound := by
    intro env s st
    rw [exec, first.sound]
    cases first.run env with
    | error _ => rfl
    | ok a =>
      change exec (.seq (rest.emit (.scalar t :: s)) .pair) env (pushCell (c := .scalar t) st a) = _
      rw [exec, rest.sound]
      cases rest.run env <;> rfl

abbrev Block (params : List Nat) (result : Nat) := Instr params [] [.scalar result]

def run (code : Block ts t) (env : Frame ts) : Result t := do
  let st ← exec code env bottom
  return st.1

theorem preserves (e : Scalar ctx t) (env : Frame ctx) : run (e.emit []) env = e.run env := by
  unfold run
  rw [e.sound env [] bottom]
  cases e.run env <;> rfl

/-- Link once, then reuse the compiled block at each call site. -/
structure Entry (params : List Nat) (result : Nat) where
  source : Frame params → Result result
  target : Block params result
  agrees : ∀ env, run target env = source env

def finish (e : Scalar ctx t) : Entry ctx t := ⟨e.run, e.emit [], preserves e⟩

def invoke (index : Nat) (f : Entry ts t) (args : Arguments ctx ts) : Scalar ctx t where
  run env := do f.source (← args.run env)
  emit s := .seq (args.emit s) (.invoke index f.target)
  sound := by
    intro env s st
    rw [exec, args.sound]
    cases args.run env with
    | error _ => rfl
    | ok frame =>
      change exec (.invoke index f.target) env (pushCell (c := .args ts) st frame) = put (c := .scalar t) st (f.source frame)
      rw [← f.agrees, exec]
      unfold run
      cases exec f.target frame bottom <;> rfl

end F3
