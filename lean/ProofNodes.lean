import ProofData

namespace ProofNodes
open ProofData

-- Ordered operand slots, including distinct uses of the same child.
def children : Node → List Nat
  | .app f x | .lam f x | .forallE f x => [f, x]
  | .letE t v b => [t, v, b]
  | .proj _ _ x => [x]
  | .bound _ | .sort _ | .const .. | .nat _ => []

abbrev Term := Array Node

def uses (t : Term) (i : Nat) : List Nat :=
  match t[i]? with
  | some node => children node
  | none => []

def Backward (t : Term) : Prop :=
  ∀ i < t.size, ∀ j ∈ uses t i, j < i

inductive Reached (t : Term) : Nat → Prop where
  | root : 0 < t.size → Reached t (t.size - 1)
  | step {i j : Nat} : Reached t i → j ∈ uses t i → Reached t j

theorem bounded {t : Term} (order : Backward t) {i : Nat} (h : Reached t i) : i < t.size := by
  induction h with
  | root pos => exact Nat.sub_lt pos (Nat.zero_lt_succ 0)
  | step _ edge ih => exact Nat.lt_trans (order _ ih _ edge) ih

-- Backward order is essential. A disconnected cycle can otherwise supply
-- a parent for each of its nodes without any path from the final node.
theorem coverage {t : Term} (order : Backward t) :
    (∀ i, Reached t i ↔ i < t.size) ↔
    (∀ j < t.size - 1, ∃ i < t.size, j ∈ uses t i) := by
  constructor
  · intro all j hj
    have r := (all j).mpr (Nat.lt_of_lt_of_le hj (Nat.sub_le _ _))
    cases r with
    | root => exact False.elim (Nat.lt_irrefl _ hj)
    | step p e => exact ⟨_, bounded order p, e⟩
  · intro parent i
    refine ⟨bounded order, ?_⟩
    suffices ∀ d j, t.size - j ≤ d → j < t.size → Reached t j from
      this _ i (Nat.le_refl _)
    intro d
    induction d with
    | zero =>
      intro j dist lt
      exact False.elim (Nat.not_lt_of_le dist (Nat.sub_pos_of_lt lt))
    | succ d ih =>
      intro j dist lt
      cases Nat.lt_or_eq_of_le (Nat.le_sub_one_of_lt lt) with
      | inr last =>
        rw [last]
        exact .root (Nat.lt_of_le_of_lt (Nat.zero_le _) lt)
      | inl earlier =>
        obtain ⟨p, hp, e⟩ := parent j earlier
        have less := Nat.sub_lt_sub_left lt (order p hp j e)
        exact .step (ih p (Nat.le_of_lt_succ (Nat.lt_of_lt_of_le less dist)) hp) e

private def below (p : Nat → Bool) : Nat → Bool
  | 0 => true
  | n+1 => p n && below p n

private theorem each (p : Nat → Bool) (n : Nat) (ok : below p n = true) :
    ∀ i < n, p i = true := by
  induction n with
  | zero => exact fun i h => False.elim (Nat.not_lt_zero i h)
  | succ n ih =>
    rw [below, Bool.and_eq_true] at ok
    intro i hi
    cases Nat.lt_or_eq_of_le (Nat.le_of_lt_succ hi) with
    | inl h => exact ih ok.2 i h
    | inr h => exact h.symm ▸ ok.1

private theorem smaller (i : Nat) (xs : List Nat)
    (ok : xs.all (fun j => decide (j < i)) = true) : ∀ j ∈ xs, j < i := by
  induction xs with
  | nil => intro j h; cases h
  | cons x xs ih =>
    rw [List.all_cons, Bool.and_eq_true] at ok
    intro j h
    cases h with
    | head => exact of_decide_eq_true ok.1
    | tail _ h => exact ih ok.2 j h

private theorem used (j : Nat) (xs : List Nat)
    (ok : xs.any (fun k => decide (j = k)) = true) : j ∈ xs := by
  induction xs with
  | nil => contradiction
  | cons x xs ih =>
    rw [List.any_cons, Bool.or_eq_true] at ok
    cases ok with
    | inl e => exact (of_decide_eq_true e).symm ▸ List.Mem.head _
    | inr e => exact List.Mem.tail _ (ih e)

-- Linear-size witness. One parent suffices for reachability, even though
-- reconciliation still compares every ordered slot of every node.
def check (t : Term) (parents : Array Nat) : Bool :=
  decide (0 < t.size ∧ t.size ≤ 32768 ∧ parents.size = t.size - 1) &&
  below (fun i => (uses t i).all (fun j => decide (j < i))) t.size &&
  below (fun j =>
    match parents[j]? with
    | some i => decide (i < t.size) && (uses t i).any (fun k => decide (j = k))
    | none => false) (t.size - 1)

theorem sound (t : Term) (parents : Array Nat) (ok : check t parents = true) :
    0 < t.size ∧ t.size ≤ 32768 ∧ Backward t ∧ ∀ i, Reached t i ↔ i < t.size := by
  rw [check, Bool.and_eq_true, Bool.and_eq_true, decide_eq_true_eq] at ok
  obtain ⟨⟨⟨pos, size, _⟩, ordered⟩, parentsOk⟩ := ok
  have order : Backward t := fun i hi => smaller i _ (each _ _ ordered i hi)
  refine ⟨pos, size, order, (coverage order).mpr ?_⟩
  intro j hj
  have links := each _ _ parentsOk j hj
  split at links
  · rw [Bool.and_eq_true, decide_eq_true_eq] at links
    exact ⟨_, links.1, used _ _ links.2⟩
  · contradiction

private def witness (t : Term) (out : Array Nat) : Nat → Array Nat
  | 0 => out
  | i+1 =>
    let next := (uses t i).foldl (fun a j => a.setIfInBounds j i) out
    witness t next i

def parents (t : Term) : Array Nat :=
  witness t (Array.replicate (t.size - 1) t.size) t.size

end ProofNodes

open Lean
run_cmd do
  for root in [``ProofNodes.coverage, ``ProofNodes.sound, ``ProofNodes.check, ``ProofNodes.parents] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"
