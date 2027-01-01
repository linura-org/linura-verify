import FieldSequence
import Lean

namespace ResultPatterns
open FieldSequence

-- None projects the bound value. Some n selects a literal instead.
structure Output where
  tag : Nat
  level : Option Nat
  cursor : Option Nat
  deriving Lean.FromJson, DecidableEq

structure Arm where
  kind : Nat
  output : Output
  deriving Lean.FromJson

abbrev Program := List Arm
abbrev Wire := Nat × Nat × Nat

def select (kind : Nat) : Program → Option Output
  | [] => none
  | a :: rest => if a.kind = kind then some a.output else select kind rest

-- Constructor identities are separate from the wire's numeric tags.
def accepts (p : Program) : Bool := decide (
  p.length = 4 ∧
  select 0 p = some ⟨4, some 0, none⟩ ∧
  select 1 p = some ⟨0, none, none⟩ ∧
  select 2 p = some ⟨1, none, none⟩ ∧
  select 3 p = some ⟨2, none, none⟩)

def args : Option Fault → Nat × Nat
  | none => (0, 0)
  | some ⟨d, .shortHeader⟩ => (1, d)
  | some ⟨d, .overflow⟩ => (2, d)
  | some ⟨d, .shortPayload⟩ => (3, d)

def run (p : Program) (fault : Option Fault) (pos : Nat) : Option Wire :=
  let (kind, depth) := args fault
  (select kind p).map fun out =>
    (out.tag, out.level.getD depth, out.cursor.getD pos)

def expected (pos : Nat) : Option Fault → Wire
  | none => (4, 0, pos)
  | some ⟨d, .shortHeader⟩ => (0, d, pos)
  | some ⟨d, .overflow⟩ => (1, d, pos)
  | some ⟨d, .shortPayload⟩ => (2, d, pos)

theorem exact_result (p : Program) (ok : accepts p = true) (fault : Option Fault) (pos : Nat) :
    run p fault pos = some (expected pos fault) := by
  unfold accepts at ok
  obtain ⟨_, success, header, overflow, payload⟩ := of_decide_eq_true ok
  cases fault with
  | none => simp [run, args, success, expected]
  | some f =>
    cases f with
    | mk d reason =>
      cases reason <;> simp [run, args, header, overflow, payload, expected]

-- A decoder removes the tag without consulting the scanner or its input.
def restore (w : Wire) : Option (Option Fault × Nat) :=
  let (tag, level, pos) := w
  if tag = 4 ∧ level = 0 then some (none, pos)
  else if tag = 0 then some (some ⟨level, .shortHeader⟩, pos)
  else if tag = 1 then some (some ⟨level, .overflow⟩, pos)
  else if tag = 2 then some (some ⟨level, .shortPayload⟩, pos)
  else none

theorem round_trip (p : Program) (ok : accepts p = true) (fault : Option Fault) (pos : Nat) :
    (run p fault pos).bind restore = some (fault, pos) := by
  rw [exact_result p ok]
  cases fault with
  | none => rfl
  | some f =>
    cases f with
    | mk d reason => cases reason <;> rfl

theorem scanner (p : Program) (ok : accepts p = true) (depth : Nat) (s : LengthField.Bytes) :
    let r := parse depth s
    ∃ fault pos, (run p r.fault r.cursor).bind restore = some (fault, pos) ∧
      Parsed depth 0 s r.fields pos fault ∧ Position 0 s.size pos fault := by
  have grammar := (total depth s).1
  exact ⟨_, _, round_trip p ok _ _, grammar, position grammar⟩

end ResultPatterns

open Lean
run_cmd do
  for root in [``ResultPatterns.accepts, ``ResultPatterns.exact_result,
      ``ResultPatterns.round_trip, ``ResultPatterns.scanner] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let text ← IO.FS.readFile "patterns.json"
  let trials ← IO.ofExcept (Json.parse text >>= (fromJson? (α := List ResultPatterns.Program)))
  IO.println (toJson (trials.map ResultPatterns.accepts)).compress
