import Lean

/- Restricted proposal only. The driver supplies the previous hint and,
   on retry, the failing transition. No proof environment is imported. -/
namespace H2Export
open Lean

def refineHint (hint : List Nat) : Option (List Nat) := do
  match hint with
  | [stride, divisor] => return [stride, divisor]
  | [stride, divisor, x, y] =>
    guard (x < y && y ≤ 240 && x % stride == 0)
    if y % stride != 0 then
      -- The next state must be in the new congruence class.
      return [Nat.gcd stride y, divisor]
    guard ((240 - y) / divisor ≥ (240 - x) / divisor)
    -- Reduce the divisor until this transition makes strict progress.
    return [stride, Nat.gcd divisor (y - x)]
  | _ => none

run_cmd do
  let .ok hint := Json.parse (← IO.FS.readFile "hint.json") >>= (fromJson? (α := List Nat))
    | throwError "bad feedback"
  let some answer := refineHint hint | throwError "no applicable refinement"
  IO.FS.writeFile "proofs.json" ((toJson answer).compress ++ "\n")

end H2Export
