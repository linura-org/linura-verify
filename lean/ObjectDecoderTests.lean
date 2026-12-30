import ObjectDecoder

open Lean Admission

private structure Example where
  caseId : Nat
  kind : String
  raw : String
  model : String
  deriving FromJson

def main : IO Unit := do
  let input ← IO.FS.readFile "decodings.json"
  let examples ← IO.ofExcept (Json.parse input >>= (fromJson? (α := Array Example)))
  for item in examples do
    let bytes := item.raw.toList.map Char.toNat
    if bytes.any (· > 255) then throw (IO.userError "non-byte in transport")
    let result := ObjectDecoder.read (Reference.ascii item.model) (fun _ _ => none) item.kind bytes.toArray
    IO.println (Json.mkObj [("caseId", toJson item.caseId), ("imports", toJson result)]).compress
