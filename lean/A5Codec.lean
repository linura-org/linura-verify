import A5
import Lean.Data.Json

namespace A5
open Lean

def readRows (data : String) : Except String Program := do
  let rows ← (← Json.parse data).getArr?
  rows.toList.mapM fun row => do
    let [.str name, sig, ops] := (← row.getArr?).toList | throw "invalid A5 row"
    return (name, ← fromJson? sig, ← fromJson? ops)

end A5
