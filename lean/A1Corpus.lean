import A1Entries
import Lean.Data.Json
import Init.Data.List.FinRange

open Lean

private def describe (entry : A1.Entry) : Json :=
  let triple (w : M0.Witness) := toJson [w.x.val, w.y.val, w.expected.val]
  Json.mkObj [("name", toJson entry.unit.name), ("source", toJson entry.unit.render),
    ("witnesses", Json.mkObj [("then", triple entry.cases.onTrue), ("else", triple entry.cases.onFalse)])]

def main : IO Unit := do
  let rows := A1.entries.map describe
  let plan := Json.mkObj [("profile", toJson A1.profile), ("entries", toJson rows)]
  IO.FS.writeFile "entries.json" plan.compress
  let mut bytes := ByteArray.empty
  let domain := List.finRange 256
  for e in A1.entries do
    for x in domain do
      for y in domain do
        let .ok v := M0.run e.model x y | throw (IO.userError "A1 model fault")
        let .ok w := e.unit.run x y | throw (IO.userError "A1 source fault")
        unless v == w && v.val == e.spec x.val y.val do
          throw (IO.userError s!"{e.unit.name} disagreement at ({x.val}, {y.val})")
        bytes := bytes.push (UInt8.ofNat v.val)
  (← IO.getStdout).write bytes
