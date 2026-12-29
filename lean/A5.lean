import F3

namespace A5

structure Function where
  name : String
  args : List Nat
  result : Nat
  entry : F3.Entry args result

def Function.run (f : Function) := f.entry.source

structure Code (ctx : List Nat) where
  ty : Nat
  term : F3.Scalar ctx ty

def Code.expect {ctx} (e : Code ctx) (t : Nat) : Option (F3.Scalar ctx t) :=
  if h : e.ty = t then some (h ▸ e.term) else none

def slot : (ctx : List Nat) → Nat → Option (Σ t : Nat, F3.Slot ctx t)
  | [], _ => none
  | t :: _, 0 => some ⟨t, .here⟩
  | _ :: ts, i + 1 => do
    let p ← slot ts i
    return ⟨p.1, .next p.2⟩

def binary {ctx} (op : Nat) (left right : Code ctx) : Option (Code ctx) := do
  guard (2 ≤ left.ty)
  let rhs ← right.expect left.ty
  let k : F3.Op := if op == 4 then .gt else if op == 2 then .add else .sub
  return ⟨F3.Op.result left.ty k, F3.binary k left.term rhs⟩

def selectArm {ctx} (test yes no : Code ctx) : Option (Code ctx) := do
  let condCode ← test.expect 1
  let other ← no.expect yes.ty
  return ⟨yes.ty, F3.branch condCode yes.term other⟩

/-- Only an exact ordered signature can construct the callee frame. -/
def pack {ctx} : (ts : List Nat) → List (Code ctx) → Option (F3.Arguments ctx ts)
  | [], [] => some F3.empty
  | t :: ts, arg :: rest => do
    let first ← arg.expect t
    let others ← pack ts rest
    return F3.pair first others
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
      | .ok v => build prior ctx (⟨t, F3.literal v⟩ :: stack) rest
    else if tag == 1 then
      guard (op.length == 2)
      let p ← slot ctx (← lookup op 1)
      build prior ctx (⟨p.1, F3.read p.2⟩ :: stack) rest
    else if tag == 6 then
      guard (op.length == 2)
      let i ← lookup op 1
      let f ← lookup prior i
      let args ← pack f.args (stack.take f.args.length).reverse
      let call : Code ctx := ⟨f.result, F3.invoke i f.entry args⟩
      build prior ctx (call :: stack.drop f.args.length) rest
    else if tag == 7 then
      guard (op.length == 2 && stack.length == 1)
      let t ← lookup op 1
      let value ← stack.head?
      let init ← value.expect t
      let body ← build prior (t :: ctx) [] rest
      return ⟨body.ty, F3.store init body.term⟩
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
    Option (F3.Scalar params result) := do
  guard (result < 12 && params.length ≤ 32 && params.all (· < 12) && ops.length ≤ 512)
  let body ← build prior params [] ops
  body.expect result

def compile (prior : List Function) : Program → Option (List Function)
  | [] => some prior
  | (_, [], _) :: _ => none
  | (name, result :: params, ops) :: rest =>
    match compileBody prior result params ops with
    | none => none
    | some run => compile (prior ++ [⟨name, params, result, F3.finish run⟩]) rest

def signature (f : Function) := f.result :: f.args
def declared (row : Row) := row.2.1

theorem inventory {α : Type} (project : String → List Nat → α) (prior : List Function) (rows : Program) (fs : List Function)
    (h : compile prior rows = some fs) :
    fs.map (fun f => project f.name (signature f)) =
      prior.map (fun f => project f.name (signature f)) ++ rows.map (fun r => project r.1 (declared r)) := by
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
        rw [ih (prior ++ [⟨name, params, result, F3.finish run⟩]) h, List.map_append, List.append_assoc] <;> rfl

theorem signatures (prior : List Function) (rows : Program) (fs : List Function)
    (h : compile prior rows = some fs) :
    fs.map signature = prior.map signature ++ rows.map declared :=
  inventory (fun _ types => types) prior rows fs h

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
