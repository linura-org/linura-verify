import A6
import Lean.Data.Json

namespace A6
open Lean

def readRows (data : String) : Except String Program := do
  let rows ← (← Json.parse data).getArr?
  rows.toList.mapM fun row => do
    let [.str name, sig, steps, tail] := (← row.getArr?).toList | throw "invalid A6 row"
    let instructions ← (← steps.getArr?).toList.mapM fun step => do
      let [t, lhs, rhs] := (← step.getArr?).toList | throw "invalid A6 step"
      return (← fromJson? t, ← fromJson? lhs, ← fromJson? rhs)
    return (name, ← fromJson? sig, instructions, ← fromJson? tail)

end A6
