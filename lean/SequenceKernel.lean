import FieldSequence
import Lean

namespace SequenceProgram
open SliceBounds FieldSequence

inductive Guard where
  | positive
  | nonzero
  | zero
  deriving DecidableEq, Lean.FromJson, Lean.ToJson

def enters (guard : Guard) (depth : Nat) : Bool :=
  match guard with
  | .positive => decide (depth > 0)
  | .nonzero => decide (depth ≠ 0)
  | .zero => decide (depth = 0)

-- None selects the live absolute base. Some selects a constant position.
structure Program where
  initial : Nat
  faultAt : Option Nat
  emitAt : Option Nat
  emitPayload : Bool
  guard : Guard
  childPayload : Bool
  childOffset : Nat
  decrement : Nat
  propagate : Bool
  advanceConsumed : Bool
  takeRest : Bool
  exitAt : Option Nat
  deriving DecidableEq, Lean.FromJson, Lean.ToJson

def required (guard : Guard) : Program := ⟨0, none, none, true, guard, true, 2, 1, true, true, true, none⟩

def accepts (p : Program) := decide (p = required p.guard ∧ p.guard ≠ .zero)

theorem guardCorrect (g : Guard) (ok : g ≠ .zero) (depth : Nat) :
    enters g depth = decide (depth > 0) := by
  cases g <;> cases depth <;> simp [enters] at *

-- The called field decoder is a premise. The program supplies the views,
-- offsets and control effects of the caller. All arithmetic here is natural.
abbrev Decoder := (s : LengthField.Bytes) → LengthField.Run s.size

def invokeWith (decode : Decoder) (p : Program) : Nat → Nat → Nat → LengthField.Bytes → Report
  | 0, _, base, _ => done (p.exitAt.getD base)
  | fuel + 1, depth, base, s =>
    if s.size = 0 then done (p.exitAt.getD base) else
    let field := decode s
    let charge := field.trace.length + 1
    let fail := fun problem => Report.mk [] (p.faultAt.getD base) (some ⟨depth, problem⟩) charge
    match field.result with
    | .shortHeader => fail .shortHeader
    | .overflow => fail .overflow
    | .shortPayload => fail .shortPayload
    | .field r _ =>
      let head := Field.mk (p.emitAt.getD base) (if p.emitPayload then r.count else r.rest.count) depth
      let tail := fun _ : Unit =>
        invokeWith decode p fuel depth (base + (if p.advanceConsumed then 2 + r.count else r.count))
          (s.view (if p.takeRest then r.rest else r))
      if enters p.guard depth then
        let child := invokeWith decode p fuel (depth - p.decrement) (base + p.childOffset)
          (s.view (if p.childPayload then r else r.rest))
        match child.fault with
        | some _ =>
          if p.propagate then push head charge child else push head charge (join child (tail ()))
        | none => push head charge (join child (tail ()))
      else push head charge (tail ())

def invoke := invokeWith LengthField.parse

theorem simulationWith (decode : Decoder) (same : ∀ s, decode s = LengthField.parse s)
    (g : Guard) (ok : g ≠ .zero) (fuel depth base : Nat) (s : LengthField.Bytes) :
    invokeWith decode (required g) fuel depth base s = FieldSequence.scan fuel depth base s := by
  induction fuel generalizing depth base s with
  | zero => rfl
  | succ fuel ih =>
    rw [invokeWith, FieldSequence.scan]
    by_cases zero : s.size = 0
    · rw [ite_eq_left zero, ite_eq_left zero]
      rfl
    rw [ite_eq_right zero, ite_eq_right zero]
    rw [same s]
    dsimp only
    cases parsed : (LengthField.parse s).result with
    | shortHeader | overflow | shortPayload => rfl
    | field r cap =>
      have contract := (LengthField.total s).1
      rw [parsed] at contract
      obtain ⟨_, start, _⟩ := contract
      have advance : r.rest.start = 2 + r.count := by
        change r.start + r.count = _
        rw [start]
      have guard : enters (required g).guard depth = decide (depth > 0) := guardCorrect g ok depth
      rw [guard]
      cases depth with
      | zero =>
        dsimp only [required, Option.getD, ite_true]
        rw [advance]
        exact congrArg (push _ _) (ih _ _ _)
      | succ d =>
        dsimp only
        rw [advance, start]
        rw [← ih d (base + 2) (s.view r), ← ih (d + 1) (base + (2 + r.count)) (s.view r.rest)]
        let child := invokeWith decode (required g) fuel d (base + 2) (s.view r)
        let tail := invokeWith decode (required g) fuel (d+1) (base + (2 + r.count)) (s.view r.rest)
        let emit := push ⟨base, r.count, d + 1⟩ ((LengthField.parse s).trace.length + 1)
        change (match child.fault with
            | some _ => if (required g).propagate then emit child else emit (join child tail)
            | none => emit (join child tail)) =
          (match child.fault with
            | some _ => emit child
            | none => emit (join child tail))
        cases child.fault <;> rfl

theorem simulation (g : Guard) (ok : g ≠ .zero) (fuel depth base : Nat) (s : LengthField.Bytes) :
    invoke (required g) fuel depth base s = FieldSequence.scan fuel depth base s :=
  simulationWith LengthField.parse (fun _ => rfl) g ok fuel depth base s

def run (p : Program) (depth : Nat) (s : LengthField.Bytes) : Report :=
  invoke p s.size depth p.initial s

theorem correspondence (p : Program) (ok : accepts p = true) (depth : Nat) (s : LengthField.Bytes) :
    run p depth s = FieldSequence.parse depth s ∧ Correct depth 0 s (run p depth s) ∧
    ∀ f ∈ (run p depth s).fields, Genuine s f := by
  have ⟨equal, valid⟩ : p = required p.guard ∧ p.guard ≠ .zero := of_decide_eq_true ok
  have report : run p depth s = FieldSequence.parse depth s := by
    rw [equal]
    exact simulation p.guard valid _ _ _ _
  rw [report]
  exact ⟨rfl, FieldSequence.total depth s, original depth s⟩

end SequenceProgram

open Lean
run_cmd do
  for root in [``SequenceProgram.accepts, ``SequenceProgram.guardCorrect, ``SequenceProgram.invoke,
      ``SequenceProgram.simulationWith, ``SequenceProgram.simulation, ``SequenceProgram.correspondence] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"
