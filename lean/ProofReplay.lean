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

/-- Child references point backwards. If every node except the final root
    is referenced, no detached subgraph can escape checking. -/
private def checkGraph (nodes : Array Node) : Except String Unit := do
  if nodes.isEmpty || nodes.size > 32768 then throw "proof size"
  let mut depths : Array Nat := #[]
  let mut used : Std.HashSet Nat := {}
  for node in nodes do
    let refs := match node with
      | .app a b | .lam a b | .forallE a b => [a, b]
      | .letE t v b => [t, v, b]
      | .proj _ _ x => [x]
      | .bound _ | .sort _ | .const .. | .nat _ => []
    let mut depth := 1
    for i in refs do
      let some d := depths[i]? | throw "invalid reference"
      used := used.insert i
      depth := max depth (d + 1)
    if depth > 512 then throw "proof depth"
    depths := depths.push depth
  if used.size + 1 != nodes.size then throw "unused proof node"

def decode (nodes : Array Node) : Except String Expr := do
  checkGraph nodes
  let mut terms : Array Expr := #[]
  for node in nodes do
    let prior := terms
    let ref (i : Nat) : Except String Expr :=
      match prior[i]? with
      | some e => .ok e
      | none => .error "invalid reference"
    let e ← match node with
      | .bound i => do
        if i ≥ 512 then throw "binder index"
        pure (mkBVar i)
      | .sort u => do pure (mkSort (← decodeLevel u))
      | .const n us => do
        if us.length > 16 then throw "universe arguments"
        pure (mkConst n (← us.mapM decodeLevel))
      | .app f x => do pure (mkApp (← ref f) (← ref x))
      | .lam t b => do pure (mkLambda `x .default (← ref t) (← ref b))
      | .forallE t b => do pure (mkForall `x .default (← ref t) (← ref b))
      | .letE t v b => do pure (mkLet `x (← ref t) (← ref v) (← ref b))
      | .nat n => do pure (mkRawNatLit n)
      | .proj name i x => do
        if i ≥ 32768 then throw "projection index"
        pure (mkProj name i (← ref x))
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
  | .error _ => return .error "kernel rejected proof"
  | .ok checked =>
    try
      setEnv checked
      let axioms ← Lean.collectAxioms name
      for ax in axioms do
        if ax != ``propext then return .error s!"forbidden axiom {ax}"
      return .ok axioms
    finally
      setEnv base

/-- Both consumers use exactly the same framing, canonical form and root count. -/
def parsePacket (text : String) : Except String Packet := do
  if text.utf8ByteSize > 1048576 then throw "packet too large"
  let .ok packet := Json.parse text >>= (fromJson? (α := Packet)) | throw "malformed packet"
  if packet.format != version || (toJson packet).compress != text then throw "unexpected encoding"
  if goals.isEmpty || packet.terms.size != goals.size then throw "wrong root count"
  return packet

private def checkRoots (packet : Packet) : CommandElabM (Except String (Array Json)) := do
  let mut report := #[]
  for (name, type) in goals, term in packet.terms do
    match decode term with
    | .error reason => return .error s!"{name}: {reason}"
    | .ok proof =>
      match ← checkOne name type proof with
      | .error reason => return .error s!"{name}: {reason}"
      | .ok axs =>
        -- Each Claims record entails Safe for its own first argument.
        let negative := type.isAppOfArity ``Not 1
        let claim := if negative then type.getAppArgs[0]! else type
        unless (if negative then claim.isAppOfArity ``M0.Safe 1 else claim.isAppOfArity ``M0.Claims 3) do
          return .error "unknown statement"
        let some model := claim.getAppArgs[0]!.constName? | return .error "unknown model"
        report := report.push (Json.mkObj [
          ("root", toJson name.toString), ("model", toJson model.toString),
          ("safe", toJson (!negative)), ("axioms", toJson (axs.map Name.toString))])
  return .ok report

def check (scope : String) (text : String) : CommandElabM (Except String (Array Json)) := do
  if scope != "M0" then return .error "unsupported scope"
  match parsePacket text with
  | .error reason => return .error reason
  | .ok packet => checkRoots packet

end ProofReplay
