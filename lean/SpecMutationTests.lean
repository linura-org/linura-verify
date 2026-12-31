import SpecMutations
import Lean

open Lean LengthField SpecMutations

run_cmd do
  for name in [``creditBaseline, ``swapEquivalent, ``constantSurvives, ``constantDetected,
      ``restored, ``parserBaseline, ``failureSurvives, ``failureDetected, ``reachableSuccess,
      ``wellFormedWitness] do
    for ax in (← Lean.collectAxioms name) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {name}"

-- LengthFieldTests has already checked each complete parser response.
def main : IO Unit := do
  let mut out := ByteArray.empty
  for a in [:256] do
    for b in [:256] do
      out := out.push (UInt8.ofNat (Fixtures.credit a b))
      out := out.push (UInt8.ofNat (Fixtures.credit b a))
  (← IO.getStdout).write out
