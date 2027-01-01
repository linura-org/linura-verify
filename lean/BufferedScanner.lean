import BufferKernel
import LinkedKernel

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

structure Trials where
  clients : List Bool
  buffers : List BufferProgram.Program
  parsers : LinkedScanner.Trials
  deriving Lean.FromJson

end BufferedScanner

open Lean
run_cmd do
  for root in [``BufferedScanner.accepts, ``BufferedScanner.composition,
      ``BufferedScanner.fresh, ``BufferedScanner.rejected_suffix] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let data ← IO.FS.readFile "pipeline.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := BufferedScanner.Trials)))
  let matrix := trials.clients.map fun published =>
    trials.buffers.map fun b => trials.parsers.providers.map fun d =>
      trials.parsers.callers.map fun c => BufferedScanner.accepts ⟨b, ⟨d, c⟩, published⟩
  IO.println (toJson matrix).compress
