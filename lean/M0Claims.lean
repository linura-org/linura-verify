import M0

namespace M0

/-- Observe the final guard by replacing its arms with distinct markers.
    Keep every initializer and both operands. A missing guard has no probe. -/
def Expr.guardProbe {n : Nat} : Expr n → Option (Expr n)
  | .ifGt a b _ _ => some (.ifGt a b (.byte 1) (.byte 0))
  | .byte _ => none
  | .slot _ => none
  | .add _ _ => none
  | .sub _ _ => none

def Body.guardProbe : {n : Nat} → Body n → Option (Body n)
  | _, .result value => value.guardProbe.map Body.result
  | _, .bind initial rest => (guardProbe rest).map (.bind initial ·)
termination_by structural _ b => b

structure Witness where
  x : Byte
  y : Byte
  expected : Byte

structure BranchCases where
  onTrue : Witness
  onFalse : Witness

/-- Check the selected arm on the probe and the returned value on the original tree.
    The two arms can produce the same value at the boundary. -/
def Witness.Valid (w : Witness) (p probe : Program) (marker : Byte) : Prop :=
  run probe w.x w.y = .ok marker ∧ run p w.x w.y = .ok w.expected

/-- Witnesses demonstrate reachability. They never restrict the input square. -/
def Domain (p : Program) (w : BranchCases) : Prop :=
  (∀ a b : Nat, (∃ x y : Byte, x.val = a ∧ y.val = b) ↔ a < 256 ∧ b < 256) ∧
  ∃ probe : Program, p.guardProbe = some probe ∧
    w.onTrue.Valid p probe 1 ∧ w.onFalse.Valid p probe 0

def Total (p : Program) : Prop :=
  ∀ x y, ∃ result, run p x y = result ∧ ∀ other, run p x y = other → other = result

def Safe (p : Program) : Prop :=
  ∀ x y fault, run p x y ≠ .error fault

def Correct (p : Program) (spec : Nat → Nat → Nat) : Prop :=
  ∀ x y, ∃ v : Byte, run p x y = .ok v ∧ v.val = spec x.val y.val

/-- A structural certificate for the effect-free fragment. Cover both arms
    and unused bindings too. Future syntax needs an explicit rule. -/
inductive Expr.Pure {n : Nat} : Expr n → Prop where
  | byte (v) : Expr.Pure (.byte v)
  | slot (i) : Expr.Pure (.slot i)
  | add {a b} : Expr.Pure a → Expr.Pure b → Expr.Pure (.add a b)
  | sub {a b} : Expr.Pure a → Expr.Pure b → Expr.Pure (.sub a b)
  | ifGt {a b t f} : Expr.Pure a → Expr.Pure b → Expr.Pure t → Expr.Pure f → Expr.Pure (.ifGt a b t f)

inductive Body.Pure : {n : Nat} → Body n → Prop where
  | result {n} {e : Expr n} : e.Pure → Body.Pure (.result e)
  | bind {n} {e : Expr n} {rest : Body (n + 1)} :
      e.Pure → Body.Pure rest → Body.Pure (.bind e rest)

theorem Expr.pure {n : Nat} (e : Expr n) : e.Pure := by
  induction e with
  | byte v => exact .byte v
  | slot i => exact .slot i
  | add _ _ ha hb => exact .add ha hb
  | sub _ _ ha hb => exact .sub ha hb
  | ifGt _ _ _ _ ha hb ht hf => exact .ifGt ha hb ht hf

theorem Body.pure {n : Nat} (b : Body n) : b.Pure := by
  induction b with
  | result e => exact .result e.pure
  | bind e _ rest => exact .bind e.pure rest

/-- Five distinct projections for one fixed program and specification. -/
structure Claims (p : Program) (spec : Nat → Nat → Nat) (w : BranchCases) : Prop where
  domain : Domain p w
  total : Total p
  safe : Safe p
  functional : Correct p spec
  effectFree : p.Pure

theorem byteDomain (a b : Nat) :
    (∃ x y : Byte, x.val = a ∧ y.val = b) ↔ a < 256 ∧ b < 256 := by
  constructor
  · rintro ⟨x, y, rfl, rfl⟩
    exact ⟨x.isLt, y.isLt⟩
  · rintro ⟨ha, hb⟩
    exact ⟨⟨a, ha⟩, ⟨b, hb⟩, rfl, rfl⟩

/-- Structural recursion already gives a single outcome, even for faulty programs. -/
theorem total (p : Program) : Total p :=
  fun x y => ⟨run p x y, rfl, fun _ h => h.symm⟩

theorem Correct.safe {p : Program} {spec : Nat → Nat → Nat} (h : Correct p spec) :
    Safe p := by
  intro x y fault
  obtain ⟨v, hv, _⟩ := h x y
  rw [hv]
  intro impossible
  cases impossible

/-- Combine the program-specific results without re-proving the shared M0 rules. -/
theorem Correct.claims {p : Program} {spec : Nat → Nat → Nat} {w : BranchCases}
    (h : Correct p spec) (d : Domain p w) : Claims p spec w :=
  ⟨d, total p, h.safe, h, p.pure⟩

end M0
