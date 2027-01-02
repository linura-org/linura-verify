import FrameLimit
import Lean.Elab.Command
import Lean.Util.CollectAxioms

open Lean SequenceFrames FrameLimit

private def bytes (data : Array (Fin 256)) : LengthField.Bytes := ⟨data.size, fun i => data[i]⟩

example : (first 2 0 (FieldSequence.parse 2 (bytes #[0,0,4,0,2,0,254,255])).fields).map
    FieldSequence.Field.offset = some 0 := rfl
example : (first 2 1 (FieldSequence.parse 2 (bytes #[0,0,4,0,2,0,254,255])).fields).map
    FieldSequence.Field.offset = some 4 := rfl
example : first 2 2 (FieldSequence.parse 2 (bytes #[0,0,4,0,2,0,254,255])).fields = none := rfl

private def put (out : ByteArray) (value : Nat) : Nat → ByteArray
  | 0 => out
  | width+1 => put (out.push value.toUInt8) (value / 256) width

private def casesUpTo (out : ByteArray) (p : Projection) (depth capacity : Nat)
    (fields : List FieldSequence.Field) : Nat → Option ByteArray
  | 0 => some out
  | slots+1 => do
    let result ← casesUpTo out p depth capacity fields slots
    match block p depth slots fields with
    | none =>
      if accepts p && slots != capacity then none else some (result.push 0)
    | some point =>
      if point.required > 255 || point.depth > 255 || point.offset >= 2^32 then none
      else if accepts p && (point.required != slots + 1 || point.depth == 0) then none
      else some (put (((result.push 1).push point.depth.toUInt8).push point.required.toUInt8) point.offset 4)

private def record (out : ByteArray) (p : Projection) (depth : Nat) (s : LengthField.Bytes) :
    Option ByteArray :=
  let fields := (FieldSequence.parse depth s).fields
  let capacity := peak depth fields
  casesUpTo out p depth capacity fields (capacity+1)

run_cmd do
  for root in [``FrameLimit.first, ``fits, ``earliest, ``FrameLimit.append, ``saved,
      ``nextSlot, ``allows, ``location, ``projection, ``record] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let cases ← IO.FS.readBinFile "sequences.bin"
  let mut out := ByteArray.empty
  let table ← IO.FS.readFile "guards.json"
  let guards ← IO.ofExcept (Json.parse table >>= (fromJson? (α := List (List Bool))))
  for row in guards do
    let [a,b,c,d] := row | throw (IO.userError "invalid guard projection")
    let p : Projection := ⟨a,b,c,d⟩
    out := out.push (if accepts p then 1 else 0)
    let mut pos := 0
    while pos < cases.size do
      if pos + 5 > cases.size then throw (IO.userError "incomplete frame case")
      let depth := cases[pos]!.toNat
      let mut size := 0
      for i in [:4] do size := size * 256 + cases[pos+1+i]!.toNat
      pos := pos + 5
      if pos + size > cases.size then throw (IO.userError "truncated frame case")
      let data := cases.extract pos (pos + size)
      let some result := record out p depth ⟨data.size, fun i => (data.get i.val i.isLt).toFin⟩
        | throw (IO.userError "inconsistent frame refusal")
      out := result
      pos := pos + size
  (← IO.getStdout).write out
