import FieldDemand

open Lean FieldDemand

def emit (out : ByteArray) (tag value : Nat) : IO ByteArray := do
  if value ≥ 65536 then throw (IO.userError "oversized field demand")
  return ((out.push tag.toUInt8).push value.toUInt8).push (value / 256).toUInt8

def main : IO Unit := do
  let data ← IO.FS.readFile "slice.json"
  let providers ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List SliceProgram.Program)))
  let callers ← IO.FS.readFile "demand.json"
  let layouts ← IO.ofExcept (Json.parse callers >>= (fromJson? (α := List Layout)))
  let first :: _ := providers | throw (IO.userError "missing field decoder")
  let caller :: _ := layouts | throw (IO.userError "missing demand caller")
  unless accepts ⟨first, caller⟩ do throw (IO.userError "unsupported field demand")
  let mut out := ByteArray.empty
  for provider in providers do
    for layout in layouts do
      out := out.push (if accepts ⟨provider, layout⟩ then 1 else 0)
  let cases ← IO.FS.readBinFile "fields.bin"
  let mut pos := 0
  while pos < cases.size do
    if pos + 4 > cases.size then throw (IO.userError "incomplete case header")
    let mut size := 0
    for i in [:4] do size := size * 256 + cases[pos+i]!.toNat
    pos := pos + 4
    if pos + size > cases.size then throw (IO.userError "incomplete case")
    let bytes := cases.extract pos (pos + size)
    let s : LengthField.Bytes := ⟨bytes.size, fun i => (bytes.get i.val i.isLt).toFin⟩
    let result := SliceProgram.run s first
    for layout in layouts do
      match poll layout s result with
      | none => throw (IO.userError "missing demand result")
      | some .rejected => out ← emit out 1 0
      | some (.more n) => out ← emit out 0 n
      | some (.ready n) => out ← emit out 2 n
    pos := pos + size
  (← IO.getStdout).write out
