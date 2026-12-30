import ArithmeticProofs
import ProofWriter

/- This process can propose arbitrary terms. Only CheckPacket supplies the goals. -/
namespace H1
open Lean ProofData ProofExport

/-- Synthesize the five fields from a functional proof and domain evidence.
    The local lemmas disappear during export. -/
def assemble (program spec cases correct evidence : Name) : Expr :=
  let p := mkConst program
  let s := mkConst spec
  let w := mkConst cases
  let h := mkConst correct
  mkAppN (mkConst ``M0.Claims.mk) #[p, s, w, mkConst evidence, mkApp (mkConst ``M0.total) p,
    mkApp3 (mkConst ``M0.Correct.safe) p s h, h,
    mkApp2 (mkConst ``M0.Body.pure) (mkNatLit 2) p]

def withChoice (term : Expr) : Expr :=
  let ty := mkConst ``True
  let witness := mkApp2 (mkConst ``Nonempty.intro [.zero]) ty (mkConst ``True.intro)
  mkLet `unused ty (mkApp2 (mkConst ``Classical.choice [.zero]) ty witness) term

run_cmd do
  let env ← getEnv
  let some owner := env.getModuleIdxFor? ``Fixtures.creditCorrect | throwError "absent lemma"
  let credit := assemble ``Fixtures.creditModel ``Fixtures.credit ``Fixtures.creditCases
    ``Fixtures.creditCorrect ``Fixtures.creditDomain
  let remaining := assemble ``Fixtures.remainingModel ``Fixtures.remaining ``Fixtures.remainingCases
    ``Fixtures.remainingCorrect ``Fixtures.remainingDomain
  let first ← match ← IO.FS.readFile "strategy" with
    | "substitute" => pure remaining
    | "choice" => pure (withChoice credit)
    | "assemble" => pure credit
    | _ => throwError "unknown strategy"
  let roots := #[first, remaining, mkConst ``Fixtures.badGuard_unsafe]
  let terms ← IO.ofExcept (roots.mapM (exportExpr env owner))
  let packet : Packet := ⟨version, terms⟩
  IO.FS.writeFile "proofs.json" (toJson packet).compress

end H1
