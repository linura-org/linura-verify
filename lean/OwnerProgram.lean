import OwnedBuffer
import Lean

namespace OwnerProgram
open OwnedBuffer

inductive Position where
  | length
  | capacity
  | literal (n : Nat)
  deriving DecidableEq, Lean.FromJson

inductive Guard where
  | full
  | atLeast
  | different
  | below
  deriving DecidableEq, Lean.FromJson

structure Program where
  initial : Nat
  guard : Guard
  store : Position
  advance : Nat
  decrement : Nat
  takeLast : Bool
  shrink : Bool
  stop : Position
  destroy : Bool
  deriving DecidableEq, Lean.FromJson

def required (g : Guard) : Program := ⟨0, g, .length, 1, 1, true, true, .length, true⟩

def accepts (p : Program) := decide (p = required .full ∨ p = required .atLeast)

variable {α : Type} {cap : Nat}

def position (b : Store α cap) : Position → Nat
  | .length => b.size
  | .capacity => cap
  | .literal n => n

def reject (b : Store α cap) : Guard → Prop
  | .full => b.size = cap
  | .atLeast => cap ≤ b.size
  | .different => b.size ≠ cap
  | .below => b.size < cap

instance (b : Store α cap) (g : Guard) : Decidable (reject b g) := by
  cases g <;> unfold reject <;> infer_instance

/-- Separate failure of an effect from the normal return of a rejected owner. -/
def give (p : Program) (b : Store α cap) (x : α) : Option (Transfer α cap) :=
  if reject b p.guard then some ⟨b, some x⟩
  else if position b p.store < cap then
    if fits : b.size + p.advance ≤ cap then
      let cells := fun i : Fin cap => if i.val = position b p.store then some x else b.slots i
      some ⟨⟨b.size + p.advance, fits, cells⟩, none⟩
    else none
  else none

def removeAt (b : Store α cap) (index next : Nat) : Option (Transfer α cap) :=
  if hi : index < cap then
    let cells := fun i : Fin cap => if i.val = index then none else b.slots i
    if hn : next ≤ cap then some ⟨⟨next, hn, cells⟩, b.slots ⟨index, hi⟩⟩ else none
  else none

def take (p : Program) (b : Store α cap) : Option (Transfer α cap) :=
  if p.decrement ≤ b.size then
    let last := b.size - p.decrement
    removeAt b (if p.takeLast then last else 0) (if p.shrink then last else b.size)
  else some ⟨b, none⟩

theorem transfer (p : Program) (ok : accepts p = true) (b : Store α cap) (x : α) :
    give p b x = some (push b x) := by
  have guard : reject b p.guard ↔ b.size = cap := by
    unfold accepts at ok
    rcases of_decide_eq_true ok with rfl | rfl
    · exact Iff.rfl
    · exact ⟨Nat.le_antisymm b.fits, fun h => Nat.le_of_eq h.symm⟩
  have shape : p.store = .length ∧ p.advance = 1 := by
    unfold accepts at ok
    rcases of_decide_eq_true ok with rfl | rfl <;> exact ⟨rfl, rfl⟩
  unfold give
  cases Nat.eq_or_lt_of_le b.fits with
  | inl full => rw [ite_eq_left (guard.mpr full), rejects b x full]
  | inr room =>
    rw [ite_eq_right (mt guard.mp (Nat.ne_of_lt room)), shape.1, shape.2, position,
        ite_eq_left room, dite_eq_left (show b.size + 1 ≤ cap from room)]
    unfold push
    rw [FixedBuffer.push, dite_eq_left room]
    rfl

theorem removal (p : Program) (ok : accepts p = true) (b : Store α cap) :
    take p b = some (pop b) := by
  have shape : p.decrement = 1 ∧ p.takeLast = true ∧ p.shrink = true := by
    unfold accepts at ok
    rcases of_decide_eq_true ok with rfl | rfl <;> exact ⟨rfl, rfl, rfl⟩
  unfold take
  rw [shape.1, shape.2.1, shape.2.2]
  by_cases h : 0 < b.size
  · have last := Nat.lt_of_lt_of_le (Nat.sub_lt h Nat.zero_lt_one) b.fits
    rw [ite_eq_left (show 1 ≤ b.size from h), pop, dite_eq_left h]
    simp only [ite_true]
    rw [removeAt, dite_eq_left last, dite_eq_left (Nat.le_of_lt last)]
  · rw [ite_eq_right (show ¬ 1 ≤ b.size from h), pop, dite_eq_right h]

def create (p : Program) (cap : Nat) : Option (Store α cap) :=
  if h : p.initial ≤ cap then some ⟨p.initial, h, fun _ => none⟩ else none

theorem starts (p : Program) (ok : accepts p = true) (cap : Nat) :
    create (α := α) p cap = some (FixedBuffer.empty cap none) := by
  have zero : p.initial = 0 := by
    unfold accepts at ok
    rcases of_decide_eq_true ok with rfl | rfl <;> rfl
  unfold create
  rw [zero, dite_eq_left (Nat.zero_le cap)]
  rfl

theorem iterates (p : Program) (ok : accepts p = true) {b : Store α cap} {xs : List α}
    (h : Represents b xs) (i : Fin cap) :
    position b p.stop = xs.length ∧
    (b.slots i).isSome = decide (i.val < position b p.stop) ∧ b.slots i = slot xs i.val := by
  unfold accepts at ok
  rcases of_decide_eq_true ok with rfl | rfl <;> exact ⟨h.size, initialized h i, h.layout i⟩

/-- The extra observation is the final empty pop of the Rust while loop.
    Exhausted fuel is a failed interpretation, never successful cleanup. -/
def drain (p : Program) (b : Store α cap) : Nat → Option (List α)
  | 0 => none
  | n + 1 => (take p b).bind fun step =>
    match step.returned with
    | none => some []
    | some x => (drain p step.buffer n).map fun rest => if p.destroy then x :: rest else rest

theorem cleanupOrder (p : Program) (ok : accepts p = true)
    {b : Store α cap} {xs : List α} (h : Represents b xs) :
    drain p b (b.size + 1) = some xs := by
  have destroy : p.destroy = true := by
    unfold accepts at ok
    rcases of_decide_eq_true ok with rfl | rfl <;> rfl
  induction xs generalizing b with
  | nil =>
    rw [drain, removal p ok, popEmpty b h.size]
    rfl
  | cons x xs ih =>
    obtain ⟨value, rest⟩ := takes h
    rw [drain, removal p ok, h.size, List.length_cons, ← rest.size]
    rw [Option.bind_some, value]
    dsimp only
    rw [ih rest, Option.map_some, destroy]
    rfl

def client (p : Program) (b : Store α cap) : List (Command α) → Option (List α)
  | [] | .stop :: _ => drain p b (b.size + 1)
  | .give x :: rest => (give p b x).bind fun step =>
    (client p step.buffer rest).map (step.returned.toList ++ ·)
  | .take :: rest => (take p b).bind fun step =>
    (client p step.buffer rest).map (step.returned.toList ++ ·)

theorem trace (p : Program) (ok : accepts p = true) {b : Store α cap} {xs : List α}
    (h : Represents b xs) (ops : List (Command α)) :
    client p b ops = some (drops b ops) := by
  induction ops generalizing xs b with
  | nil => rw [client, cleanupOrder p ok h, drops, cleanup h]
  | cons op rest ih =>
    cases op with
    | stop => rw [client, cleanupOrder p ok h, drops, cleanup h]
    | give x =>
      cases Nat.eq_or_lt_of_le b.fits with
      | inl full =>
        simp only [client, Option.bind_some, transfer p ok, drops, rejects b x full, ih h, Option.map_some]
      | inr room =>
        simp only [client, Option.bind_some, transfer p ok, drops, ih (OwnedBuffer.accepts h x room).2, Option.map_some]
    | take =>
      cases xs with
      | nil =>
        simp only [client, Option.bind_some, removal p ok, drops, popEmpty b h.size, ih h, Option.map_some]
      | cons x xs =>
        simp only [client, Option.bind_some, removal p ok, drops, ih (takes h).2, Option.map_some]

theorem accounted (p : Program) (ok : accepts p = true) {b : Store α cap} {xs : List α}
    (h : Represents b xs) (ops : List (Command α)) (fresh : (issued ops ++ xs).Nodup) :
    ∃ log, client p b ops = some log ∧ log.Nodup ∧ ∀ x, x ∈ log ↔ x ∈ issued ops ++ xs :=
  ⟨_, trace p ok h ops, exactlyOnce h ops fresh⟩

end OwnerProgram

open Lean
run_cmd do
  for root in [``OwnerProgram.accepts, ``OwnerProgram.transfer, ``OwnerProgram.removal,
      ``OwnerProgram.starts, ``OwnerProgram.iterates, ``OwnerProgram.cleanupOrder, ``OwnerProgram.trace, ``OwnerProgram.accounted] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let data ← IO.FS.readFile "owner-programs.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List OwnerProgram.Program)))
  IO.println (toJson (trials.map OwnerProgram.accepts)).compress
