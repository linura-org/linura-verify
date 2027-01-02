import BufferKernel
import LinkedKernel
import SequenceFrames

namespace Ingest
open BufferProgram FixedBuffer FieldSequence

-- The source binder resolves the two returns to different owners.
-- Decoder, scanner and storage programs are selected by the consumer.
structure Caller where
  backwards : Bool
  start : Nat
  value : Datum
  breakOnErr : Bool
  step : Nat
  depth : Option Nat
  suffix : Bool
  deriving Lean.FromJson, DecidableEq

def required : Caller := ⟨false, 0, .incoming, true, 1, none, true⟩

structure Program where
  feed : Caller
  buffer : BufferProgram.Program
  parser : LinkedScanner.Link

def accepts (p : Program) : Bool :=
  decide (p.feed = required) && BufferProgram.accepts p.buffer && LinkedScanner.accepts p.parser

variable {cap : Nat}

-- One push can fail, and then the cursor must stay on that byte.
def walk (p : Program) (s : State cap) (pos : Nat) :
    List Byte → Option (State cap × Nat × Nat)
  | [] => some (s, pos, 0)
  | x :: xs =>
    (data x p.feed.value).bind fun byte =>
    (attempt p.buffer s byte).bind fun move =>
      if move.2.isSome = p.feed.breakOnErr then some (move.1, pos, 1)
      else (walk p move.1 (pos + p.feed.step) xs).bind fun rest =>
        some (rest.1, rest.2.1, rest.2.2 + 1)

def consumed (b : State cap) (xs : List Byte) : Nat := min (cap - b.size) xs.length

def attempts (b : State cap) (xs : List Byte) : Nat := min (cap - b.size + 1) xs.length

theorem loop (p : Program) (ok : accepts p = true)
    (b : State cap) (pos : Nat) (xs : List Byte) :
    walk p b pos xs = some ((extend b xs).1, pos + consumed b xs, attempts b xs) := by
  obtain ⟨shape, valid⟩ := Bool.and_eq_true_iff.mp (Bool.and_eq_true_iff.mp ok).1
  have hc := of_decide_eq_true shape
  induction xs generalizing b pos with
  | nil => simp [walk, extend, consumed, attempts]
  | cons x xs ih =>
    rw [walk, hc, extend]
    rw [show required.value = .incoming from rfl, data, Option.bind_some, transition _ valid,
        Option.bind_some]
    cases Nat.eq_or_lt_of_le b.fits with
    | inl full =>
      rw [FixedBuffer.full _ _ full]
      simp [fullSequence _ _ full, consumed, attempts, full, required]
    | inr room =>
      have ap := appends b x room
      have left : cap - b.size = cap - (push b x).buffer.size + 1 := by
        rw [ap.length, ← Nat.sub_sub, Nat.sub_add_cancel (Nat.sub_pos_of_lt room)]
      rw [ap.accepted, ite_eq_right (by decide : ¬ (none : Option Byte).isSome = required.breakOnErr),
          ih, Option.bind_some]
      simp [required, consumed, attempts, left, Nat.succ_min_succ, Nat.add_assoc, Nat.add_comm 1]

-- Results retain the cursor, hence the identity of even an empty retry slice.
def feed (p : Program) (verified : LinkedScanner.accepts p.parser = true)
    (b : State cap) (xs : List Byte) (depth : Nat) :
    Option (State cap × Report × Nat × List Byte × Nat) :=
  (walk p b p.feed.start (if p.feed.backwards then xs.reverse else xs)).bind fun result =>
    let next := result.1
    let cursor := result.2.1
    if cursor > xs.length then none else
    (prefixAt next (position next p.buffer.stop)).bind fun view =>
      let report := LinkedScanner.run p.parser verified (p.feed.depth.getD depth) view
      some (next, report, cursor, if p.feed.suffix then xs.drop cursor else xs.take cursor, result.2.2)

theorem split (b : State cap) (xs : List Byte) :
    let k := consumed b xs
    (extend b xs).1 = (extend b (xs.take k)).1 ∧
    xs.take k ++ xs.drop k = xs ∧
    (k < xs.length → (extend b xs).1.size = cap) := by
  dsimp only
  refine ⟨?_, List.take_append_drop _ _, ?_⟩
  · induction xs generalizing b with
    | nil => simp
    | cons x xs ih =>
      rw [extend]
      cases Nat.eq_or_lt_of_le b.fits with
      | inl h =>
        rw [full _ _ h]
        simp [consumed, h, fullSequence _ _ h]
      | inr room =>
        have left : cap - b.size = cap - (push b x).buffer.size + 1 := by
          rw [(appends _ _ room).length, ← Nat.sub_sub, Nat.sub_add_cancel (Nat.sub_pos_of_lt room)]
        unfold consumed
        rw [left, List.length_cons, Nat.succ_min_succ, List.take_succ_cons]
        exact ih (push b x).buffer
  · intro short
    have le := Nat.le_of_lt (Nat.lt_of_not_ge (fun h => by
      rw [consumed, Nat.min_eq_right h] at short
      exact Nat.lt_irrefl _ short))
    rw [growth, Nat.add_comm, Nat.min_eq_left (Nat.sub_le_iff_le_add.mp le)]

-- Published bytes are not merely a length. Old bytes survive every
-- attempted append and each accepted input byte occupies its own slot.
theorem preserved (b : State cap) (xs : List Byte) (i : Nat) (old : i < b.size) :
    (get (extend b xs).1 i).value = (get b i).value := by
  induction xs generalizing b with
  | nil => rfl
  | cons x xs ih =>
    cases Nat.eq_or_lt_of_le b.fits with
    | inl h => rw [fullSequence _ _ h]
    | inr h =>
      have ap := appends b x h
      have inside : i < (push b x).buffer.size := by
        rw [ap.length]
        exact Nat.lt_succ_of_lt old
      exact (ih _ inside).trans (ap.prior i old)

def offered : List Byte → Nat → Option Byte
  | [], _ => none
  | x :: _, 0 => some x
  | _ :: xs, i + 1 => offered xs i

theorem ordered (b : State cap) (xs : List Byte) (i : Nat) (x : Byte)
    (source : offered xs i = some x) (room : b.size + i < cap) :
    (get (extend b xs).1 (b.size + i)).value = some x := by
  induction xs generalizing b i with
  | nil => rw [offered] at source; contradiction
  | cons y ys ih =>
    have ap := appends b y (Nat.lt_of_le_of_lt (Nat.le_add_right _ _) room)
    cases i with
    | zero =>
      have inside : b.size < (push b y).buffer.size := by
        rw [ap.length]
        exact Nat.lt_succ_self _
      have same : y = x := Option.some.inj source
      exact (preserved _ ys _ inside).trans (ap.value.trans (congrArg some same))
    | succ i =>
      have offset : b.size + (i + 1) = (push b y).buffer.size + i := by
        rw [ap.length, Nat.add_assoc, Nat.add_comm 1]
      rw [offset] at room ⊢
      exact ih (push b y).buffer i source room

theorem correspondence (p : Program) (ok : accepts p = true)
    (b : State cap) (xs : List Byte) (depth slots : Nat) :
    let next := (extend b xs).1
    let view := visible next
    let report := parse depth view
    let k := consumed b xs
    feed p (Bool.and_eq_true_iff.mp ok).2 b xs depth =
      some (next, report, k, xs.drop k, attempts b xs) ∧
    next.size = min cap (b.size + xs.length) ∧
    Correct depth 0 view report ∧ (∀ f ∈ report.fields, Genuine view f) ∧
    (SequenceFrames.peak depth report.fields ≤ slots ↔
      SequenceFrames.Bounded slots depth 0 view report.fields report.cursor report.fault) ∧
    3 * attempts b xs + report.work ≤ 3 * xs.length + (view.size * 8 + 1) := by
  obtain ⟨shape, valid⟩ := Bool.and_eq_true_iff.mp (Bool.and_eq_true_iff.mp ok).1
  have hp := (Bool.and_eq_true_iff.mp ok).2
  obtain ⟨eq, grammar, origin⟩ := LinkedScanner.correspondence p.parser hp depth (visible (extend b xs).1)
  rw [eq] at grammar origin
  refine ⟨?_, growth b xs, grammar, origin, ⟨SequenceFrames.sufficient grammar.1, SequenceFrames.necessary⟩,
    Nat.add_le_add (Nat.mul_le_mul_left _ (Nat.min_le_right _ _)) grammar.2⟩
  change feed p hp b xs depth = _
  unfold feed
  have bound : consumed b xs ≤ xs.length := Nat.min_le_right _ _
  have base : p.feed.start = 0 := by rw [of_decide_eq_true shape]; rfl
  have order : p.feed.backwards = false := by rw [of_decide_eq_true shape]; rfl
  rw [base, order, ite_eq_right (by decide : ¬false = true), loop _ ok, Option.bind_some]
  dsimp only
  rw [Nat.zero_add, ite_eq_right (Nat.not_lt_of_le bound),
      (access _ valid (extend b xs).1 0).2.1, Option.bind_some]
  simp [of_decide_eq_true shape, required, eq]

-- Retrying the unconsumed suffix against unchanged full storage cannot
-- lose another byte or alter an earlier diagnostic.
theorem retry (p : Program) (ok : accepts p = true)
    (b : State cap) (xs : List Byte) (depth : Nat) (short : consumed b xs < xs.length) :
    let next := (extend b xs).1
    let tail := xs.drop (consumed b xs)
    feed p (Bool.and_eq_true_iff.mp ok).2 next tail depth =
      some (next, parse depth (visible next), 0, tail, 1) := by
  let next := (extend b xs).1
  let tail := xs.drop (consumed b xs)
  have full : next.size = cap := (split b xs).2.2 short
  have more : 1 ≤ tail.length := by
    rw [show tail = xs.drop (consumed b xs) from rfl, List.length_drop]
    exact Nat.sub_pos_of_lt short
  change feed p _ next tail depth = _
  rw [(correspondence p ok next tail depth 0).1, fullSequence next tail full]
  simp [attempts, consumed, full, Nat.min_eq_left more]
  exact ⟨rfl, rfl, rfl⟩

structure Trials where
  clients : List Caller
  buffers : List BufferProgram.Program
  parsers : LinkedScanner.Trials
  deriving Lean.FromJson

end Ingest

open Lean
run_cmd do
  for root in [``Ingest.accepts, ``Ingest.loop, ``Ingest.split, ``Ingest.preserved,
      ``Ingest.ordered, ``Ingest.correspondence, ``Ingest.retry] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let data ← IO.FS.readFile "ingest.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Ingest.Trials)))
  let matrix := trials.clients.map fun client =>
    trials.buffers.map fun b => trials.parsers.providers.map fun d =>
      trials.parsers.callers.map fun c => Ingest.accepts ⟨client, b, ⟨d, c⟩⟩
  IO.println (toJson matrix).compress
