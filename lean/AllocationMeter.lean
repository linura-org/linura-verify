import Lean

/- B8/D5. One thread, no unobserved callback in a window. The accounting
   uses naturals and rejects a window outside the 64-bit no-wrap premise. -/
namespace AllocationMeter

structure Counts where
  alloc : Nat
  zeroed : Nat
  realloc : Nat
  free : Nat
  requested : Nat
  released : Nat
  deriving Lean.FromJson

def zero : Counts := ⟨0, 0, 0, 0, 0, 0⟩

def add (a b : Counts) : Counts :=
  ⟨a.alloc + b.alloc, a.zeroed + b.zeroed, a.realloc + b.realloc, a.free + b.free,
   a.requested + b.requested, a.released + b.released⟩

def fields (a : Counts) : List Nat :=
  [a.alloc, a.zeroed, a.realloc, a.free, a.requested, a.released]

def delta (a b : Counts) : List Nat :=
  [b.alloc - a.alloc, b.zeroed - a.zeroed, b.realloc - a.realloc, b.free - a.free,
   b.requested - a.requested, b.released - a.released]

inductive Callback where
  | request (size : Nat) (zeroed : Bool)
  | resize (old size : Nat) (success : Bool)
  | release (size : Nat)
  deriving Lean.FromJson

-- Count requests even when they fail. An unsuccessful resize retains the old block.
def change : Callback → Counts
  | .request n false => ⟨1, 0, 0, 0, n, 0⟩
  | .request n true => ⟨0, 1, 0, 0, n, 0⟩
  | .resize old n success => ⟨0, 0, 1, 0, n, if success then old else 0⟩
  | .release n => ⟨0, 0, 0, 1, 0, n⟩

def run (start : Counts) : List Callback → Counts
  | [] => start
  | c :: rest => run (add start (change c)) rest

def total : List Callback → Counts
  | [] => zero
  | c :: rest => add (change c) (total rest)

theorem accumulated (start : Counts) (cs : List Callback) :
    run start cs = add start (total cs) := by
  induction cs generalizing start with
  | nil => rfl
  | cons c cs ih => simp only [run, ih, total, add, Nat.add_assoc]

theorem exactDelta (start : Counts) (cs : List Callback) :
    delta start (run start cs) = fields (total cs) := by
  rw [accumulated]
  simp only [delta, add, fields, Nat.add_sub_cancel_left]

theorem resizeRelease (old n : Nat) (ok : Bool) :
    (change (.resize old n ok)).requested = n ∧
    (change (.resize old n ok)).released = (if ok then old else 0) := ⟨rfl, rfl⟩

def window (start : Counts) (cs : List Callback) : Option (List Nat) :=
  let finish := run start cs
  let bytes := delta start finish
  if (fields finish).all (· < 2 ^ 64) && bytes.all (· < 256) then some bytes else none

theorem accepted (start : Counts) (cs : List Callback) (bytes : List Nat)
    (ok : window start cs = some bytes) :
    bytes = fields (total cs) ∧ bytes.all (· < 256) = true ∧
      (fields (run start cs)).all (· < 2 ^ 64) = true := by
  unfold window at ok
  dsimp only at ok
  split at ok
  · rename_i guard
    have checks := Bool.and_eq_true_iff.mp guard
    rw [← Option.some.inj ok]
    exact ⟨exactDelta start cs, checks.2, checks.1⟩
  · contradiction

end AllocationMeter

open Lean AllocationMeter
run_cmd do
  for root in [``change, ``run, ``accumulated, ``exactDelta, ``resizeRelease, ``window, ``accepted] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let data ← IO.FS.readFile "meter.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List (Counts × List Callback))))
  IO.println (toJson (trials.map fun p => window p.1 p.2)).compress
