import A7Cases
import Lean

open A7

run_cmd do
  for root in [``certify, ``drains, ``fills, ``stopsDecreasing, ``wrongExit, ``brokenInvariant,
      ``wrongStart, ``updateFault, ``guardFault] do
    for ax in (← Lean.collectAxioms root) do
      if ax != ``propext then throwError "disallowed axiom {ax} in {root}"

/-- Include states outside the declared precondition as differential tests only. -/
def main : IO Unit := do
  let mut output := ByteArray.empty
  for l in [drain 7, fill 240, drain 13, fill 255] do
    for i in [:256] do
      let .ok v := A5.checked 2 i | throw (IO.userError "byte")
      for tick in [source l, lowered l] do
        let some (.ok y) := execute tick 255 v | throw (IO.userError "unfinished loop")
        output := output.push (UInt8.ofNat y.val.toNat)
  (← IO.getStdout).write output
