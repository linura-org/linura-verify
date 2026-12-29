import A4
import A1Bridge

namespace A4
open Lean Elab Command

/- Reify only typed data through fixed constructors. Rust names become
   string literals. No input chooses a Lean constant or tactic. -/
def bounded (n i : Nat) (h : decide (i < n) = true) : Fin n := ⟨i, of_decide_eq_true h⟩

def fin {n} (i : Fin n) : Expr :=
  let h := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Bool) (mkConst ``Bool.true)
  mkApp3 (mkConst ``bounded) (mkRawNatLit n) (mkRawNatLit i.val) h

def expr {n} : R0.Term n → Expr
  | .literal v => mkApp2 (mkConst ``R0.Term.literal) (mkRawNatLit n) (fin v)
  | .use i => mkApp2 (mkConst ``R0.Term.use) (mkRawNatLit n) (fin i)
  | .plus a b => mkApp3 (mkConst ``R0.Term.plus) (mkRawNatLit n) (expr a) (expr b)
  | .minus a b => mkApp3 (mkConst ``R0.Term.minus) (mkRawNatLit n) (expr a) (expr b)
  | .branch a b t f => mkApp5 (mkConst ``R0.Term.branch) (mkRawNatLit n) (expr a) (expr b) (expr t) (expr f)

def block : {n : Nat} → R0.Block n → Expr
  | n, .tail e => mkApp2 (mkConst ``R0.Block.tail) (mkRawNatLit n) (expr e)
  | n, .localVar name e rest =>
    mkApp4 (mkConst ``R0.Block.localVar) (mkRawNatLit n) (mkStrLit name) (expr e) (block rest)

def pair (n : Nat) (x y : Fin n) : F2.Slots n := (x, y)

def body {m} : {n : Nat} → F2.Body F2.Slots m n → Expr
  | n, .tail i p =>
    mkApp5 (mkConst ``F2.Body.tail) (mkConst ``F2.Slots) (mkRawNatLit m) (mkRawNatLit n) (fin i)
      (mkApp3 (mkConst ``pair) (mkRawNatLit n) (fin p.1) (fin p.2))
  | n, .call i p rest =>
    mkApp (mkApp5 (mkConst ``F2.Body.call) (mkConst ``F2.Slots) (mkRawNatLit m) (mkRawNatLit n) (fin i)
      (mkApp3 (mkConst ``pair) (mkRawNatLit n) (fin p.1) (fin p.2))) (body rest)

def ctor (name : Name) := mkApp2 (mkConst name) (mkConst ``R0.Function) (mkConst ``F2.Slots)

def table : {m : Nat} → F2.Source m → Expr
  | _, .empty => ctor ``F2.Table.empty
  | m + 1, .leaf prior f =>
    let unit := mkApp4 (mkConst ``R0.Function.mk) (mkStrLit f.name) (mkStrLit f.first) (mkStrLit f.second)
      (block f.body)
    mkApp3 (ctor ``F2.Table.leaf) (mkRawNatLit m) (table prior) unit
  | m + 1, .link prior b => mkApp3 (ctor ``F2.Table.link) (mkRawNatLit m) (table prior) (body b)

run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let .ok (names, ⟨m, program⟩) := decode data | throwError "A4 invalid table"
  let bytes := mkStrLit (← A1.readSource "extracted.ir")
  let args := #[mkRawNatLit m, table program, mkStrLit names, bytes]
  let goal := mkAppN (mkConst ``Checked) args
  let binding := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``String) bytes
  let proof := mkApp (mkAppN (mkConst ``check) args) binding
  let used ← match ← ProofReplay.checkOne `Replay.extracted goal proof with
    | .ok axs => pure axs
    | .error reason => throwError "A4 target: {reason}"
  let result := Json.mkObj [("entries", toJson m), ("axioms", toJson (used.map Name.toString))]
  IO.FS.writeFile "inventory.json" result.compress
  IO.FS.writeFile "checked.json" data

end A4
