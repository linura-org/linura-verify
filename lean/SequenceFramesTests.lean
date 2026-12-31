import SequenceFrames
import Lean.Elab.Command
import Lean.Util.CollectAxioms

open Lean SequenceFrames

private def bytes (data : Array (Fin 256)) : LengthField.Bytes := ⟨data.size, fun i => data[i]⟩

example : peak 9 (FieldSequence.parse 9 (bytes #[0,0,0,0])).fields = 1 := rfl
example : (withinBudget 1 2 (bytes #[4,0,2,0,254,255])) = none := rfl
example : (withinBudget 2 2 (bytes #[4,0,2,0,254,255])).map FieldSequence.Report.cursor =
    some 4 := rfl
example : peak 2 (FieldSequence.parse 2 (bytes #[1,0,9,2,0,0,0])).fields = 1 := rfl

-- The transcript extends the existing sequence wire by one peak byte.
private def put (out : ByteArray) (value : Nat) : Nat → ByteArray
  | 0 => out
  | width+1 => put (out.push value.toUInt8) (value / 256) width

private def record (out : ByteArray) (depth : Nat) (s : LengthField.Bytes) : Option ByteArray :=
  let n := peak depth (FieldSequence.parse depth s).fields
  if n > depth || 2*n > s.size || (n > 0 && (withinBudget (n-1) depth s).isSome) then none
  else
    match withinBudget n depth s with
    | none => none
    | some r =>
      let result := r.fields.foldl (fun buffer f =>
        put (put ((buffer.push 3).push f.depth.toUInt8) f.offset 4) f.size 2) (out.push n.toUInt8)
      let finish := fun (tag : UInt8) (level : Nat) =>
        some (put ((result.push tag).push level.toUInt8) r.cursor 4)
      match r.fault with
      | none => finish 4 0
      | some e =>
        match e.problem with
        | .shortHeader => finish 0 e.depth
        | .overflow => finish 1 e.depth
        | .shortPayload => finish 2 e.depth

run_cmd do
  for root in [``peak, ``depthBound, ``siblings, ``descend, ``nestedPeak, ``failedPeak,
      ``necessary, ``sufficient, ``exactPeak, ``SequenceFrames.erase, ``byteBound, ``withinBudget,
      ``admits, ``record, ``FieldSequence.total] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let cases ← IO.FS.readBinFile "sequences.bin"
  let mut out := ByteArray.empty
  let mut pos := 0
  while pos < cases.size do
    if pos + 5 > cases.size then throw (IO.userError "incomplete frame case")
    let depth := cases[pos]!.toNat
    let mut size := 0
    for i in [:4] do size := size * 256 + cases[pos+1+i]!.toNat
    pos := pos + 5
    if pos + size > cases.size then throw (IO.userError "truncated frame case")
    let data := cases.extract pos (pos + size)
    let some result := record out depth ⟨data.size, fun i => (data.get i.val i.isLt).toFin⟩
      | throw (IO.userError "inconsistent frame threshold")
    out := result
    pos := pos + size
  (← IO.getStdout).write out
