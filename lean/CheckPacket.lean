import ProofReplay

open Lean ProofReplay

run_cmd do
  for name in [`Fixtures.creditClaims, `Fixtures.remainingClaims, `Fixtures.badGuard_unsafe] do
    if (← getEnv).contains name then throwError "producer visible"
  let text ← IO.FS.readFile "proofs.json"
  match ← check "M0" text with
  | .error reason => throwError "{reason}"
  | .ok report =>
    -- A clean compiler exit alone cannot signal that replay actually ran.
    IO.FS.writeFile "checked.json" text
    IO.FS.writeFile "inventory.json" (toJson report).compress
