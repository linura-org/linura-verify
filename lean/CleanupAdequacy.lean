import PartialRecords
import Lean

namespace CleanupAdequacy
open PartialBuffer

variable {α : Type} {cap : Nat}

/-- A pending owner that is reported after the occupied slots can
    preserve the entire set of owners and both list lengths. -/
theorem late (x y : α) (rest : List α) (different : x ≠ y) :
    let correct := x :: y :: rest
    let changed := y :: rest ++ [x]
    changed.Perm correct ∧ changed.length = correct.length ∧ changed ≠ correct := by
  dsimp only
  have p : (y :: rest ++ [x]).Perm (x :: y :: rest) := by
    have perm : (y :: rest ++ [x]).Perm (x :: ((y :: rest) ++ [])) := List.perm_middle
    rw [List.append_nil] at perm
    exact perm
  exact ⟨p, p.length_eq, fun h => different (List.cons.inj h).1.symm⟩

theorem pendingFirst (f : Frame α cap) {initial planned made held : List α}
    (cut : Partition f initial planned made held) (x y : α) (rest : List α)
    (localOwner : f.pending = some x) (owners : held = y :: rest) (different : x ≠ y) :
    let changed := y :: rest ++ [x]
    finish f .normal ≠ some ⟨changed, []⟩ ∧
    finish f .unwind ≠ some ⟨changed, []⟩ ∧
    finish f .abort ≠ some ⟨[], changed⟩ ∧ finish f .unknown = none := by
  have order := (late x y rest different).2.2
  rw [account cut, account cut, account cut, account cut, ← cut.live, localOwner, owners]
  refine ⟨?_, ?_, ?_, rfl⟩
  · intro h
    exact order (congrArg Account.dropped (Option.some.inj h)).symm
  · intro h
    exact order (congrArg Account.dropped (Option.some.inj h)).symm
  · intro h
    exact order (congrArg Account.outstanding (Option.some.inj h)).symm

-- At capacity, staging a new token and failing to publish that same
-- token need not change a single owner or destructor event.
theorem distinctStops (b : OwnedBuffer.Store α cap) (full : b.size = cap)
    (x : α) (xs : List α) (exit : Exit) :
    let staged := prepare b (x :: xs) 0 true
    let refused := prepare b (x :: xs) 1 true
    staged.stop ≠ refused.stop ∧ staged.pending = refused.pending ∧
    staged.untouched = refused.untouched ∧ staged.buffer = refused.buffer ∧
    finish staged exit = finish refused exit := by
  dsimp only
  rw [prepare, prepare, OwnedBuffer.rejects _ _ full]
  refine ⟨fun h => (nomatch h), rfl, rfl, rfl, ?_⟩
  cases exit <;> rfl

def reorder (pending : Option α) (items : List α) : List α :=
  if pending.isSome then items.drop 1 ++ pending.toList else items

def labels (f : Frame α cap) : Frame α cap :=
  match f.stop with
  | .staged => { f with stop := .full }
  | .before | .complete | .full => f

end CleanupAdequacy

open Lean CleanupAdequacy PartialBuffer
run_cmd do
  for root in [``late, ``pendingFirst, ``distinctStops, ``reorder, ``labels] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let data ← IO.FS.readBinFile "guard-cuts.bin"
  let mut drops := ByteArray.empty
  let mut debt := ByteArray.empty
  let mut stops := ByteArray.empty
  for i in [0:data.size:5] do
    if i + 5 > data.size || data[i+3]! > 1 then throw (IO.userError "invalid cleanup cut")
    let xs := (List.range data[i+1]!.toNat).map fun j => UInt8.ofNat (j+1)
    let f := prepare (FixedBuffer.empty data[i]!.toNat none) xs data[i+2]!.toNat (data[i+3]! == 1)
    let tag := data[i+4]!
    let original := finish f (PartialRecords.decode tag)
    let afterDrop := if tag > 1 then original else
      original.map fun a => { a with dropped := reorder f.pending a.dropped }
    let afterDebt := if tag != 2 then original else
      original.map fun a => { a with outstanding := reorder f.pending a.outstanding }
    drops := PartialRecords.write f tag afterDrop drops
    debt := PartialRecords.write f tag afterDebt debt
    stops := PartialRecords.write (labels f) tag original stops
  (← IO.getStdout).write (drops ++ debt ++ stops)
