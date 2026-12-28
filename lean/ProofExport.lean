import ArithmeticProofs
import ProofData

/- Producer only. Inline local lemmas so no producer module is imported
   during replay. Ignore source positions and non-semantic binder names. -/
namespace ProofExport
open Lean ProofData

structure Graph where
  nodes : Array Node := #[]
  index : Std.HashMap Expr Nat := {}

private def level (u : Level) : Except String Nat :=
  match u.toNat with
  | some n => .ok n
  | none => .error "expected a closed universe"

private partial def emit (env : Environment) (owner : ModuleIdx) (e : Expr) :
    StateT Graph (Except String) Nat := do
  if let some i := (← get).index[e]? then return i
  let child := emit env owner
  let node ← match e with
    | .bvar i => do pure (.bound i : Node)
    | .sort u => do pure (.sort (← ofExcept (level u)))
    | .const n us => do
      if env.getModuleIdxFor? n == some owner then
        let some (.thmInfo info) := env.find? n | throw s!"unsupported local dependency {n}"
        unless us.isEmpty do throw s!"polymorphic helper {n}"
        return ← child info.value
      unless n.toString.toName == n do throw s!"unsupported name {n}"
      pure (.const n (← ofExcept (us.mapM level)))
    | .app f x => do pure (.app (← child f) (← child x))
    | .lam _ t b _ => do pure (.lam (← child t) (← child b))
    | .forallE _ t b _ => do pure (.forallE (← child t) (← child b))
    | .letE _ t v b _ => do pure (.letE (← child t) (← child v) (← child b))
    | .lit (.natVal n) => do pure (.nat n)
    | .proj n i x => do pure (.proj n i (← child x))
    | .mdata _ x => do return ← child x
    | _ => throw "unsupported proof expression"
  let i := (← get).nodes.size
  modify fun g => {nodes := g.nodes.push node, index := g.index.insert e i}
  return i

private def exportTerm (env : Environment) (name : Name) : Except String (Array Node) := do
  let some owner := env.getModuleIdxFor? name | throw s!"missing module for {name}"
  let some (.thmInfo thm) := env.find? name | throw s!"missing theorem {name}"
  let (root, g) ← (emit env owner thm.value).run {}
  unless root + 1 == g.nodes.size do throw "unexpected proof root"
  return g.nodes

run_cmd do
  let env ← getEnv
  let roots := #[``Fixtures.creditClaims, ``Fixtures.remainingClaims, ``Fixtures.badGuard_unsafe]
  let terms ← IO.ofExcept (roots.mapM (exportTerm env))
  let packet : Packet := ⟨version, terms⟩
  IO.FS.writeFile "proofs.json" (toJson packet).compress

end ProofExport
