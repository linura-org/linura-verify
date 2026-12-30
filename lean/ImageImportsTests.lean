import ImageImports

open Lean Admission

private structure Example where
  caseId : Nat
  raw : String
  model : String
  deriving FromJson

def main : IO Unit := do
  let input ← IO.FS.readFile "images.json"
  let examples ← IO.ofExcept (Json.parse input >>= (fromJson? (α := Array Example)))
  for item in examples do
    let bytes := item.raw.toList.map Char.toNat
    if bytes.any (· > 255) then throw (IO.userError "non-byte in transport")
    let result := ImageImports.decodeImage (Reference.ascii item.model) bytes.toArray
    IO.println (Json.mkObj [("caseId", toJson item.caseId), ("imports", toJson result)]).compress
