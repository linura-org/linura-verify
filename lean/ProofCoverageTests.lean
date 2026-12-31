import ProofReplay

/- Q03. Check the same declaration name three times in fresh environments.
   An occurrence of the required result in a hypothesis is not evidence for it. -/
namespace ProofCoverageTests
open Lean ProofReplay Elab Command

run_cmd do
  let packet ← IO.ofExcept (parsePacket (← IO.FS.readFile "proofs.json"))
  for i in [:2] do
    let (name, claims) := goals[i]!
    let args := claims.getAppArgs
    let expected := mkApp2 (mkConst ``M0.Correct) args[0]! args[1]!
    let conditional := mkForall `result .default expected (mkConst ``True)
    let weaker := mkLambda `result .default expected (mkConst ``True.intro)
    let .ok _ ← checkOne name conditional weaker
      | throwError "ill-typed hypothesis control"
    let .error "kernel rejected proof" ← checkOne name expected weaker
      | throwError "hypothesis discharged the required conclusion"
    let proof ← IO.ofExcept (decode packet.terms[i]!)
    let original := mkAppN (mkConst ``M0.Claims.functional) (args.push proof)
    let .ok _ ← checkOne name expected original
      | throwError "missing checked functional projection"

end ProofCoverageTests
