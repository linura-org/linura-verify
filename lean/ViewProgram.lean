import SpanReborrow
import Lean

namespace ViewProgram
open SliceBounds SharedViews

inductive Arg where
  | start | count | zero
  deriving Lean.FromJson, DecidableEq

def Arg.eval (a b : Nat) : Arg → Nat
  | .start => a
  | .count => b
  | .zero => 0

structure Program where
  lhs : Arg
  rhs : Arg
  beginAt : Arg
  childStart : Arg
  childCount : Arg
  indexedRead : Bool
  consume : Bool
  indexedWrite : Bool
  useValue : Bool
  onSuccess : Bool
  onFailure : Bool
  deriving Lean.FromJson, DecidableEq

def required (x y : Arg) : Program :=
  ⟨x, y, .start, .start, .count, true, true, true, true, true, false⟩

def accepts (p : Program) := decide
  (p = required .start .count ∨ p = required .count .start)

variable {n : Nat}

/-- A checked addition can fail before get examines the range. -/
def bounds (n lo hi : Nat) : Option (Span n) :=
  if h : lo ≤ hi ∧ hi ≤ n then
    some ⟨lo, hi - lo, by rw [Nat.add_sub_of_le h.1]; exact h.2⟩
  else none

def select (p : Program) (limit n a b : Nat) : Option (Span n) :=
  let stop := p.lhs.eval a b + p.rhs.eval a b
  if stop ≤ limit then bounds n (p.beginAt.eval a b) stop else none

theorem range (p : Program) (ok : accepts p = true) (limit n a b : Nat) (size : n ≤ limit) :
    select p limit n a b =
      if h : a + b ≤ n then some ⟨a, b, h⟩ else none := by
  have operands : p.lhs.eval a b + p.rhs.eval a b = a + b ∧ p.beginAt.eval a b = a := by
    unfold accepts at ok
    rcases of_decide_eq_true ok with rfl | rfl
    · exact ⟨rfl, rfl⟩
    · exact ⟨Nat.add_comm b a, rfl⟩
  unfold select
  rw [operands.1, operands.2]
  by_cases fit : a + b ≤ n
  · rw [ite_eq_left (Nat.le_trans fit size), bounds,
        dite_eq_left (And.intro (Nat.le_add_right a b) fit), dite_eq_left fit]
    simp only [Nat.add_sub_cancel_left]
  · rw [dite_eq_right fit]
    by_cases small : a + b ≤ limit
    · rw [ite_eq_left small, bounds, dite_eq_right (fun h => fit h.2)]
    · rw [ite_eq_right small]

abbrev Byte := Fin 256

def borrow (p : Program) (limit : Nat) (s : Owner Byte n) (a b : Nat) :=
  if s.alive then (select p limit n a b).map fun span => (Loan.mk s.id s.next, issue s span)
  else none

theorem acquisition (p : Program) (ok : accepts p = true) (limit : Nat) (size : n ≤ limit)
    (s : Owner Byte n) (a b : Nat) :
    borrow p limit s a b = acquire s a b := by
  rw [borrow, range p ok limit n a b size]
  by_cases live : s.alive = true
  · rw [ite_eq_left live]
    by_cases h : a + b ≤ n
    · rw [dite_eq_left h, acquire, dite_eq_left (And.intro live h)]
      rfl
    · rw [dite_eq_right h, acquire, dite_eq_right (fun q => h q.2)]
      rfl
  · rw [ite_eq_right live, acquire, dite_eq_right (fun q => live q.1)]

def child (p : Program) (limit : Nat) (s : SpanReborrow.Scope Byte n) (a b : Nat) :=
  (SpanReborrow.window s).bind fun parent =>
    (select p limit parent.count (p.childStart.eval a b) (p.childCount.eval a b)).map
      fun sub => SpanReborrow.push s (SpanReborrow.translate parent sub)

theorem subloan (p : Program) (ok : accepts p = true) (limit : Nat) (size : n ≤ limit)
    (s : SpanReborrow.Scope Byte n) (a b : Nat) :
    child p limit s a b = SpanReborrow.enter s a b := by
  have args : p.childStart.eval a b = a ∧ p.childCount.eval a b = b := by
    unfold accepts at ok
    rcases of_decide_eq_true ok with rfl | rfl <;> exact ⟨rfl, rfl⟩
  rw [child, SpanReborrow.enter]
  cases SpanReborrow.window s with
  | none => rfl
  | some parent =>
    have fits := Nat.le_trans (Nat.le_add_left parent.count parent.start) (Nat.le_trans parent.fits size)
    rw [Option.bind_some, args.1, args.2, range p ok limit parent.count a b fits]
    dsimp only
    by_cases good : a + b ≤ parent.count
    · rw [dite_eq_left good, dite_eq_left good]
      rfl
    · rw [dite_eq_right good, dite_eq_right good]
      rfl

def inspect (p : Program) (s : Owner Byte n) (key : Loan) (i : Nat) :=
  (resolve s key).bind fun r => ((bytes s).view r).read (if p.indexedRead then i else 0)

def finish (p : Program) (s : Owner Byte n) (key : Loan) :=
  if p.consume then release s key else some s

theorem lifecycle (p : Program) (ok : accepts p = true) (s : Owner Byte n) (k : Loan)
    (r : Span n) (live : resolve s k = some r) (i : Nat) :
    inspect p s k i = (if i < r.count then (bytes s).read (r.start + i) else none) ∧
    finish p s k = some (retire s k.serial) ∧ expired (retire s k.serial) k := by
  unfold accepts at ok
  rcases of_decide_eq_true ok with rfl | rfl <;> exact ⟨exactRead s k r i live, returned s k r live⟩

/-- Absence means the caller cannot obtain exclusive access. An out-of-range
    mutable get is a normal false result with the original owner. -/
def write (p : Program) (s : Owner Byte n) (i : Nat) (v : Byte) :
    Option (Bool × Owner Byte n) :=
  let index := if p.indexedWrite then i else 0
  let value := if p.useValue then v else 0
  if exclusive s then
    if index < n then
      some (p.onSuccess, { s with data := fun j => if j.val = index then value else s.data j })
    else some (p.onFailure, s)
  else none

theorem mutation (p : Program) (ok : accepts p = true) (s : Owner Byte n) (i : Nat) (v : Byte) :
    write p s i v =
      if exclusive s then
        match update s i v with
        | some next => some (true, next)
        | none => some (false, s)
      else none := by
  have shape : p.indexedWrite = true ∧ p.useValue = true ∧
      p.onSuccess = true ∧ p.onFailure = false := by
    unfold accepts at ok
    rcases of_decide_eq_true ok with rfl | rfl <;> exact ⟨rfl, rfl, rfl, rfl⟩
  unfold write update
  rw [shape.1, shape.2.1, shape.2.2.1, shape.2.2.2]
  cases h : exclusive s with
  | false => rfl
  | true =>
    by_cases inside : i < n
    · rw [decide_eq_true inside]
      exact ite_eq_left inside
    · rw [decide_eq_false inside]
      exact ite_eq_right inside

/-- Reacquiring the entire owner must expose the updated byte at its
requested index and preserve every other byte, even when a read and a
write to the same wrong place would appear to round-trip. -/
theorem readAfterWrite (p : Program) (ok : accepts p = true)
    (s : Owner Byte n) (live : s.alive = true) (free : s.loans = [])
    (i : Fin n) (v : Byte) (limit : Nat) (size : n ≤ limit) :
    ∃ t k u, write p s i.val v = some (true, t) ∧ borrow p limit t 0 n = some (k, u) ∧
      inspect p u k i.val = some v ∧
      ∀ j : Fin n, j ≠ i → inspect p u k j.val = some (s.data j) := by
  obtain ⟨t, put, atIndex, preserved, _, alive⟩ := writable s live free i v
  let whole : Span n := ⟨0, n, Nat.le_of_eq (Nat.zero_add n)⟩
  let k := Loan.mk t.id t.next
  have allowed : exclusive s = true := by rw [exclusive, live, free]; rfl
  have get (j : Fin n) : inspect p (issue t whole) k j.val = some (t.data j) := by
    have read := (lifecycle p ok (issue t whole) k whole (acquired t whole alive).2 j.val).1
    change inspect p (issue t whole) k j.val =
      (if j.val < n then (bytes (issue t whole)).read (0 + j.val) else none) at read
    rw [read, ite_eq_left j.isLt, Nat.zero_add, readInside _ _ j.isLt]
    rfl
  refine ⟨t, k, issue t whole, ?_, ?_, (get i).trans (congrArg some atIndex), ?_⟩
  · rw [mutation p ok, ite_eq_left allowed, put]
  · rw [acquisition p ok limit size]
    exact (acquired t whole alive).1
  · intro j ne
    exact (get j).trans (congrArg some (preserved j ne))

end ViewProgram

open Lean
run_cmd do
  for root in [``ViewProgram.accepts, ``ViewProgram.range, ``ViewProgram.acquisition,
      ``ViewProgram.subloan, ``ViewProgram.lifecycle, ``ViewProgram.mutation, ``ViewProgram.readAfterWrite] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let text ← IO.FS.readFile "view-programs.json"
  let trials ← IO.ofExcept (Json.parse text >>= (fromJson? (α := List ViewProgram.Program)))
  IO.println (toJson (trials.map ViewProgram.accepts)).compress
