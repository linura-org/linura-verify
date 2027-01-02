import SliceKernel

/- A13. The caller either receives the first complete field, rejects
   an overflowing word, or requests exactly the next missing bytes. -/
namespace FieldDemand
open SliceBounds LengthField

structure Layout where
  header : Bool
  overflow : Bool
  body : Bool
  success : Bool
  deriving DecidableEq, Lean.FromJson

def required : Layout := ⟨true, true, true, true⟩

structure Link where
  parser : SliceProgram.Program
  caller : Layout

def accepts (p : Link) : Bool :=
  SliceProgram.agrees p.parser SliceProgram.field && decide (p.caller = required)

inductive Signal where
  | more (bytes : Nat)
  | rejected
  | ready (consumed : Nat)
  deriving DecidableEq

-- Match the five-field projection exactly. Keep the arity cases explicit
-- so the generated matcher needs no extra axioms.
def success (p : Layout) : List Nat → Option Signal
  | [] => none
  | [_] => none
  | [_, _] => none
  | [_, _, _] => none
  | [_, _, _, _] => none
  | [_, _, used, _, _] => some (if p.success then .ready used else .more 0)
  | _ :: _ :: _ :: _ :: _ :: _ :: _ => none

def failure (p : Layout) (s : Bytes) : Nat → Option Signal
  | 0 => some (.more (if p.header then 2 - s.size else 2))
  | 1 => some (if p.overflow then .rejected else .more 1)
  | 2 => (SliceProgram.eval s SliceProgram.count).map fun n =>
    .more (if p.body then n - (s.size - 2) else n)
  | _ => none

def poll (p : Layout) (s : Bytes) : SliceProgram.Answer → Option Signal
  | some (.error code) => failure p s code
  | some (.ok parts) => success p parts
  | none => none

def run (p : Link) (s : Bytes) := poll p.caller s (SliceProgram.run s p.parser)

def arrival (size stop : Nat) : Signal :=
  if 65535 < stop then .rejected
  else if size < stop then .more (stop - size) else .ready stop

def next (s : Bytes) : Signal :=
  if h : 2 ≤ s.size then arrival s.size (2 + declared s h) else .more (2 - s.size)

theorem exact (p : Link) (ok : accepts p = true) (s : Bytes) :
    run p s = some (next s) ∧ Contract s (parse s).result := by
  obtain ⟨decoder, caller⟩ := Bool.and_eq_true_iff.mp ok
  have eq : p.caller = required := of_decide_eq_true caller
  obtain ⟨same, contract⟩ := SliceProgram.correspondence p.parser decoder s
  refine ⟨?_, contract⟩
  rw [run, eq, same, next]
  cases result : (parse s).result <;> rw [result] at contract
  · have short : ¬ 2 ≤ s.size := Nat.not_le_of_lt contract
    rw [dite_eq_right short]
    rfl
  · obtain ⟨h, overflow⟩ := contract
    rw [dite_eq_left h, arrival, ite_eq_left overflow]
    rfl
  · obtain ⟨h, fits, small⟩ := contract
    rw [dite_eq_left h, arrival, ite_eq_right (Nat.not_lt_of_ge fits), ite_eq_left small]
    rw [SliceProgram.observe, poll, failure, SliceProgram.countCorrect s h]
    have offset : declared s h - (s.size - 2) = 2 + declared s h - s.size := by
      calc
        _ = (declared s h + 2) - (s.size - 2 + 2) := (Nat.add_sub_add_right ..).symm
        _ = _ := by rw [Nat.sub_add_cancel h, Nat.add_comm]
    rw [← offset]
    rfl
  · rename_i r bound
    obtain ⟨h, start, count, _⟩ := contract
    have limit := r.fits
    rw [start, count] at bound limit
    rw [dite_eq_left h, arrival, ite_eq_right (Nat.not_lt_of_ge bound),
        ite_eq_right (Nat.not_lt_of_ge limit), SliceProgram.observe, start, count]
    rfl

-- Both bytes are readable, and the remaining count used by the Rust
-- subtraction is strictly positive on exactly this error path.
theorem bodySafe (p : Link) (ok : accepts p = true) (s : Bytes)
    (missing : SliceProgram.run s p.parser = some (.error 2)) :
    ∃ h : 2 ≤ s.size, s.size - 2 < declared s h ∧ 2 + declared s h ≤ 65535 := by
  obtain ⟨same, contract⟩ :=
    SliceProgram.correspondence p.parser (Bool.and_eq_true_iff.mp ok).1 s
  rw [same] at missing
  cases result : (parse s).result <;> rw [result] at missing contract
  · rw [SliceProgram.observe] at missing; cases missing
  · rw [SliceProgram.observe] at missing; cases missing
  · obtain ⟨h, fits, small⟩ := contract
    refine ⟨h, Nat.lt_of_not_ge ?_, fits⟩
    exact fun large => (Nat.not_le_of_lt small) ((fitsRemaining h).mp large)
  · rw [SliceProgram.observe] at missing; cases missing

-- No assumption about an unseen suffix. The first header, once present,
-- remains the current header under an extension of this same input.
def Extends (s t : Bytes) : Prop :=
  s.size ≤ t.size ∧ ∀ i, i < s.size → s.read i = t.read i

theorem unchanged {s t : Bytes} (ext : Extends s t) (h : 2 ≤ s.size) :
    next t = arrival t.size (2 + declared s h) := by
  have later := Nat.le_trans h ext.1
  have lo : 0 < s.size := Nat.lt_of_lt_of_le (by decide : 0 < 2) h
  have a := ext.2 0 lo
  have b := ext.2 1 h
  rw [readInside _ _ lo, readInside _ _ (Nat.lt_of_lt_of_le lo ext.1)] at a
  rw [readInside _ _ h, readInside _ _ later] at b
  rw [next, dite_eq_left later, declared, declared, Option.some.inj a, Option.some.inj b]

theorem progress (p : Link) (ok : accepts p = true) (s t : Bytes) (ext : Extends s t) :
    match next s with
    | .rejected => run p t = some .rejected
    | .ready used => run p t = some (.ready used)
    | .more n =>
        0 < n ∧ s.size + n ≤ 65535 ∧
        (t.size < s.size + n → run p t = some (.more (s.size + n - t.size))) ∧
        (2 ≤ s.size → s.size + n ≤ t.size → run p t = some (.ready (s.size + n))) := by
  rw [next]
  by_cases header : 2 ≤ s.size
  · rw [dite_eq_left header]
    have after := (exact p ok t).1.trans (congrArg some (unchanged ext header))
    generalize 2 + declared s header = stop at after ⊢
    unfold arrival at *
    by_cases large : 65535 < stop
    · rw [ite_eq_left large] at after ⊢
      exact after
    rw [ite_eq_right large] at after ⊢
    by_cases pending : s.size < stop
    · rw [ite_eq_left pending]
      have endAt := Nat.add_sub_of_le (Nat.le_of_lt pending)
      refine ⟨Nat.sub_pos_of_lt pending, ?_, ?_, ?_⟩
      · rw [endAt]; exact Nat.le_of_not_gt large
      · intro short
        rw [endAt] at short ⊢
        rw [after, ite_eq_left short]
      · intro _ fits
        rw [endAt] at fits ⊢
        rw [after, ite_eq_right (Nat.not_lt_of_ge fits)]
    · rw [ite_eq_right pending]
      rw [ite_eq_right (Nat.not_lt_of_ge (Nat.le_trans (Nat.le_of_not_gt pending) ext.1))] at after
      exact after
  · rw [dite_eq_right header]
    have short := Nat.lt_of_not_ge header
    have endAt := Nat.add_sub_of_le (Nat.le_of_lt short)
    refine ⟨Nat.sub_pos_of_lt short, ?_, ?_, fun h => False.elim (header h)⟩
    · rw [endAt]; decide
    · intro before
      rw [endAt] at before ⊢
      rw [(exact p ok t).1, next, dite_eq_right (Nat.not_le_of_lt before)]

-- The final probe gets the entire visible prefix, which may still be
-- incomplete. A requested boundary beyond the input consumes no extra bytes.
def take (t : Bytes) (n : Nat) (h : n < t.size) : Bytes :=
  ⟨n, fun i => t.get ⟨i.val, Nat.lt_trans i.isLt h⟩⟩

theorem offered (t : Bytes) (n : Nat) (h : n < t.size) :
    Extends (take t n h) t := by
  refine ⟨Nat.le_of_lt h, ?_⟩
  intro i hi
  rw [readInside _ _ hi, readInside _ _ (Nat.lt_trans hi h)]
  rfl

theorem advance (s t : Bytes) (ext : Extends s t) (n : Nat)
    (after : s.size ≤ n) (inside : n < t.size) :
    Extends s (take t n inside) := by
  refine ⟨after, ?_⟩
  intro i hi
  exact (ext.2 i hi).trans ((offered t n inside).2 i (Nat.lt_of_lt_of_le hi after)).symm

def receive (p : Link) (t : Bytes) : Nat → Bytes → Option Signal
  | 0, s => run p s
  | fuel+1, s =>
    match run p s with
    | some (.more n) =>
      if h : s.size + n < t.size then receive p t fuel (take t _ h)
      else run p t
    | some (.ready n) => some (.ready n)
    | some .rejected => some .rejected
    | none => none

theorem one (p : Link) (ok : accepts p = true) (s t : Bytes)
    (ext : Extends s t) (header : 2 ≤ s.size) (fuel : Nat) :
    receive p t (fuel+1) s = run p t := by
  have final := progress p ok s t ext
  rw [receive, (exact p ok s).1]
  cases observed : next s <;> rw [observed] at final
  · rename_i n
    by_cases inside : s.size + n < t.size
    · have move := advance s t ext _ (Nat.le_add_right _ n) inside
      have reached := progress p ok _ _ move
      rw [observed] at reached
      have ready := reached.2.2.2 header (Nat.le_refl _)
      rw [final.2.2.2 header (Nat.le_of_lt inside)]
      dsimp only
      rw [dite_eq_left inside]
      cases fuel <;> rw [receive, ready] <;> rfl
    · dsimp only
      rw [dite_eq_right inside]
  · exact final.symm
  · exact final.symm

theorem bounded (p : Link) (ok : accepts p = true) (s t : Bytes) (ext : Extends s t) :
    receive p t 2 s = some (next t) := by
  rw [← (exact p ok t).1]
  by_cases header : 2 ≤ s.size
  · exact one p ok s t ext header 1
  rw [receive, (exact p ok s).1, next, dite_eq_right header]
  have target := Nat.add_sub_of_le (Nat.le_of_lt (Nat.lt_of_not_ge header))
  dsimp only
  split
  · rename_i inside
    exact one p ok _ t (offered t _ inside) (Nat.le_of_eq target.symm) 0
  · rfl

end FieldDemand

open Lean
run_cmd do
  for root in [``FieldDemand.accepts, ``FieldDemand.poll, ``FieldDemand.exact, ``FieldDemand.bodySafe,
               ``FieldDemand.unchanged, ``FieldDemand.progress, ``FieldDemand.bounded] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"
