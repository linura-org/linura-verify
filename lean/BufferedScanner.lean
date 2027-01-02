import WholeAppend
import LinkedKernel
import FrameLimit

namespace BufferedScanner
open FixedBuffer BufferProgram FieldSequence

structure Pipeline where
  buffer : BufferProgram.Program
  parser : LinkedScanner.Link
  published : Bool

def accepts (p : Pipeline) : Bool :=
  p.published && BufferProgram.accepts p.buffer && LinkedScanner.accepts p.parser

variable {cap : Nat}

-- The client must use the current view. An unrelated input can be longer
-- after a rejection even though all three independent programs are correct.
def run (p : Pipeline) (checked : LinkedScanner.accepts p.parser = true)
    (b : State cap) (xs : List Byte) (depth : Nat) (incoming : LengthField.Bytes) :
    Option Report :=
  if p.published then do
    let next ← repeatPush p.buffer b xs
    let view ← prefixAt next (position next p.buffer.stop)
    return LinkedScanner.run p.parser checked depth view
  else some (LinkedScanner.run p.parser checked depth incoming)

theorem composition (p : Pipeline) (ok : accepts p = true)
    (b : State cap) (xs : List Byte) (depth : Nat) (incoming : LengthField.Bytes) :
    let view := visible (extend b xs).1
    let report := parse depth view
    run p (Bool.and_eq_true_iff.mp ok).2 b xs depth incoming = some report ∧
    view.size = min cap (b.size + xs.length) ∧
    Correct depth 0 view report ∧
    (∀ f ∈ report.fields, Genuine view f) ∧
    (extend b xs).2 + report.work ≤ 3 * xs.length + (view.size * 8 + 1) := by
  obtain ⟨client, hp⟩ := Bool.and_eq_true_iff.mp (Bool.and_eq_true_iff.mp ok).1
  have hc := (Bool.and_eq_true_iff.mp ok).2
  obtain ⟨eq, correct, origins⟩ :=
    LinkedScanner.correspondence p.parser hc depth (visible (extend b xs).1)
  rw [eq] at correct origins
  refine ⟨?_, growth b xs, correct, origins, Nat.add_le_add (work b xs) correct.2⟩
  unfold run
  rw [ite_eq_left client, BufferProgram.sequence _ hp]
  change ((prefixAt (extend b xs).1 (position (extend b xs).1 p.buffer.stop)).bind
    (fun view => some (LinkedScanner.run p.parser hc depth view))) = _
  rw [(access _ hp (extend b xs).1 0).2.1]
  exact congrArg some eq

theorem fresh (p : Pipeline) (ok : accepts p = true) (capacity : Nat)
    (xs : List Byte) (depth : Nat) (incoming : LengthField.Bytes) :
    (create capacity p.buffer).bind (fun b =>
      run p (Bool.and_eq_true_iff.mp ok).2 b xs depth incoming) =
    some (parse depth (visible (extend (empty capacity (0 : Byte)) xs).1)) := by
  have hp := (Bool.and_eq_true_iff.mp (Bool.and_eq_true_iff.mp ok).1).2
  rw [(access _ hp (empty capacity (0 : Byte)) 0).1]
  exact (composition p ok _ xs depth incoming).1

theorem rejected_suffix (p : Pipeline) (ok : accepts p = true) (b : State cap)
    (xs ys : List Byte) (filled : cap ≤ b.size + xs.length) (depth : Nat)
    (first later : LengthField.Bytes) :
    run p (Bool.and_eq_true_iff.mp ok).2 b (xs ++ ys) depth later =
    run p (Bool.and_eq_true_iff.mp ok).2 b xs depth first := by
  have full : (extend b xs).1.size = cap := (growth b xs).trans (Nat.min_eq_left filled)
  have append (a : State cap) (us : List Byte) :
      (extend a (us ++ ys)).1 = (extend (extend a us).1 ys).1 := by
    induction us generalizing a with
    | nil => rfl
    | cons x us ih => exact ih (push a x).buffer
  rw [(composition p ok b (xs ++ ys) depth later).1, (composition p ok b xs depth first).1,
      append, fullSequence _ ys full]

-- Account for suspended parent suffixes in the report that actually
-- reached the caller. A malformed message may still fit the budget.
open SequenceFrames

def limited (slots depth : Nat) (result : Option Report) : Option Report := do
  let report ← result
  if peak depth report.fields ≤ slots then some report else none

theorem budget (p : Pipeline) (ok : accepts p = true) (b : State cap)
    (xs : List Byte) (depth slots : Nat) (incoming : LengthField.Bytes) :
    let view := visible (extend b xs).1
    let report := parse depth view
    let result := run p (Bool.and_eq_true_iff.mp ok).2 b xs depth incoming
    let required := peak depth report.fields
    (limited slots depth result = some report ↔
      Bounded slots depth 0 view report.fields report.cursor report.fault) ∧
    (limited slots depth result = none ↔ slots < required) ∧
    required ≤ min depth (min cap (b.size + xs.length) / 2) := by
  obtain ⟨eq, size, correct, _⟩ := composition p ok b xs depth incoming
  dsimp only
  rw [eq]
  refine ⟨admits slots depth _, ?_, Nat.le_min.mpr ⟨depthBound _ _, ?_⟩⟩
  · simp [limited, Nat.not_le]
  · have h := byteBound correct.1
    rw [size] at h
    rw [Nat.le_div_iff_mul_le (by decide : 0 < 2), Nat.mul_comm]
    exact h

theorem fixedBudget (p : Pipeline) (ok : accepts p = true) (b : State cap)
    (xs ys : List Byte) (filled : cap ≤ b.size + xs.length) (depth slots : Nat)
    (first later : LengthField.Bytes) :
    limited slots depth (run p (Bool.and_eq_true_iff.mp ok).2 b (xs ++ ys) depth later) =
    limited slots depth (run p (Bool.and_eq_true_iff.mp ok).2 b xs depth first) :=
  congrArg _ (rejected_suffix p ok b xs ys filled depth first later)

theorem firstBlocked (p : Pipeline) (ok : accepts p = true) (b : State cap)
    (xs : List Byte) (depth slots : Nat) (incoming : LengthField.Bytes)
    {f : Field}
    (hit : (run p (Bool.and_eq_true_iff.mp ok).2 b xs depth incoming).bind
      (fun r => FrameLimit.first depth slots r.fields) = some f) :
    let view := visible (extend b xs).1
    Genuine view f ∧ FrameLimit.need depth f = slots+1 ∧
      slots+1 ≤ peak depth (parse depth view).fields := by
  rw [(composition p ok b xs depth incoming).1] at hit
  exact FrameLimit.location hit

theorem fixedLocation (p : Pipeline) (ok : accepts p = true) (b : State cap)
    (xs ys : List Byte) (filled : cap ≤ b.size + xs.length) (depth slots : Nat)
    (first later : LengthField.Bytes) :
    (run p (Bool.and_eq_true_iff.mp ok).2 b (xs ++ ys) depth later).bind
      (fun r => FrameLimit.first depth slots r.fields) =
    (run p (Bool.and_eq_true_iff.mp ok).2 b xs depth first).bind
      (fun r => FrameLimit.first depth slots r.fields) := by
  rw [rejected_suffix p ok b xs ys filled depth first later]

-- Whole-batch mode scans exactly the post-operation view. A refusal
-- leaves the caller's prior storage and its entire scanner report intact.
def appendAndScan (p : Pipeline) (checked : LinkedScanner.accepts p.parser = true)
    (caller : WholeAppend.Caller) (b : State cap) (xs : List Byte)
    (depth : Nat) (incoming : LengthField.Bytes) : Option (Bool × State cap × Report) := do
  let receipt ← WholeAppend.applyBatch p.buffer caller b xs
  let report ← run p checked receipt.2 [] depth incoming
  return (receipt.1, receipt.2, report)

theorem refusedBatch (p : Pipeline) (ok : accepts p = true)
    (caller : WholeAppend.Caller) (approved : WholeAppend.accepts p.buffer caller = true)
    (b : State cap) (xs : List Byte) (depth : Nat) (incoming : LengthField.Bytes)
    (over : cap < b.size + xs.length) :
    appendAndScan p (Bool.and_eq_true_iff.mp ok).2 caller b xs depth incoming =
      some (false, b, parse depth (visible b)) := by
  rw [appendAndScan, WholeAppend.refused _ _ approved _ _ over]
  change ((run p _ b [] depth incoming).bind fun r => some (false, b, r)) = _
  rw [(composition p ok b [] depth incoming).1]
  rfl

theorem completeBatch (p : Pipeline) (ok : accepts p = true)
    (caller : WholeAppend.Caller) (approved : WholeAppend.accepts p.buffer caller = true)
    (b : State cap) (xs : List Byte) (depth : Nat) (incoming : LengthField.Bytes)
    (fits : b.size + xs.length ≤ cap) :
    let after := (extend b xs).1
    let report := parse depth (visible after)
    appendAndScan p (Bool.and_eq_true_iff.mp ok).2 caller b xs depth incoming =
      some (true, after, report) ∧ after.size = b.size + xs.length ∧
    Correct depth 0 (visible after) report ∧ (∀ f ∈ report.fields, Genuine (visible after) f) ∧
    (extend b xs).2 + report.work ≤ 3 * xs.length + (after.size * 8 + 1) := by
  obtain ⟨step, size, _⟩ := WholeAppend.commit _ _ approved _ _ fits
  obtain ⟨_, _, grammar, views, cost⟩ := composition p ok b xs depth incoming
  refine ⟨?_, size, grammar, views, cost⟩
  rw [appendAndScan, step]
  change ((run p _ (extend b xs).1 [] depth incoming).bind fun r =>
    some (true, (extend b xs).1, r)) = _
  rw [(composition p ok (extend b xs).1 [] depth incoming).1]
  rfl

-- J12 constructs this ordered set on the consumer side. Replaying a
-- structurally sound parser with just a weaker subset must still fail.
inductive Goal where
  | storage | decoder | nested | filled | continuations
  deriving Lean.FromJson, DecidableEq

def requiredGoals : List Goal := [.storage, .decoder, .nested, .filled, .continuations]

structure Selection where
  buffer : BufferProgram.Program
  decoder : SliceProgram.Program
  scanner : SequenceProgram.Program
  published : Bool
  goals : List Goal
  deriving Lean.FromJson

def Selection.program (s : Selection) : Pipeline :=
  ⟨s.buffer, ⟨s.decoder, s.scanner⟩, s.published⟩

def selected (s : Selection) : Bool :=
  decide (s.goals = requiredGoals) && accepts s.program

theorem exactSelection (s : Selection) :
    selected s = true ↔ s.goals = requiredGoals ∧ accepts s.program = true := by
  simp [selected]

-- Bind the selected names to their actual propositions. The parser sees
-- the state after all attempted pushes. Errors retain the entire report.
def obligation (p : Pipeline) (checked : LinkedScanner.accepts p.parser = true) : Goal → Prop
  | .storage => ∀ {n : Nat} (b : State n) (i : Nat) (x : Byte),
      create n p.buffer = some (empty n (0 : Byte)) ∧
      prefixAt b (position b p.buffer.stop) = some (visible b) ∧
      inspect p.buffer b i = some (get b i).value ∧
      attempt p.buffer b x = some ((push b x).buffer, (push b x).rejected)
  | .decoder => ∀ (input : LengthField.Bytes),
      LinkedScanner.decoder p.parser.provider (Bool.and_eq_true_iff.mp checked).1 input =
        LengthField.parse input
  | .nested => ∀ {n : Nat} (b : State n) (xs : List Byte) (depth : Nat) (incoming : LengthField.Bytes),
      let view := visible (extend b xs).1
      let report := parse depth view
      run p checked b xs depth incoming = some report ∧
      view.size = min n (b.size + xs.length) ∧
      Correct depth 0 view report ∧
      (∀ f ∈ report.fields, Genuine view f) ∧
      (extend b xs).2 + report.work ≤ 3 * xs.length + (view.size * 8 + 1)
  | .filled => ∀ {n : Nat} (b : State n) (xs ys : List Byte), n ≤ b.size + xs.length →
      ∀ (depth : Nat) (first later : LengthField.Bytes),
      run p checked b (xs ++ ys) depth later = run p checked b xs depth first
  | .continuations => ∀ {n : Nat} (b : State n) (xs : List Byte) (depth slots : Nat)
        (incoming : LengthField.Bytes),
      let view := visible (extend b xs).1
      let report := parse depth view
      let result := run p checked b xs depth incoming
      let required := peak depth report.fields
      (limited slots depth result = some report ↔
        Bounded slots depth 0 view report.fields report.cursor report.fault) ∧
      (limited slots depth result = none ↔ slots < required) ∧
      required ≤ min depth (min n (b.size + xs.length) / 2)

theorem discharge (s : Selection) (ok : selected s = true) :
    let p := s.program
    ∃ checked : LinkedScanner.accepts p.parser = true,
      s.goals = requiredGoals ∧ ∀ g, obligation p checked g := by
  obtain ⟨goals, valid⟩ := (exactSelection s).mp ok
  have hp := (Bool.and_eq_true_iff.mp (Bool.and_eq_true_iff.mp valid).1).2
  have hc := (Bool.and_eq_true_iff.mp valid).2
  refine ⟨hc, goals, ?_⟩
  intro g
  cases g with
  | storage =>
    intro n b i x
    obtain ⟨new, view, read⟩ := access _ hp b i
    exact ⟨new, view, read, transition _ hp b x⟩
  | decoder => exact LinkedScanner.decoder_correct _ (Bool.and_eq_true_iff.mp hc).1
  | nested => exact fun b xs depth input => composition _ valid b xs depth input
  | filled => exact fun b xs ys h depth a z => rejected_suffix _ valid b xs ys h depth a z
  | continuations => exact fun b xs depth slots input => budget _ valid b xs depth slots input

structure Trials where
  clients : List Bool
  buffers : List BufferProgram.Program
  parsers : LinkedScanner.Trials
  deriving Lean.FromJson

end BufferedScanner

open Lean
run_cmd do
  for root in [``BufferedScanner.accepts, ``BufferedScanner.composition,
      ``BufferedScanner.fresh, ``BufferedScanner.rejected_suffix,
      ``BufferedScanner.budget, ``BufferedScanner.fixedBudget,
      ``BufferedScanner.firstBlocked, ``BufferedScanner.fixedLocation,
      ``BufferedScanner.refusedBatch, ``BufferedScanner.completeBatch,
      ``BufferedScanner.exactSelection, ``BufferedScanner.discharge] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main (args : List String) : IO Unit := do
  if args == ["selection"] then
    let data ← IO.FS.readFile "selection.json"
    let items ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List BufferedScanner.Selection)))
    IO.println (toJson (items.map BufferedScanner.selected)).compress
    return
  unless args.isEmpty do throw (IO.userError "unexpected scanner arguments")
  let data ← IO.FS.readFile "pipeline.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := BufferedScanner.Trials)))
  let matrix := trials.clients.map fun published =>
    trials.buffers.map fun b => trials.parsers.providers.map fun d =>
      trials.parsers.callers.map fun c => BufferedScanner.accepts ⟨b, ⟨d, c⟩, published⟩
  IO.println (toJson matrix).compress
