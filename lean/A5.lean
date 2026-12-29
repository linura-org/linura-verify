import M0

/- Scalar signatures, indexed call frames and checked evaluation.
   Tags 0,1 denote unit and bool. Pairs 2/3 through 10/11 denote
   unsigned/signed widths in increasing order from 8 through 128. -/
namespace A5

def magnitude (t : Nat) : Int :=
  2 ^ (8 * 2 ^ ((t - 2) / 2) - t % 2)

def low (t : Nat) : Int :=
  if t < 2 || t % 2 == 0 then 0 else -magnitude t

def high (t : Nat) : Int := if t < 2 then Int.ofNat t else magnitude t - 1

abbrev Value (t : Nat) := { v : Int // low t ≤ v ∧ v ≤ high t }
abbrev Result (t : Nat) := Except M0.Fault (Value t)

def checked (t : Nat) (v : Int) : Result t :=
  if h : low t ≤ v then
    if k : v ≤ high t then .ok ⟨v, h, k⟩ else .error .overflow
  else .error .underflow

theorem checked_spec (t : Nat) (v : Int) :
    match checked t v with
    | .ok n => n.val = v
    | .error .overflow => high t < v
    | .error .underflow => v < low t := by
  by_cases h : low t ≤ v
  · rw [checked, dite_eq_left h]
    by_cases k : v ≤ high t
    · rw [dite_eq_left k]
    · rw [dite_eq_right k]
      exact Int.lt_of_not_ge k
  · rw [checked, dite_eq_right h]
    exact Int.lt_of_not_ge h

def Frame : List Nat → Type
  | [] => Unit
  | t :: ts => Value t × Frame ts

structure Function where
  args : List Nat
  result : Nat
  run : Frame args → Result result

structure Code (ctx : List Nat) where
  ty : Nat
  run : Frame ctx → Result ty

def Code.expect {ctx} (e : Code ctx) (t : Nat) : Option (Frame ctx → Result t) :=
  if h : e.ty = t then some (h ▸ e.run) else none

def load : (ctx : List Nat) → Nat → Option (Code ctx)
  | [], _ => none
  | t :: _, 0 => some ⟨t, fun env => .ok env.1⟩
  | _ :: ts, i + 1 => do
    let e ← load ts i
    return ⟨e.ty, fun env => e.run env.2⟩

def binary {ctx} (op : Nat) (left right : Code ctx) : Option (Code ctx) := do
  guard (2 ≤ left.ty)
  let rhs ← right.expect left.ty
  if op == 4 then
    return ⟨1, fun env => do
      let a ← left.run env
      let b ← rhs env
      checked 1 (if a.val ≤ b.val then 0 else 1)⟩
  return ⟨left.ty, fun env => do
    let a ← left.run env
    let b ← rhs env
    checked left.ty (if op == 2 then a.val + b.val else a.val - b.val)⟩

def selectArm {ctx} (test yes no : Code ctx) : Option (Code ctx) := do
  let condCode ← test.expect 1
  let other ← no.expect yes.ty
  return ⟨yes.ty, fun env => do
    let v ← condCode env
    if 1 ≤ v.val then yes.run env else other env⟩

/-- Only an exact ordered signature can construct the callee frame.
    Run arguments from left to right, stopping at the first fault. -/
def pack {ctx} : (ts : List Nat) → List (Code ctx) →
    Option (Frame ctx → Except M0.Fault (Frame ts))
  | [], [] => some fun _ => .ok ()
  | t :: ts, arg :: rest => do
    let first ← arg.expect t
    let others ← pack ts rest
    return fun env => do
      let head ← first env
      let tail ← others env
      return (head, tail)
  | [], _ :: _ => none
  | _ :: _, [] => none

abbrev Steps := List (List Nat)

-- The pinned Lean version implements List indexing with a sparse matcher
-- that requires classical choice. Use the constructive list operations here.
private def lookup {α : Type} (xs : List α) (i : Nat) := (xs.drop i).head?

/-- Postfix operands are deferred computations. A store forces exactly one
    initializer before extending the caller frame. Unselected arms stay lazy. -/
def build (prior : List Function) (ctx : List Nat) (stack : List (Code ctx)) :
    Steps → Option (Code ctx)
  | [] => if stack.length == 1 then stack.head? else none
  | op :: rest => do
    let tag ← op.head?
    if tag == 0 then
      guard (op.length == 4)
      let t ← lookup op 1
      let sign ← lookup op 2
      let n ← lookup op 3
      guard (t < 12 && sign < 2 && (sign == 0 || (n > 0 && t > 1 && t % 2 == 1)))
      match checked t (if sign == 0 then Int.ofNat n else -Int.ofNat n) with
      | .error _ => none
      | .ok v => build prior ctx (⟨t, fun _ => .ok v⟩ :: stack) rest
    else if tag == 1 then
      guard (op.length == 2)
      let v ← load ctx (← lookup op 1)
      build prior ctx (v :: stack) rest
    else if tag == 6 then
      guard (op.length == 2)
      let i ← lookup op 1
      let f ← lookup prior i
      let args ← pack f.args (stack.take f.args.length).reverse
      let call : Code ctx := ⟨f.result, fun env => do f.run (← args env)⟩
      build prior ctx (call :: stack.drop f.args.length) rest
    else if tag == 7 then
      guard (op.length == 2 && stack.length == 1)
      let t ← lookup op 1
      let value ← stack.head?
      let init ← value.expect t
      let body ← build prior (t :: ctx) [] rest
      return ⟨body.ty, fun env => do
        let v ← init env
        body.run (v, env)⟩
    else
      guard (op.length == 1 && 2 ≤ tag && tag ≤ 5)
      let right ← stack.head?
      let left ← lookup stack 1
      if tag == 5 then
        let v ← selectArm (← lookup stack 2) left right
        build prior ctx (v :: stack.drop 3) rest
      else
        let v ← binary tag left right
        build prior ctx (v :: stack.drop 2) rest

abbrev Row := String × List Nat × Steps
abbrev Program := List Row

def compileBody (prior : List Function) (result : Nat) (params : List Nat) (ops : Steps) :
    Option (Frame params → Result result) := do
  guard (result < 12 && params.length ≤ 32 && params.all (· < 12) && ops.length ≤ 512)
  let body ← build prior params [] ops
  body.expect result

def compile (prior : List Function) : Program → Option (List Function)
  | [] => some prior
  | (_, [], _) :: _ => none
  | (_, result :: params, ops) :: rest =>
    match compileBody prior result params ops with
    | none => none
    | some run => compile (prior ++ [⟨params, result, run⟩]) rest

def signature (f : Function) := f.result :: f.args
def declared (row : Row) := row.2.1

theorem signatures (prior : List Function) (rows : Program) (fs : List Function)
    (h : compile prior rows = some fs) :
    fs.map signature = prior.map signature ++ rows.map declared := by
  induction rows generalizing prior with
  | nil =>
    rw [compile] at h
    cases h
    exact (List.append_nil _).symm
  | cons row rest ih =>
    obtain ⟨name, types, ops⟩ := row
    cases types with
    | nil => cases h
    | cons result params =>
      rw [compile] at h
      cases eq : compileBody prior result params ops with
      | none => rw [eq] at h; cases h
      | some run =>
        rw [eq] at h
        rw [ih (prior ++ [⟨params, result, run⟩]) h, List.map_append, List.append_assoc] <;> rfl

def valid (rows : Program) := !rows.isEmpty && rows.length ≤ 128 && (compile [] rows).isSome

structure Certified (rows : Program) : Prop where
  complete : ∃ fs, compile [] rows = some fs ∧ fs.map signature = rows.map declared ∧
    ∀ f ∈ fs, ∀ args, match f.run args with
    | .ok v => low f.result ≤ v.val ∧ v.val ≤ high f.result
    | .error _ => True
  arithmetic : ∀ t v, match checked t v with
    | .ok n => n.val = v
    | .error .overflow => high t < v
    | .error .underflow => v < low t

theorem certify (rows : Program) (h : valid rows = true) : Certified rows := by
  refine ⟨?_, checked_spec⟩
  cases eq : compile [] rows with
  | none => simp [valid, eq] at h
  | some fs =>
    refine ⟨fs, rfl, signatures [] rows fs eq, ?_⟩
    intro f _ args
    cases f.run args with
    | ok v => exact v.property
    | error _ => exact True.intro

end A5
