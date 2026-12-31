import A7Cases

/- A consumer fixes the loop and the caller's contract. Only the inductive
   strengthening and the ranking function are open to search. -/
namespace H2
open A7

def advance (step : M0.Byte) : Loop :=
  {fill 240 with body := .done (F3.binary .add x (lit step))}

def original := advance 6
def revised := advance 2

def admitted (v : State) : Bool := decide (v.val ≤ 240 ∧ v.val.toNat % 6 = 0)
def finished (v : State) : Bool := decide (v.val = 240)

def proposal (stride divisor : Nat) : Rule State :=
  ⟨admitted, fun v => decide (v.val ≤ 240 ∧ v.val.toNat % stride = 0),
    finished, fun v => min 240 ((240 - v.val.toNat) / divisor)⟩

/-- Neither the admitted domain nor the caller's update budget depends on a hint. -/
def Goal (l : Loop) : Prop :=
  ∀ v, admitted v = true → ∀ fuel, 240 ≤ fuel →
    ∃ y, execute (source l) fuel v = some (.ok y) ∧
          execute (lowered l) fuel v = some (.ok y) ∧ finished y = true

def certified (l : Loop) (stride divisor : Nat) : Prop :=
  Certificate l (proposal stride divisor) ∧ Goal l

/-- Keep the certificate itself as a required lemma even though many
    different proofs of the same caller contract might exist. -/
theorem repair (l : Loop) (stride divisor : Nat)
    (h : verify l (proposal stride divisor) = true) :
    certified l stride divisor := by
  have cert := certify _ _ h
  refine ⟨cert, ?_⟩
  intro v pre fuel budget
  have bound : (proposal stride divisor).rank v ≤ fuel :=
    Nat.le_trans (Nat.min_le_left _ _) budget
  obtain ⟨y, result, _, post⟩ := cert.terminates v pre fuel bound
  exact ⟨y, result, (cert.preserves fuel v).trans result, post⟩

/-- A bad hint is evidence against the proposed lemma, never against Goal. -/
def rejected (l : Loop) (stride divisor i : Nat) : Prop :=
  testAt l (proposal stride divisor) i = false ∧
  ¬ verify l (proposal stride divisor) = true

theorem reject (l : Loop) (stride divisor i : Nat)
    (lt : decide (i < 256) = true) (h : testAt l (proposal stride divisor) i = false) :
    rejected l stride divisor i := by
  refine ⟨h, fun ok => ?_⟩
  have yes := includes _ 256 i ok (of_decide_eq_true lt)
  exact Bool.false_ne_true (h.symm.trans yes)

end H2
