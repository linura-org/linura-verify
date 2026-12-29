import SourceClaims
import ProofReplay

namespace SourceReplay
open Lean Elab Command

/-- Definitional equality must justify both the exact spelling and the
    lowered tree. The checked input term supplies all five M0 obligations. -/
def checkAndProject (name : Name) (source : String) (unit model spec witnesses : Expr)
    (proof expected : Expr) : CommandElabM (Except String (Array Name × Expr)) := do
  let text := mkStrLit source
  let refl := mkConst ``Eq.refl [Level.succ Level.zero]
  let mapping := mkApp5 (mkConst ``R0.bridge) text unit model
    (mkApp2 refl (mkConst ``String) text) (mkApp2 refl (mkConst ``M0.Program) model)
  let args := #[text, unit, model, spec, witnesses]
  let goal := mkAppN (mkConst ``R0.Verified) args
  -- A model theorem alone cannot supply source progress or preservation.
  let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.noBridge goal proof
    | return .error "model proof was not rejected at source scope"
  let term := mkApp2 (mkAppN (mkConst ``R0.compose) args) mapping proof
  match ← ProofReplay.checkOne name goal term with
  | .error reason => return .error reason
  | .ok axs =>
    -- Reuse the actual term, never a declaration assumed from earlier replay.
    let projected := mkApp (mkAppN (mkConst ``R0.observable) args) term
    match ← ProofReplay.checkOne (.str name "observable") expected projected with
    | .error reason => return .error s!"caller guarantee: {reason}"
    | .ok used =>
      unless used.all (fun ax => axs.contains ax) do
        return .error "caller guarantee added an axiom"
      return .ok (axs, projected)

def composeProof (name : Name) (source : String) (unit model spec witnesses : Expr)
    (proof expected : Expr) : CommandElabM (Except String (Array Name)) := do
  return (← checkAndProject name source unit model spec witnesses proof expected).map Prod.fst

end SourceReplay
