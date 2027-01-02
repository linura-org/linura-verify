import OwnerMove

open Lean OwnerMove

structure Programs where
  owners : List OwnerProgram.Program
  callers : List Caller
  deriving Lean.FromJson

def packed (xs : List Nat) : List Nat := xs.length :: xs.reverse

def states (a b : Nat) (xs ys : List Nat) : List Bool → List Nat
  | [] => []
  | op :: ops =>
    let r := model a b op xs ys
    let tag := match r.outcome with | .empty => 0 | .full => 1 | .moved => 2
    [tag] ++ packed r.source ++ packed r.target ++ [0] ++ states a b r.source r.target ops

def render (a b x y : Nat) (ops : List Bool) : List Nat :=
  let left := (List.range x).reverse.map (· + 1)
  let right := (List.range y).reverse.map (fun i => x + i + 1)
  states a b left right ops ++ (OwnerMove.run a b left right ops).2

example : render 1 1 1 1 [true] = [1,1,1,1,2,0,1,2] := rfl
example : render 1 2 1 1 [true] = [2,0,2,2,1,0,1,2] := rfl
example : render 0 1 0 1 [true,false] = [0,0,1,1,0,1,0,1,1,0,1] := rfl

run_cmd do
  for root in [``render, ``OwnerMove.run] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let data ← IO.FS.readFile "moves.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Programs)))
  let mut out := ByteArray.empty
  for p in trials.owners do
    for caller in trials.callers do
      out := out.push (if OwnerMove.accepts ⟨p,caller⟩ then 1 else 0)
  let cases ← IO.FS.readBinFile "moves.bin"
  let mut pos := 0
  while pos < cases.size do
    if pos + 5 > cases.size then throw (IO.userError "incomplete owner move")
    let a := cases[pos]!.toNat
    let b := cases[pos+1]!.toNat
    let x := cases[pos+2]!.toNat
    let y := cases[pos+3]!.toNat
    let n := cases[pos+4]!.toNat
    pos := pos + 5
    if x > a || y > b || x+y > 255 || pos+n > cases.size then throw (IO.userError "invalid owner counts")
    let mut ops := []
    for i in [:n] do
      let code := cases[pos+i]!
      if code > 1 then throw (IO.userError "invalid owner move")
      ops := (code == 1) :: ops
    for v in render a b x y ops.reverse do
      if v > 255 then throw (IO.userError "invalid owner record")
      out := out.push v.toUInt8
    pos := pos + n
  (← IO.getStdout).write out
