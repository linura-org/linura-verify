import ArithmeticProofs
import ProofWriter

namespace ProofExport
open Lean ProofData

run_cmd do
  let env ← getEnv
  let roots := #[``Fixtures.creditClaims, ``Fixtures.remainingClaims, ``Fixtures.badGuard_unsafe]
  let terms ← IO.ofExcept (roots.mapM (exportTerm env))
  let packet : Packet := ⟨version, terms⟩
  IO.FS.writeFile "proofs.json" (toJson packet).compress

end ProofExport
