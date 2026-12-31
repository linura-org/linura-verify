import FlowCoverage
import A6Codec
import A7Cases
import Lean

open FlowCoverage Lean

run_cmd do
  for root in [``covers, ``loopCovers, ``redirectedExit, ``A6.inventory] do
    for ax in (← Lean.collectAxioms root) do
      if ax != ``propext then throwError "disallowed axiom {ax} in {root}"

private def tag : Block → Char
  | .init => 'I'
  | .guard => 'G'
  | .finish => 'R'

private def code : Transfer → Char
  | .fault => 'F'
  | .leave => 'E'
  | .back => 'B'

def main : IO Unit := do
  let rows ← IO.ofExcept (A6.readRows (← IO.FS.readFile "expected.json"))
  let some fs := A6.compile [] rows | throw (IO.userError "bad A6 program")
  for f in fs do
    IO.println (f.name ++ " " ++ String.ofList ((shape f.flow).map tag))
  IO.println (String.ofList (loopEdges.map code))
  for l in [A7.drain 7, A7.fill 240, A7.faulty, A7.badGuard] do
    let mut line := ""
    for i in [:256] do
      let .ok x := A5.checked 2 i | throw (IO.userError "bad loop state")
      line := line.push (code (transfer (A7.source l x)))
    IO.println line
