import ArithmeticProofs
import A1Proofs
import ProofWriter

open Lean ProofData

run_cmd do
  let env ← getEnv
  let roots := A1.entries.toArray.map fun e => Name.str `Fixtures (e.unit.name ++ "Claims")
  let terms ← IO.ofExcept (roots.mapM (ProofExport.exportTerm env))
  IO.FS.writeFile "proofs.json" (toJson terms).compress
