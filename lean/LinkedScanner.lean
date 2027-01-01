import SliceKernel
import SequenceKernel

namespace LinkedScanner
open SliceBounds LengthField

-- The scanner uses a bounded span, not an unchecked pair of natural numbers.
-- Reject a wrong end, rest or length even if the payload alone is correct.
def unpack (n : Nat) : SliceProgram.Answer → Option (Result n)
  | some (.error tag) =>
    if tag = 0 then some .shortHeader else
    if tag = 1 then some .overflow else
    if tag = 2 then some .shortPayload else none
  | some (.ok [start, count, consumed, next, remaining]) =>
    if h : start + count ≤ n ∧ start + count ≤ 65535 then
      if consumed = start + count ∧ next = consumed ∧ remaining = n - next then
        some (.field ⟨start, count, h.1⟩ h.2)
      else none
    else none
  | none | some (.ok []) | some (.ok [_]) | some (.ok [_, _]) | some (.ok [_, _, _])
  | some (.ok [_, _, _, _]) | some (.ok (_ :: _ :: _ :: _ :: _ :: _ :: _)) => none

theorem unpack_observe {n : Nat} (r : Result n) :
    unpack n (SliceProgram.observe r) = some r := by
  cases r with
  | shortHeader | overflow | shortPayload => rfl
  | field span bound =>
    cases span with
    | mk start count fits =>
      simp [unpack, SliceProgram.observe, Span.rest, fits, bound]

def valid (p : SliceProgram.Program) := SliceProgram.agrees p SliceProgram.field

theorem unpack_run (p : SliceProgram.Program) (ok : valid p = true) (s : Bytes) :
    unpack s.size (SliceProgram.run s p) = some (parse s).result := by
  rw [(SliceProgram.correspondence p ok s).1]
  exact unpack_observe _

-- The trace is the model's accounting trace. The result comes from the
-- projected decoder. An unrepresentable answer cannot enter the scanner.
def decoder (p : SliceProgram.Program) (ok : valid p = true) (s : Bytes) : Run s.size :=
  ⟨(unpack s.size (SliceProgram.run s p)).get (by rw [unpack_run p ok s]; rfl), (parse s).trace⟩

private theorem getSome {α : Type} (x : Option α) (a : α) (e : x = some a) (h : x.isSome) :
    x.get h = a := by
  subst x
  rfl

theorem decoder_correct (p : SliceProgram.Program) (ok : valid p = true) (s : Bytes) :
    decoder p ok s = parse s := by
  unfold decoder
  rw [getSome _ _ (unpack_run p ok s)]

structure Link where
  provider : SliceProgram.Program
  caller : SequenceProgram.Program

structure Trials where
  providers : List SliceProgram.Program
  callers : List SequenceProgram.Program
  deriving Lean.FromJson

def accepts (l : Link) : Bool := valid l.provider && SequenceProgram.accepts l.caller

theorem simulation (l : Link) (ok : accepts l = true)
    (fuel depth base : Nat) (s : Bytes) :
    SequenceProgram.invokeWith (decoder l.provider (Bool.and_eq_true_iff.mp ok).1)
      l.caller fuel depth base s = FieldSequence.scan fuel depth base s := by
  have hc : SequenceProgram.accepts l.caller = true := (Bool.and_eq_true_iff.mp ok).2
  have ⟨eq, guard⟩ : l.caller = SequenceProgram.required l.caller.guard ∧
      l.caller.guard ≠ .zero := of_decide_eq_true hc
  have hp : valid l.provider = true := (Bool.and_eq_true_iff.mp ok).1
  change SequenceProgram.invokeWith (decoder l.provider hp) l.caller fuel depth base s = _
  rw [eq]
  exact SequenceProgram.simulationWith _ (decoder_correct l.provider hp) _ guard _ _ _ _

def run (l : Link) (ok : accepts l = true) (depth : Nat) (s : Bytes) :=
  SequenceProgram.invokeWith (decoder l.provider (Bool.and_eq_true_iff.mp ok).1)
    l.caller s.size depth l.caller.initial s

theorem correspondence (l : Link) (ok : accepts l = true) (depth : Nat) (s : Bytes) :
    run l ok depth s = FieldSequence.parse depth s ∧
    FieldSequence.Correct depth 0 s (run l ok depth s) ∧
    ∀ f ∈ (run l ok depth s).fields, FieldSequence.Genuine s f := by
  have hc : SequenceProgram.accepts l.caller = true := (Bool.and_eq_true_iff.mp ok).2
  have ⟨eq, _⟩ : l.caller = SequenceProgram.required l.caller.guard ∧
      l.caller.guard ≠ .zero := of_decide_eq_true hc
  have start : l.caller.initial = 0 := by rw [eq]; rfl
  unfold run
  rw [simulation l ok, start]
  exact ⟨rfl, FieldSequence.total depth s, FieldSequence.original depth s⟩

end LinkedScanner

open Lean
run_cmd do
  for root in [``LinkedScanner.accepts, ``LinkedScanner.decoder_correct, ``LinkedScanner.simulation,
      ``LinkedScanner.correspondence] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let data ← IO.FS.readFile "links.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := LinkedScanner.Trials)))
  let matrix := trials.providers.map fun provider =>
    trials.callers.map fun caller => LinkedScanner.accepts ⟨provider, caller⟩
  IO.println (toJson matrix).compress
