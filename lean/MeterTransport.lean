import Lean
import MeterMonitor
import MeterStream

namespace Meter.Monitor.Transport
open M0

structure Header where
  epoch : Nat
  slot : Nat
  tag : Byte

structure Sample where
  epoch : Nat
  tick : Nat
  granted : Bool
  ready : Bool

-- Bytes arrive in labeled positions. Only a completion or restart
-- samples current authority and produces a monitor attempt.
inductive Event where
  | start (x : Header)
  | finish (sample : Sample) (slot : Nat) (data : Byte)
  | restart (sample : Sample) (deadline : Nat)

abbrev Pending := Option Header
abbrev Step := Pending → Event → Pending × Option Attempt

def complete (s : Sample) (slot : Nat) (x : Header) (data : Byte) : Attempt :=
  ⟨s.epoch, s.tick, s.granted, s.ready, .send slot ⟨x.tag, data⟩⟩

def denied (s : Sample) (slot : Nat) (data : Byte) : Attempt :=
  ⟨s.epoch, s.tick, false, s.ready, .send slot ⟨0, data⟩⟩

def process (clear : Bool) : Step := fun pending e =>
  match e with
  | .start x => (some x, none)
  | .restart s deadline =>
    (if clear then none else pending, some ⟨s.epoch, s.tick, s.granted, s.ready, .restart deadline⟩)
  | .finish s n b =>
    let attempt := match pending with
      | none => denied s n b
      | some x =>
        if decide (x.epoch = s.epoch) && decide (x.slot = n) then complete s n x b
        else denied s n b
    (none, some attempt)

def consume (step : Step) (pending : Pending) : List Event → List Attempt × Pending
  | [] => ([], pending)
  | e :: rest =>
    let (next, emitted) := step pending e
    let (attempts, final) := consume step next rest
    (emitted.toList ++ attempts, final)

-- The previous event alone determines the available header. In
-- particular no result from the monitor is needed to discard it.
def saved : Event → Pending
  | .start h => some h
  | .restart _ _ => none
  | .finish _ _ _ => none

def project (pending : Pending) : List Event → List Attempt × Pending
  | [] => ([], pending)
  | .start x :: es => project (some x) es
  | .restart s deadline :: es =>
    let (tail, last) := project none es
    (⟨s.epoch, s.tick, s.granted, s.ready, .restart deadline⟩ :: tail, last)
  | .finish s n b :: es =>
    let (tail, last) := project none es
    let attempt := match pending with
      | some x => if x.epoch = s.epoch ∧ x.slot = n then complete s n x b else denied s n b
      | none => denied s n b
    (attempt :: tail, last)

theorem projection (p : Pending) (es : List Event) :
    consume (process true) p es = project p es := by
  induction es generalizing p with
  | nil => rfl
  | cons e es ih =>
    rw [consume]
    cases e with
    | start x => exact ih (some x)
    | restart s d => simp only [process, ite_true, ih, project]; rfl
    | finish s n b =>
      cases p <;> simp only [process, ih, project, Bool.and_eq_true, decide_eq_true_eq] <;> rfl

theorem suffix (step : Step) (p : Pending) (xs ys : List Event) :
    consume step p (xs ++ ys) =
      let a := consume step p xs
      let b := consume step a.2 ys
      (a.1 ++ b.1, b.2) := by
  induction xs generalizing p with
  | nil => rfl
  | cons e es ih =>
    simp only [List.cons_append, consume, ih, List.append_assoc]

theorem adjacent (xs : List Event) (e : Event) :
    (consume (process true) none (xs ++ [e])).2 = saved e := by
  rw [suffix]
  cases e <;> rfl

theorem missing (g : Gate) (p : Pending) (s : Sample) (n : Nat) (b : Byte)
    (bad : ∀ x, p = some x → x.epoch = s.epoch ∧ x.slot = n → False)
    (es : List Event) :
    schedule check g (consume (process true) p (.finish s n b :: es)).1 =
      none :: schedule check (withdraw g (denied s n b)) (project none es).1 := by
  rw [projection]
  have no : ¬ Permitted g (denied s n b) := fun h => Bool.false_ne_true h.2.1
  cases p with
  | none => exact refused _ _ _ no
  | some x =>
    simp only [project, ite_eq_right (bad x rfl)]
    exact refused _ _ _ no

def Contract (step : Step) (next : Next) : Prop :=
  (∀ p es, consume step p es = project p es) ∧
  (∀ xs e, (consume step none (xs ++ [e])).2 = saved e) ∧
  ∀ es,
    let plan := schedule check initial (consume step none es).1
    Follows initial (project none es).1 plan ∧
    ∃ out, drive next 0 plan = .ok out ∧ out.map Option.isSome = plan.map Option.isSome ∧
      out.filterMap id = specification 0 (plan.filterMap id) ∧
      Framing.split (Framing.wire (plan.filterMap id) none) = (plan.filterMap id, none)

theorem compose {next : Next} (h : Monitor.Contract check next) : Contract (process true) next := by
  refine ⟨projection, adjacent, ?_⟩
  intro es
  dsimp only
  rw [projection]
  obtain ⟨out, ran, mask, spec⟩ := h.2.2 (project none es).1
  exact ⟨h.1 _ _, out, ran, mask, spec, Framing.splitWire _ _⟩

-- A header labeled for the upcoming generation arrived before its reset.
-- Retaining it changes the delivered command even with both labels checked.
def opened : Sample := ⟨1, 2, true, true⟩
def crossing : List Event := [.start ⟨1,0,1⟩, .restart opened 4, .finish opened 0 7]

example : schedule check initial (consume (process true) none crossing).1 =
    [some ⟨0,0⟩, none] := rfl
example : schedule check initial (consume (process false) none crossing).1 =
    [some ⟨0,0⟩, some ⟨1,7⟩] := rfl

theorem retained (next : Next) : ¬ Contract (process false) next := by
  intro wrong
  have eq := wrong.2.1 [.start ⟨1,0,1⟩] (.restart opened 4)
  contradiction

end Meter.Monitor.Transport

open Lean Meter.Monitor.Transport
run_cmd do
  for root in [``projection, ``suffix, ``adjacent, ``missing, ``compose, ``retained] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"
