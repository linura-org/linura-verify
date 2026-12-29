import F1
import A3Composition

/- An ordered module of binary byte functions. A caller may name any earlier
   function. A call returns into a fresh slot or returns directly to its caller. -/
namespace F2
open M0

abbrev Slots (n : Nat) := Fin n × Fin n
abbrev Args (n : Nat) := F1.Code n 0 2
abbrev Fn := Byte → Byte → Outcome

inductive Body (A : Nat → Type) (m : Nat) : Nat → Type where
  | tail {n} (callee : Fin m) (args : A n) : Body A m n
  | call {n} (callee : Fin m) (args : A n) (next : Body A m (n + 1)) : Body A m n

inductive Table (L : Type) (A : Nat → Type) : Nat → Type where
  | empty : Table L A 0
  | leaf {m} (prior : Table L A m) (unit : L) : Table L A (m + 1)
  | link {m} (prior : Table L A m) (body : Body A m 2) : Table L A (m + 1)

abbrev Source := Table R0.Function Slots
abbrev Target := Table (F1.Block 2) Args

def pushArgs {n} (p : Slots n) : Args n := .seq (.load p.1) (.load p.2)

def lower {m} : {n : Nat} → Body Slots m n → Body Args m n
  | _, .tail i p => .tail i (pushArgs p)
  | _, .call i p rest => .call i (pushArgs p) (lower rest)

def compile : {m : Nat} → Source m → Target m
  | _, .empty => .empty
  | _, .leaf prior f => .leaf (compile prior) (F1.compile f)
  | _, .link prior body => .link (compile prior) (lower body)

def sourceBody {m} (lookup : Fin m → A3.Component) :
    {n : Nat} → Body Slots m n → Env n → A3.Observation
  | _, .tail i p, env => lookup i (env p.1) (env p.2)
  | _, .call i p rest, env =>
    A3.chain (lookup i (env p.1) (env p.2)) fun v => sourceBody lookup rest (extend env v)

/-- The last pushed argument is the right operand. The callee receives
    only the pair, never the caller's private slots. -/
def invoke {n} (f : Fn) (args : Args n) (env : Env n) : Outcome := do
  let stack ← args.exec env ()
  f stack.2.1 stack.1

def exec {m} (lookup : Fin m → Fn) : {n : Nat} → Body Args m n → Env n → Outcome
  | _, .tail i args, env => invoke (lookup i) args env
  | _, .call i args rest, env => do
    let v ← invoke (lookup i) args env
    exec lookup rest (extend env v)

def append {α : Type} {m} (prior : Fin m → α) (last : α) (i : Fin (m + 1)) : α :=
  if h : i.val < m then prior ⟨i.val, h⟩ else last

def interpret : {m : Nat} → Source m → Fin m → A3.Component
  | _, .empty => Fin.elim0
  | _, .leaf prior f => append (interpret prior) (R0.Executes f)
  | _, .link prior body =>
    let lookup := interpret prior
    append lookup fun x y => sourceBody lookup body fun i => A2.arg i x y

def run : {m : Nat} → Target m → Fin m → Fn
  | _, .empty => Fin.elim0
  | _, .leaf prior code => append (run prior) (F1.run code)
  | _, .link prior body =>
    let lookup := run prior
    append lookup fun x y => exec lookup body fun i => A2.arg i x y

def observes (value : Outcome) : A3.Observation := fun r t => value = r ∧ t = []
def steps (f : Fn) : A3.Component := fun x y => observes (f x y)

def Matches {m} (source : Fin m → A3.Component) (target : Fin m → Fn) : Prop :=
  ∀ i x y r t, steps (target i) x y r t ↔ source i x y r t

/-- A machine bind implements relational sequencing even on a failing call. -/
theorem bind_correct (a : Outcome) (b : Byte → Outcome)
    (first : A3.Observation) (next : Byte → A3.Observation)
    (ha : ∀ r t, observes a r t ↔ first r t)
    (hb : ∀ v r t, observes (b v) r t ↔ next v r t) (r : Outcome) (t : List String) :
    observes (a >>= b) r t ↔ A3.chain first next r t := by
  cases a with
  | ok v =>
    have same : ∀ out trace, first out trace ↔ out = .ok v ∧ trace = [] :=
      fun out trace => (ha out trace).symm.trans (and_congr eq_comm Iff.rfl)
    exact (hb v r t).trans (A3.chain_ok same next r t).symm
  | error fault =>
    constructor
    · intro h
      exact .inl ⟨fault, (ha _ _).mp ⟨rfl, h.2⟩, h.1.symm⟩
    · rintro (⟨f, ran, rfl⟩ | ⟨v, before, _, ran, _, _⟩)
      · exact (ha _ _).mpr ran
      · cases ((ha _ _).mpr ran).1

theorem body_correct {m n} {s : Fin m → A3.Component} {t : Fin m → Fn}
    (agree : Matches s t) (body : Body Slots m n) (env : Env n) (r : Outcome) (trace : List String) :
    observes (exec t (lower body) env) r trace ↔ sourceBody s body env r trace := by
  induction body generalizing r trace with
  | tail i p => exact agree i (env p.1) (env p.2) r trace
  | call i p rest ih =>
    exact bind_correct (t i (env p.1) (env p.2)) (fun v => exec t (lower rest) (extend env v))
      (s i (env p.1) (env p.2)) (fun v => sourceBody s rest (extend env v))
      (agree i (env p.1) (env p.2)) (fun v => ih (extend env v)) r trace

theorem Matches.extend {m} {s : Fin m → A3.Component} {t : Fin m → Fn}
    {a : A3.Component} {b : Fn} (prior : Matches s t)
    (last : ∀ x y r trace, steps b x y r trace ↔ a x y r trace) :
    Matches (append s a) (append t b) := by
  intro i x y r trace
  unfold append
  split
  · exact prior _ x y r trace
  · exact last x y r trace

/-- Every exported index preserves its complete set of observations. -/
theorem preserves {m} (program : Source m) : Matches (interpret program) (run (compile program)) := by
  induction program with
  | empty => intro i; exact Fin.elim0 i
  | leaf prior f ih =>
    rw [compile, interpret, run]
    exact ih.extend (F1.preserves f)
  | link prior body ih =>
    rw [compile, interpret, run]
    apply Matches.extend ih
    intro x y r trace
    exact body_correct ih body (fun i => A2.arg i x y) r trace

end F2
