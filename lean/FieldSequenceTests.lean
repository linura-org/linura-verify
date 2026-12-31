import FieldSequence
import Lean.Elab.Command
import Lean.Util.CollectAxioms

open Lean FieldSequence

private def data (xs : Array (Fin 256)) : LengthField.Bytes := ⟨xs.size, fun i => xs[i]⟩

example : (parse 0 (data #[0,0,1,0,9])).cursor = 5 := rfl
example : (parse 1 (data #[0,0,2,0,0,0])).fields =
    [⟨0,0,1⟩, ⟨2,2,1⟩, ⟨4,0,0⟩] := rfl
example : (parse 1 (data #[2,0,1,0,0,0])).fault = some ⟨0, .shortPayload⟩ := rfl
example : (parse 1 (data #[2,0,1,0,0,0])).cursor = 2 := rfl
example : (parse 2 (data #[0,0,4,0,2,0,254,255,1])).cursor = 6 := rfl
example : (parse 2 (data #[0,0,4,0,2,0,254,255,1])).fault = some ⟨0, .overflow⟩ := rfl

-- Skipping a child's one-byte suffix would incorrectly report success.
private def broken : LengthField.Bytes := ⟨5, fun i => if i.val == 0 then 1 else 0⟩
theorem lostChild : (parse 1 broken).fault ≠ none := by
  change some (Fault.mk 0 .shortHeader) ≠ none
  exact nofun

run_cmd do
  for name in [``progress, ``total, ``position, ``subview, ``original, ``lostChild] do
    for ax in (← Lean.collectAxioms name) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {name}"

private def number (out : ByteArray) (n width : Nat) : ByteArray := Id.run do
  let mut result := out
  let mut x := n
  for _ in [:width] do
    result := result.push (UInt8.ofNat x)
    x := x / 256
  return result

private def record (out : ByteArray) (depth : Nat) (s : LengthField.Bytes) : IO ByteArray := do
  let r := parse depth s
  unless r.work ≤ s.size * 8 + 1 do throw (IO.userError "sequence work bound exceeded")
  let mut result := out
  for f in r.fields do
    result := number (number ((result.push 3).push (UInt8.ofNat f.depth)) f.offset 4) f.size 2
  let (tag, level) : UInt8 × Nat := match r.fault with
    | none => (4, 0)
    | some ⟨d,.shortHeader⟩ => (0, d)
    | some ⟨d,.overflow⟩ => (1, d)
    | some ⟨d,.shortPayload⟩ => (2, d)
  return number ((result.push tag).push (UInt8.ofNat level)) r.cursor 4

def main : IO Unit := do
  let cases ← IO.FS.readBinFile "sequences.bin"
  let mut out := ByteArray.empty
  let mut pos := 0
  while pos < cases.size do
    if pos + 5 > cases.size then throw (IO.userError "incomplete sequence case")
    let depth := cases[pos]!.toNat
    let mut size := 0
    for i in [:4] do size := size * 256 + cases[pos+1+i]!.toNat
    pos := pos + 5
    if pos + size > cases.size then throw (IO.userError "truncated sequence case")
    let bytes := cases.extract pos (pos + size)
    out ← record out depth ⟨bytes.size, fun i => (bytes.get i.val i.isLt).toFin⟩
    pos := pos + size
  (← IO.getStdout).write out
