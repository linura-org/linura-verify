import Arithmetic
import LengthField

/- P0. A surviving mutation has a weaker checking context. It confers no
   additional approval on the candidate or on the changed requirement. -/
namespace SpecMutations
open LengthField

def Credit (a b : Fin 256) (result : Nat) : Prop :=
  result ≤ 255 ∧ result = Fixtures.credit a.val b.val

def RangeOnly (_ _ : Fin 256) (result : Nat) : Prop := result ≤ 255

theorem creditBaseline (a b : Fin 256) : Credit a b (Fixtures.credit a.val b.val) :=
  ⟨Nat.min_le_left _ _, rfl⟩

theorem swapEquivalent (a b : Fin 256) :
    Fixtures.credit b.val a.val = Fixtures.credit a.val b.val := by
  unfold Fixtures.credit
  rw [Nat.add_comm b.val a.val]

theorem constantSurvives (a b : Fin 256) : RangeOnly a b 255 := Nat.le_refl _

theorem constantDetected : ¬ Credit 0 0 255 := by
  intro h
  exact (by decide : 255 ≠ Fixtures.credit 0 0) h.2

-- The second clause constrains all error outcomes, including errors on
-- well-formed input. Removing this clause makes failure vacuously valid.
def success {n} : Result n → Bool
  | .field _ _ => true
  | .shortHeader | .shortPayload | .overflow => false

def SuccessOnly (s : Bytes) (r : Result s.size) : Prop :=
  success r = true → Contract s r

def ErrorClause (s : Bytes) (r : Result s.size) : Prop :=
  success r = false → Contract s r

theorem restored (s : Bytes) (r : Result s.size) :
    SuccessOnly s r ∧ ErrorClause s r ↔ Contract s r := by
  constructor
  · intro h
    cases e : success r with
    | true => exact h.1 e
    | false => exact h.2 e
  · intro h
    exact ⟨fun _ => h, fun _ => h⟩

theorem parserBaseline (s : Bytes) :
    SuccessOnly s (parse s).result ∧ ErrorClause s (parse s).result :=
  (restored _ _).mpr (total s).1

theorem failureSurvives (s : Bytes) : SuccessOnly s .shortHeader := by
  intro h
  contradiction

theorem failureDetected (s : Bytes) (header : 2 ≤ s.size) :
    ¬ ErrorClause s .shortHeader := by
  intro h
  exact Nat.not_lt_of_ge header (h rfl)

def emptyField : Bytes := ⟨2, fun _ => 0⟩

theorem reachableSuccess : success (parse emptyField).result = true := rfl

theorem wellFormedWitness :
    SuccessOnly emptyField .shortHeader ∧ ¬ Contract emptyField .shortHeader :=
  ⟨failureSurvives _, fun h => failureDetected _ (by decide : 2 ≤ emptyField.size)
    ((restored _ _).mpr h).2⟩

end SpecMutations
