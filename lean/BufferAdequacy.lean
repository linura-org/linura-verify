import FixedBuffer
import Lean

namespace BufferAdequacy
open FixedBuffer

-- At capacity the entire backing array is visible. The driver separately
-- checks rejection, capacity, size and the framing of each observation.
structure Rejection where
  prior : List Nat
  after : List Nat
  offered : Nat
  returned : Nat
  deriving Lean.FromJson

def preserved (r : Rejection) := r.after = r.prior
def returned (r : Rejection) := r.returned = r.offered
def required (r : Rejection) := (r.after, r.returned) = (r.prior, r.offered)

theorem restore (r : Rejection) : required r ↔ preserved r ∧ returned r := by
  constructor
  · intro h
    exact ⟨congrArg Prod.fst h, congrArg Prod.snd h⟩
  · rintro ⟨state, value⟩
    unfold preserved at state
    unfold returned at value
    unfold required
    rw [state, value]

def observe {cap : Nat} (b : Buffer Nat cap) (x : Nat) (out : Push Nat cap) :
    Option Rejection :=
  out.rejected.map fun v => ⟨List.ofFn b.slots, List.ofFn out.buffer.slots, x, v⟩

theorem original {cap : Nat} (b : Buffer Nat cap) (x : Nat) (h : b.size = cap) :
    ∃ r, observe b x (push b x) = some r ∧ required r := by
  rw [full b x h]
  exact ⟨⟨List.ofFn b.slots, List.ofFn b.slots, x, x⟩, rfl, rfl⟩

-- Characterize both faulty behaviors for arbitrary prefixes and values,
-- including the equal-byte cases where the mutation cannot be observed.
theorem overwrite (xs : List Nat) (old x : Nat) :
    let r : Rejection := ⟨xs ++ [old], xs ++ [x], x, x⟩
    returned r ∧ (required r ↔ x = old) := by
  dsimp only
  refine ⟨rfl, ?_⟩
  rw [restore]
  constructor
  · intro h
    have eq : xs ++ [x] = xs ++ [old] := h.1
    induction xs with
    | nil => exact (List.cons.inj eq).1
    | cons _ xs ih =>
      have tail := (List.cons.inj eq).2
      exact ih ⟨tail, rfl⟩ tail
  · intro h
    subst old
    exact ⟨rfl, rfl⟩

theorem zeroReturn (xs : List Nat) (x : Nat) :
    let r : Rejection := ⟨xs, xs, x, 0⟩
    preserved r ∧ (required r ↔ 0 = x) := by
  dsimp only
  rw [restore]
  exact ⟨rfl, fun h => h.2, fun h => ⟨rfl, h⟩⟩

private def same : List Nat → List Nat → Bool
  | [], [] => true
  | x :: xs, y :: ys => decide (x = y) && same xs ys
  | [], _ :: _ | _ :: _, [] => false

private theorem same_iff (xs ys : List Nat) : same xs ys = true ↔ xs = ys := by
  induction xs generalizing ys with
  | nil => cases ys <;> simp [same]
  | cons _ _ ih => cases ys <;> simp [same, ih]

def verdict (r : Rejection) : Bool × Bool :=
  (same r.after r.prior, decide (r.returned = r.offered))

theorem exactVerdict (r : Rejection) :
    ((verdict r).1 = true ↔ preserved r) ∧ ((verdict r).2 = true ↔ returned r) ∧
    (verdict r = (true, true) ↔ required r) := by
  simp only [verdict, Prod.mk.injEq, same_iff, decide_eq_true_eq, restore, preserved, returned]
  exact ⟨trivial, trivial, trivial⟩
end BufferAdequacy

open Lean BufferAdequacy
run_cmd do
  for root in [``original, ``restore, ``overwrite, ``zeroReturn, ``exactVerdict] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let data ← IO.FS.readFile "rejections.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array Rejection)))
  IO.println (toJson (trials.map verdict)).compress
