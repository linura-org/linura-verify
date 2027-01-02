import LinkedKernel
import WholeAppend
import SequenceFrames

/- One outer frame, with independent validation of its enclosed sequence.
   The caller publishes neither its new cursor nor a prefix on refusal. -/
namespace FrameTransfer
open FixedBuffer SliceBounds LengthField SequenceFrames
open BufferProgram (Byte State)

structure Caller where
  scanTail : Bool
  zeroDepth : Bool
  copyTail : Bool
  consumeOnFull : Bool
  retain : Bool
  deriving DecidableEq, Lean.FromJson

def required : Caller := ⟨false, false, false, false, false⟩

structure Program where
  link : LinkedScanner.Link
  buffer : BufferProgram.Program
  batch : WholeAppend.Caller
  caller : Caller

def accepts (p : Program) : Bool :=
  LinkedScanner.accepts p.link && WholeAppend.accepts p.buffer p.batch && decide (p.caller = required)

inductive Status where
  | outer (e : FieldSequence.Problem)
  | inner (atByte : Nat) (e : FieldSequence.Fault)
  | full | committed

structure Outcome (n : Nat) where
  status : Status
  input : Bytes
  buffer : State n

variable {n : Nat}

def bytes (s : Bytes) := List.ofFn s.get

@[simp] theorem byteCount (s : Bytes) : (bytes s).length = s.size := List.length_ofFn

theorem prior (b : State n) (xs : List Byte) (i : Nat) (old : i < b.size) :
    (get (extend b xs).1 i).value = (get b i).value := by
  induction xs generalizing b with
  | nil => rfl
  | cons x xs ih =>
    rw [extend]
    dsimp only
    cases Nat.eq_or_lt_of_le b.fits with
    | inl h => rw [full b x h]; exact ih b old
    | inr h =>
      have step := appends b x h
      rw [ih _ (by rw [step.length]; exact Nat.lt_succ_of_lt old)]
      exact step.prior _ old

theorem contents (b : State n) (xs : List Byte) (space : b.size + xs.length ≤ n)
    (i : Nat) (hi : i < xs.length) :
    (get (extend b xs).1 (b.size + i)).value = some xs[i] := by
  induction xs generalizing b i with
  | nil => exact False.elim (Nat.not_lt_zero _ hi)
  | cons x xs ih =>
    rw [List.length_cons, Nat.add_comm xs.length, ← Nat.add_assoc] at space
    have can : b.size < n := Nat.le_trans (Nat.le_add_right _ _) space
    have step := appends b x can
    have next : (push b x).buffer.size + xs.length ≤ n := by
      rw [step.length]
      exact space
    rw [extend]
    dsimp only
    cases i with
    | zero =>
      rw [Nat.add_zero, prior _ _ _ (by rw [step.length]; exact Nat.lt_succ_self _)]
      exact step.value
    | succ i =>
      have recur := ih _ next i (Nat.lt_of_succ_lt_succ hi)
      rw [step.length, Nat.add_assoc, Nat.add_comm 1] at recur
      exact recur

theorem payload (b : State n) (s : Bytes) (space : b.size + s.size ≤ n) (i : Fin s.size) :
    (get (extend b (bytes s)).1 (b.size + i.val)).value = some (s.get i) := by
  have room : b.size + (bytes s).length ≤ n := by rw [byteCount]; exact space
  have h : i.val < (bytes s).length := by rw [byteCount]; exact i.isLt
  rw [contents b _ room _ h]
  exact congrArg some (List.getElem_ofFn (f := s.get) h)

def transfer (p : Program) (checked : LinkedScanner.accepts p.link = true)
    (b : State n) (s : Bytes) (depth : Nat) : Option (Outcome n) :=
  match (LinkedScanner.decoder p.link.provider (Bool.and_eq_true_iff.mp checked).1 s).result with
  | .shortHeader => some ⟨.outer .shortHeader, s, b⟩
  | .overflow => some ⟨.outer .overflow, s, b⟩
  | .shortPayload => some ⟨.outer .shortPayload, s, b⟩
  | .field r _ =>
    let body := s.view r
    let tail := s.view r.rest
    let report := LinkedScanner.run p.link checked (if p.caller.zeroDepth then 0 else depth)
      (if p.caller.scanTail then tail else body)
    match report.fault with
    | some e => some ⟨.inner report.cursor e, s, b⟩
    | none =>
      let batch := bytes (if p.caller.copyTail then tail else body)
      (WholeAppend.applyBatch p.buffer p.batch b batch).map fun result =>
        if result.1 then ⟨.committed, if p.caller.retain then s else tail, result.2⟩
        else ⟨.full, if p.caller.consumeOnFull then tail else s, result.2⟩

-- The specification is stated on mathematical end offsets, the original
-- slice and destination reads. It never consults the disposition flags.
def Contract (b : State n) (s : Bytes) (depth : Nat) (result : Option (Outcome n)) :
    Result s.size → Prop
  | .shortHeader => result = some ⟨.outer .shortHeader, s, b⟩
  | .overflow => result = some ⟨.outer .overflow, s, b⟩
  | .shortPayload => result = some ⟨.outer .shortPayload, s, b⟩
  | .field r _ =>
    let body := s.view r
    let report := FieldSequence.parse depth body
    FieldSequence.Correct depth 0 body report ∧
    2 * peak depth report.fields ≤ r.count ∧
    r.rest.count < s.size ∧
    match report.fault with
    | some e => result = some ⟨.inner report.cursor e, s, b⟩
    | none =>
      if b.size + r.count ≤ n then
        ∃ next, result = some ⟨.committed, s.view r.rest, next⟩ ∧
          next.size = b.size + body.size ∧
          (∀ i, i < b.size → (get next i).value = (get b i).value) ∧
          (∀ i : Fin body.size, (get next (b.size + i.val)).value = some (body.get i)) ∧
          (extend b (bytes body)).2 ≤ 3 * r.count
      else result = some ⟨.full, s, b⟩

theorem atomic (p : Program) (ok : accepts p = true)
    (b : State n) (s : Bytes) (depth : Nat) :
    ∃ checked : LinkedScanner.accepts p.link = true,
      LengthField.Contract s (parse s).result ∧ (parse s).trace.length ≤ 7 ∧
      Contract b s depth (transfer p checked b s depth) (parse s).result := by
  obtain ⟨providers, choice⟩ := Bool.and_eq_true_iff.mp ok
  obtain ⟨checked, batch⟩ := Bool.and_eq_true_iff.mp providers
  have shape : p.caller = required := of_decide_eq_true choice
  obtain ⟨spec, cost⟩ := LengthField.total s
  refine ⟨checked, spec, cost, ?_⟩
  rw [transfer, LinkedScanner.decoder_correct, shape]
  generalize (parse s).result = outer at spec ⊢
  cases outer with
  | shortHeader | overflow | shortPayload => rfl
  | field r bound =>
    dsimp [required, Contract]
    obtain ⟨eq, correct, _⟩ := LinkedScanner.correspondence p.link checked depth (s.view r)
    rw [eq] at correct ⊢
    refine ⟨correct, byteBound correct.1, (FieldSequence.progress spec).2.2, ?_⟩
    cases (FieldSequence.parse depth (s.view r)).fault with
    | some => rfl
    | none =>
      dsimp only
      have len : (bytes (s.view r)).length = r.count := byteCount _
      by_cases fits : b.size + r.count ≤ n
      · rw [ite_eq_left fits]
        have room : b.size + (bytes (s.view r)).length ≤ n := by rw [len]; exact fits
        obtain ⟨commit, size, cost'⟩ := WholeAppend.commit _ _ batch b _ room
        rw [commit]
        rw [len] at size cost'
        exact ⟨_, rfl, size, prior _ _, payload _ _ fits, cost'⟩
      · rw [ite_eq_right fits]
        rw [← len] at fits
        rw [WholeAppend.refused _ _ batch _ _ (Nat.lt_of_not_ge fits)]
        rfl

end FrameTransfer

open Lean FrameTransfer
run_cmd do
  for root in [``FrameTransfer.accepts, ``FrameTransfer.contents, ``FrameTransfer.atomic] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

structure Trials where
  parsers : LinkedScanner.Trials
  buffers : List BufferProgram.Program
  batches : List WholeAppend.Caller
  callers : List Caller
  deriving FromJson

def main : IO Unit := do
  let data ← IO.FS.readFile "transfer.json"
  let t ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Trials)))
  let matrix := t.callers.map fun c => t.parsers.providers.map fun d =>
    t.parsers.callers.map fun s => t.buffers.map fun b => t.batches.map fun w =>
      accepts ⟨⟨d, s⟩, b, w, c⟩
  IO.println (toJson matrix).compress
