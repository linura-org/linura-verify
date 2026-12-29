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

end A5
