import Arithmetic
import ArithmeticModels
import ProofData

namespace ProofReplay
open Lean ProofData Elab Command

/-- Local goals in fixed order. The packet cannot choose names, types or policy. -/
def goals : Array (Name × Expr) := #[
  (`Replay.credit, mkApp3 (mkConst ``M0.Claims) (mkConst ``Fixtures.creditModel)
    (mkConst ``Fixtures.credit) (mkConst ``Fixtures.creditCases)),
  (`Replay.remaining, mkApp3 (mkConst ``M0.Claims) (mkConst ``Fixtures.remainingModel)
    (mkConst ``Fixtures.remaining) (mkConst ``Fixtures.remainingCases)),
  (`Replay.refutation, mkApp (mkConst ``Not) (mkApp (mkConst ``M0.Safe) (mkConst ``Fixtures.badGuard)))]

private def decodeLevel (n : Nat) : Except String Level :=
  if n ≤ 16 then .ok (Level.ofNat n) else .error "universe limit"

def decode (nodes : Array Node) : Except String Expr := do
  if nodes.isEmpty || nodes.size > 32768 then throw "proof size"
  let mut terms : Array Expr := #[]
  for node in nodes do
    let prior := terms
    let ref (i : Nat) : Except String Expr :=
      match prior[i]? with
      | some e => .ok e
      | none => .error "invalid reference"
    let e ← match node with
      | .bound i => do pure (mkBVar i)
      | .sort u => do pure (mkSort (← decodeLevel u))
      | .const n us => do pure (mkConst n (← us.mapM decodeLevel))
      | .app f x => do pure (mkApp (← ref f) (← ref x))
      | .lam t b => do pure (mkLambda `x .default (← ref t) (← ref b))
      | .forallE t b => do pure (mkForall `x .default (← ref t) (← ref b))
      | .letE t v b => do pure (mkLet `x (← ref t) (← ref v) (← ref b))
      | .nat n => do pure (mkRawNatLit n)
      | .proj name i x => do pure (mkProj name i (← ref x))
    terms := terms.push e
  let some value := terms.back? | throw "empty proof"
  if value.hasLooseBVars then throw "open proof"
  return value

/-- Each term is checked against the same clean environment. Never persist
    the submitted declaration or use it as a premise for the next root. -/
def checkOne (name : Name) (type value : Expr) : CommandElabM (Except String (Array Name)) := do
  let base ← getEnv
  let decl := Declaration.thmDecl { name, type, levelParams := [], value }
  match base.addDeclCore 20000000 2048 decl none with
  | .error ex =>
    let msg ← (ex.toMessageData {} |>.toString)
    return .error s!"kernel: {msg}"
  | .ok checked =>
    try
      setEnv checked
      let axioms ← Lean.collectAxioms name
      for ax in axioms do
        if ax != ``propext then return .error s!"forbidden axiom {ax}"
      return .ok axioms
    finally
      setEnv base

def check (scope : String) (text : String) : CommandElabM (Except String (Array String)) := do
  if scope != "M0" then return .error "unsupported scope"
  let .ok packet := Json.parse text >>= (fromJson? (α := Packet)) | return .error "malformed packet"
  if packet.format != version || (toJson packet).compress != text then return .error "unexpected encoding"
  if packet.terms.size != goals.size then return .error "wrong root count"
  let mut report := #[]
  for (name, type) in goals, term in packet.terms do
    let .ok proof := decode term | return .error "invalid proof graph"
    match ← checkOne name type proof with
    | .error reason => return .error s!"{name}: {reason}"
    | .ok axs => report := report.push s!"{name} {axs}"
  return .ok report

run_cmd do
  if (← getEnv).contains `Fixtures.creditClaims then throwError "producer visible"
  let text ← IO.FS.readFile "proofs.json"
  match ← check "M0" text with
  | .error reason => throwError "{reason}"
  | .ok report => IO.println s!"M0 kernel replay: {report}"

end ProofReplay
