import M0
import Workgroup

/- G2. A two-tap unsigned byte stencil over G1's completed gather.
   Check the stage of the first overflow and the separate wrapping result. -/
namespace GatherNumerics

open Workgroup
open M0 (Byte checkedAdd)

inductive Checked where
  | value (x : Byte)
  | doubleOverflow
  | sumOverflow
  deriving DecidableEq

structure Reading where
  checked : Checked
  wrapped : Byte
  deriving DecidableEq

def encodeRow (r : Reading) : List Byte :=
  match r.checked with
  | .value b => [0, b, r.wrapped]
  | .doubleOverflow => [1, 0, r.wrapped]
  | .sumOverflow => [2, 0, r.wrapped]

def checked (x y : Byte) : Checked :=
  match checkedAdd x x with
  | .error _ => .doubleOverflow
  | .ok twice =>
    match checkedAdd twice y with
    | .error _ => .sumOverflow
    | .ok z => .value z

def wrap (x y : Byte) : Byte :=
  ⟨(x.val + y.val) % 256, Nat.mod_lt _ (by decide)⟩

def mix (x y : Byte) : Reading := ⟨checked x y, wrap (wrap x x) y⟩

abbrev total (x y : Byte) := x.val + x.val + y.val

-- Compute once in unbounded naturals, and classify the first failing step.
def ideal (x y : Byte) : Reading :=
  let status := if x.val + x.val < 256 then
                  if h : total x y < 256 then Checked.value ⟨total x y, h⟩
                  else .sumOverflow
                else .doubleOverflow
  ⟨status, ⟨total x y % 256, Nat.mod_lt _ (by decide)⟩⟩

theorem exactMix (x y : Byte) : mix x y = ideal x y := by
  have residue : wrap (wrap x x) y = ⟨total x y % 256, Nat.mod_lt _ (by decide)⟩ := by
    apply Fin.ext
    exact Nat.mod_add_mod _ _ _
  unfold mix ideal
  rw [residue, checked, checkedAdd]
  by_cases h : x.val + x.val < 256
  · rw [dite_eq_left h, ite_eq_left h]
    by_cases h2 : x.val + x.val + y.val < 256 <;> simp only [checkedAdd, total, h2, dite_true, dite_false]
  · rw [dite_eq_right h, ite_eq_right h]

variable {k : Launch Byte} {s : State Byte} {events : List Event}

def post (k : Launch Byte) (s : State Byte) (i : Nat) : Option Reading :=
  if h : i < k.input.length then (s.output i).map (mix k.input[i]) else none

def neighbour (k : Launch Byte) (i : Nat) := payload k (peer k (owner k i))

theorem postExact (ok : run k events = .ok s) (i : Nat) :
    post k s i = if h : i < k.input.length then some (ideal k.input[i] (neighbour k i)) else none := by
  rw [post, outputExact ok]
  by_cases h : i < k.input.length
  · rw [dite_eq_left h, dite_eq_left h, ite_eq_left h, Option.map_some, exactMix]
    rfl
  · rw [dite_eq_right h, dite_eq_right h]

theorem independent {other : List Event} {t : State Byte}
    (a : run k events = .ok s) (b : run k other = .ok t) (i : Nat) :
    post k s i = post k t i := (postExact a i).trans (postExact b i).symm

def fits : Option Reading → Bool
  | none => false
  | some r =>
    match r.checked with
    | .value _ => true
    | .doubleOverflow => false
    | .sumOverflow => false

def allFit (k : Launch Byte) (s : State Byte) :=
  below k.input.length (fun i => fits (post k s i))

theorem laneFits (ok : run k events = .ok s) (i : Nat) (active : i < k.input.length) :
    fits (post k s i) = true ↔ total k.input[i] (neighbour k i) < 256 := by
  rw [postExact ok, dite_eq_left active]
  generalize k.input[i] = x
  generalize neighbour k i = y
  unfold ideal
  by_cases h : x.val + x.val < 256
  · rw [ite_eq_left h]
    by_cases small : total x y < 256
    · rw [dite_eq_left small]
      exact ⟨fun _ => small, fun _ => rfl⟩
    · rw [dite_eq_right small]
      exact ⟨fun h => False.elim (Bool.noConfusion h), fun p => False.elim (small p)⟩
  · rw [ite_eq_right h]
    exact ⟨fun h => False.elim (Bool.noConfusion h),
      fun p => False.elim (h (Nat.lt_of_le_of_lt (Nat.le_add_right _ _) p))⟩

theorem allFitExact (ok : run k events = .ok s) :
    allFit k s = true ↔ ∀ (i : Nat) (h : i < k.input.length),
      total k.input[i] (neighbour k i) < 256 := by
  rw [allFit, belowExact]
  exact ⟨fun all i h => (laneFits ok i h).mp (all i h),
         fun all i h => (laneFits ok i h).mpr (all i h)⟩

end GatherNumerics
