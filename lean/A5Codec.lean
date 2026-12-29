import F3Artifact
import Lean.Data.Json

namespace A5
open Lean

def readRows (data : String) : Except String Program := do
  let rows ← (← Json.parse data).getArr?
  rows.toList.mapM fun row => do
    let [.str name, sig, ops] := (← row.getArr?).toList | throw "invalid A5 row"
    return (name, ← fromJson? sig, ← fromJson? ops)

def encodeImage (rows : Program) : String :=
  let entries := rows.map fun (name, sig, ops) => Json.arr #[.str name, toJson sig, toJson ops]
  "F3/v1\n" ++ (Json.arr entries.toArray).compress ++ "\n"

def readImage (data : String) : Except String Program := do
  let rows ← readRows (data.drop 6).toString
  if encodeImage rows != data then throw "noncanonical F3 image"
  return rows

end A5
