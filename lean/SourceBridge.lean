import SourceClaims
import ProofReplay

namespace SourceReplay
open Lean Elab Command

/-- Definitional equality must justify both the exact spelling and the
    lowered tree. The checked input term supplies all five M0 obligations. -/
def composeProof (name : Name) (source : String) (unit model spec witnesses : Expr)
    (proof : Expr) : CommandElabM (Except String (Array Name)) := do
  let text := mkStrLit source
  let program := model
  let refl := mkConst ``Eq.refl [Level.succ Level.zero]
  let mapping := mkApp5 (mkConst ``R0.bridge) text unit program
    (mkApp2 refl (mkConst ``String) text) (mkApp2 refl (mkConst ``M0.Program) program)
  let args := #[text, unit, program, spec, witnesses]
  let goal := mkAppN (mkConst ``R0.Verified) args
  -- A model theorem alone cannot supply source progress or preservation.
  let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.noBridge goal proof
    | return .error "model proof was not rejected at source scope"
  let term := mkApp2 (mkAppN (mkConst ``R0.compose) args) mapping proof
  ProofReplay.checkOne name goal term

end SourceReplay
