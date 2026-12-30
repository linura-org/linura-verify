import A5

namespace A6
open A5

/-- All expressions reuse the typed A5 scalar semantics. A successful early
    return ends this function, including when its value is unit. -/
inductive Flow : List Nat → Nat → Type where
  | done {ctx t} (value : F3.Scalar ctx t) : Flow ctx t
  | bind {ctx u t} (init : F3.Scalar ctx u) (rest : Flow (u :: ctx) t) : Flow ctx t
  | early {ctx t} (test : F3.Scalar ctx 1) (value : F3.Scalar ctx t)
      (rest : Flow ctx t) : Flow ctx t

def eval : {ctx : List Nat} → {t : Nat} → Flow ctx t → Frame ctx → Result t
  | _, _, .done value, env => value.run env
  | _, _, .bind init rest, env =>
    match init.run env with
    | .error fault => .error fault
    | .ok v => eval rest (v, env)
  | _, _, .early test value rest, env =>
    match test.run env with
    | .error fault => .error fault
    | .ok flag => if 1 ≤ flag.val then value.run env else eval rest env

def lower : {ctx : List Nat} → {t : Nat} → Flow ctx t → F3.Scalar ctx t
  | _, _, .done value => value
  | _, _, .bind init rest => F3.store init (lower rest)
  | _, _, .early test value rest => F3.branch test value (lower rest)

theorem preserves {ctx t} (flow : Flow ctx t) (env : Frame ctx) :
    (lower flow).run env = eval flow env := by
  induction flow with
  | done => rfl
  | bind init _ ih =>
    rw [lower, eval, F3.store]
    dsimp only
    cases init.run env with
    | error => rfl
    | ok v => exact ih (v, env)
  | early test value rest ih =>
    rw [lower, eval, F3.branch]
    dsimp only
    cases test.run env with
    | error => rfl
    | ok flag =>
      change (if 1 ≤ flag.val then value.run env else (lower rest).run env) = _
      rw [ih]
      rfl

structure Function where
  name : String
  args : List Nat
  result : Nat
  flow : Flow args result

/-- A direct call enters the callee's own return scope. The previous table
    supplies both its guarded semantics and the checked stack implementation. -/
def link (f : Function) : A5.Function :=
  ⟨f.name, f.args, f.result, ⟨eval f.flow, (lower f.flow).emit [],
    fun env => (F3.preserves _ env).trans (preserves _ env)⟩⟩

abbrev Step := Nat × Steps × Steps
abbrev Row := String × List Nat × List Step × Steps
abbrev Program := List Row

def expression (prior : List A5.Function) (ctx : List Nat) (t : Nat) (ops : Steps) :
    Option (F3.Scalar ctx t) := do
  guard (ops.all fun op => op.head? != some 7)
  (← A5.build prior ctx [] ops).expect t

def assemble (prior : List A5.Function) (t : Nat) (tail : Steps) (ctx : List Nat) :
    List Step → Option (Flow ctx t)
  | [] => do return .done (← expression prior ctx t tail)
  | (tag, a, b) :: rest => do
    if tag == 12 then
      let test ← expression prior ctx 1 a
      let value ← expression prior ctx t b
      return .early test value (← assemble prior t tail ctx rest)
    else
      guard (tag < 12 && b.isEmpty)
      let init ← expression prior ctx tag a
      return .bind init (← assemble prior t tail (tag :: ctx) rest)

def body (prior : List Function) (t : Nat) (args : List Nat) (steps : List Step) (tail : Steps) :
    Option (Flow args t) := do
  guard (t < 12 && args.length ≤ 32 && args.all (· < 12))
  guard ((steps.filter fun s => s.1 == 12).length ≤ 32)
  guard (steps.foldl (fun n (_, a, b) => n + 1 + a.length + b.length) tail.length ≤ 512)
  assemble (prior.map link) t tail args steps

def compile (prior : List Function) : Program → Option (List Function)
  | [] => some prior
  | (_, [], _, _) :: _ => none
  | (name, result :: args, steps, tail) :: rest =>
    match body prior result args steps tail with
    | none => none
    | some flow => compile (prior ++ [⟨name, args, result, flow⟩]) rest

def signature (f : Function) := (f.name, f.result :: f.args)
def declared (r : Row) := (r.1, r.2.1)

theorem inventory (prior : List Function) (rows : Program) (fs : List Function)
    (h : compile prior rows = some fs) :
    fs.map signature = prior.map signature ++ rows.map declared := by
  induction rows generalizing prior with
  | nil =>
    cases h
    exact (List.append_nil _).symm
  | cons row rest ih =>
    obtain ⟨name, types, steps, tail⟩ := row
    cases types with
    | nil => cases h
    | cons result args =>
      rw [compile] at h
      cases eq : body prior result args steps tail with
      | none => rw [eq] at h; cases h
      | some flow =>
        rw [eq] at h
        rw [ih (prior ++ [⟨name, args, result, flow⟩]) h, List.map_append, List.append_assoc] <;> rfl

def valid (rows : Program) := !rows.isEmpty && rows.length ≤ 128 && (compile [] rows).isSome

structure Certified (rows : Program) : Prop where
  complete : ∃ fs, compile [] rows = some fs ∧ fs.map signature = rows.map declared ∧
    ∀ f ∈ fs, ∀ env, F3.run (link f).entry.target env = eval f.flow env

theorem certify (rows : Program) (h : valid rows = true) : Certified rows := by
  constructor
  cases eq : compile [] rows with
  | none => simp [valid, eq] at h
  | some fs => exact ⟨fs, rfl, inventory [] rows fs eq, fun f _ => (link f).entry.agrees⟩

end A6
