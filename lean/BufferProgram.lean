import FixedBuffer
import Lean

namespace BufferProgram
open FixedBuffer SliceBounds

-- Failed transitions do not supply a modeled Rust rejection.
inductive Position where
  | length
  | capacity
  | literal (n : Nat)
  deriving DecidableEq, Lean.FromJson, Lean.ToJson

inductive Datum where
  | incoming
  | byte (n : Nat)
  deriving DecidableEq, Lean.FromJson, Lean.ToJson

inductive Command where
  | store (atPos : Position) (value : Datum)
  | advance (delta : Nat)
  deriving DecidableEq, Lean.FromJson, Lean.ToJson

inductive Guard where
  | full
  | atLeast
  | different
  | below
  deriving DecidableEq, Lean.FromJson, Lean.ToJson

structure Program where
  fill : Nat
  initial : Nat
  stop : Position
  throughView : Bool
  fixedIndex : Option Nat
  rejectWhen : Guard
  onError : Datum
  steps : List Command
  deriving DecidableEq, Lean.FromJson, Lean.ToJson

abbrev Byte := Fin 256
abbrev State (cap : Nat) := Buffer Byte cap
variable {cap : Nat}

def position (b : State cap) : Position → Nat
  | .length => b.size
  | .capacity => cap
  | .literal n => n

def data (incoming : Byte) : Datum → Option Byte
  | .incoming => some incoming
  | .byte n => if h : n < 256 then some ⟨n, h⟩ else none

def create (cap : Nat) (p : Program) : Option (State cap) :=
  if h : p.initial ≤ cap then
    if w : p.fill < 256 then some ⟨p.initial, h, fun _ => ⟨p.fill, w⟩⟩ else none
  else none

def prefixAt (b : State cap) (n : Nat) : Option (Slice Byte) :=
  if h : n ≤ cap then some ⟨n, fun i => b.slots ⟨i.val, Nat.lt_of_lt_of_le i.isLt h⟩⟩ else none

def inspect (p : Program) (b : State cap) (i : Nat) : Option (Option Byte) :=
  let n := if p.throughView then position b p.stop else cap
  (prefixAt b n).map fun view => view.read (p.fixedIndex.getD i)

def command (x : Byte) (b : State cap) : Command → Option (State cap)
  | .advance delta =>
    if h : b.size + delta ≤ cap then some ⟨b.size + delta, h, b.slots⟩ else none
  | .store atPos value =>
    if position b atPos < cap then
      (data x value).map fun v =>
        ⟨b.size, b.fits, fun i => if i.val = position b atPos then v else b.slots i⟩
    else none

def execute (x : Byte) (b : State cap) : List Command → Option (State cap)
  | [] => some b
  | op :: ops => (command x b op).bind fun next => execute x next ops

def rejects (b : State cap) : Guard → Bool
  | .full => decide (b.size = cap)
  | .atLeast => decide (cap ≤ b.size)
  | .different => decide (b.size ≠ cap)
  | .below => decide (b.size < cap)

def attempt (p : Program) (b : State cap) (x : Byte) : Option (State cap × Option Byte) :=
  if rejects b p.rejectWhen then (data x p.onError).map fun v => (b, some v)
  else (execute x b p.steps).map fun next => (next, none)

def required (guard : Guard) : Program :=
  ⟨0, 0, .length, true, none, guard, .incoming, [.store .length .incoming, .advance 1]⟩

def accepts (p : Program) : Bool :=
  decide (p = required .full ∨ p = required .atLeast)

theorem guardCorrect (p : Program) (ok : accepts p = true) (b : State cap) :
    rejects b p.rejectWhen = true ↔ b.size = cap := by
  unfold accepts at ok
  rcases of_decide_eq_true ok with rfl | rfl
  · simp only [required, rejects, decide_eq_true_eq]
  · simp only [required, rejects, decide_eq_true_eq]
    exact ⟨fun h => Nat.le_antisymm b.fits h, fun e => Nat.le_of_eq e.symm⟩

theorem commit (b : State cap) (x : Byte) (room : b.size < cap) :
    execute x b [.store .length .incoming, .advance 1] = some (push b x).buffer := by
  have fits : b.size + 1 ≤ cap := room
  rw [execute, command, position, ite_eq_left room, data, Option.map_some, Option.bind_some,
      execute, command, push, dite_eq_left room]
  dsimp only
  rw [dite_eq_left fits, Option.bind_some, execute]

theorem transition (p : Program) (ok : accepts p = true) (b : State cap) (x : Byte) :
    attempt p b x = some ((push b x).buffer, (push b x).rejected) := by
  have shape : p.onError = .incoming ∧ p.steps = [.store .length .incoming, .advance 1] := by
    unfold accepts at ok
    rcases of_decide_eq_true ok with rfl | rfl <;> exact ⟨rfl, rfl⟩
  unfold attempt
  cases Nat.eq_or_lt_of_le b.fits with
  | inl h =>
    rw [ite_eq_left ((guardCorrect p ok b).mpr h), shape.1, full b x h]
    rfl
  | inr h =>
    rw [ite_eq_right (mt (guardCorrect p ok b).mp (Nat.ne_of_lt h)), shape.2,
        commit b x h, (appends b x h).accepted]
    rfl

theorem access (p : Program) (ok : accepts p = true) (b : State cap) (i : Nat) :
    create cap p = some (empty cap (0 : Byte)) ∧
    prefixAt b (position b p.stop) = some (visible b) ∧
    inspect p b i = some (get b i).value := by
  have size : prefixAt b b.size = some (visible b) := by
    unfold prefixAt
    rw [dite_eq_left b.fits]
    rfl
  unfold accepts at ok
  rcases of_decide_eq_true ok with rfl | rfl <;>
    refine ⟨?_, size, ?_⟩
  all_goals
    first
    | unfold create required
      dsimp only
      rw [dite_eq_left (Nat.zero_le cap), dite_eq_left (by decide : 0 < 256)]
      rfl
    | rw [(indexed b i).1]
      simp only [inspect, required, position, ite_true, size]
      rfl

def repeatPush (p : Program) (b : State cap) : List Byte → Option (State cap)
  | [] => some b
  | x :: xs => (attempt p b x).bind fun pair => repeatPush p pair.1 xs

theorem sequence (p : Program) (ok : accepts p = true) (b : State cap) (xs : List Byte) :
    repeatPush p b xs = some (extend b xs).1 := by
  induction xs generalizing b with
  | nil => rfl
  | cons x xs ih =>
    rw [repeatPush, transition p ok]
    exact ih _

end BufferProgram

open Lean
run_cmd do
  for root in [``BufferProgram.accepts, ``BufferProgram.access, ``BufferProgram.guardCorrect,
      ``BufferProgram.transition, ``BufferProgram.sequence] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let data ← IO.FS.readFile "buffer-programs.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List BufferProgram.Program)))
  IO.println (toJson (trials.map BufferProgram.accepts)).compress
