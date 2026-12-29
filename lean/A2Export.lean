import A2Proofs
import ProofWriter

open Lean

run_cmd do
  let term ← IO.ofExcept (ProofExport.exportTerm (← getEnv) ``A2.strictClaims)
  IO.FS.writeFile "proofs.json" (toJson term).compress
