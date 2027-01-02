import A7Cases
import Lean

open A7

/-- The caller projects three operand choices from the reviewed loop grammar.
    Acceptance requires the original guard, decrement and increment together. -/
structure Shape where
  aboveZero : Bool
  useStride : Bool
  plusOne : Bool
  deriving Lean.FromJson

def Shape.accepts (p : Shape) := p.aboveZero && p.useStride && p.plusOne

def Shape.down (p : Shape) (stride : M0.Byte) : Loop :=
  ⟨.done (F3.binary .gt x (lit (if p.aboveZero then 0 else 1))),
   .early (F3.binary .gt x (lit stride))
     (F3.binary .sub x (lit (if p.useStride then stride else 1))) (.done (lit 0))⟩

def Shape.up (p : Shape) (limit : M0.Byte) : Loop :=
  ⟨.done (F3.binary .gt (lit limit) x),
   .done (F3.binary .add x (lit (if p.plusOne then 1 else 2)))⟩

theorem Shape.projects (p : Shape) (ok : p.accepts = true) (parameter : M0.Byte) :
    p.down parameter = drain parameter ∧ p.up parameter = fill parameter := by
  simp only [Shape.accepts, Bool.and_eq_true] at ok
  rw [Shape.down, Shape.up, ok.1.1, ok.1.2, ok.2]
  exact ⟨rfl, rfl⟩

theorem Shape.certified (p : Shape) (ok : p.accepts = true) :
    Certificate (p.down 7) zero ∧ Certificate (p.up 240) (target 240) := by
  rw [(p.projects ok 7).1, (p.projects ok 240).2]
  exact ⟨drains, fills⟩

run_cmd do
  for root in [``certify, ``drains, ``fills, ``stopsDecreasing, ``wrongExit, ``brokenInvariant,
      ``wrongStart, ``updateFault, ``guardFault, ``Shape.projects, ``Shape.certified] do
    for ax in (← Lean.collectAxioms root) do
      if ax != ``propext then throwError "disallowed axiom {ax} in {root}"

/-- Include states outside the declared precondition as differential tests only. -/
def main : IO Unit := do
  let raw ← IO.FS.readFile "a7-loops.json"
  let trials ← IO.ofExcept (Lean.Json.parse raw >>= (Lean.fromJson? (α := List Shape)))
  let [original, guardEdit, strideEdit, stepEdit] := trials
    | throw (IO.userError "incomplete A7 projection")
  unless original.accepts && !guardEdit.accepts && !strideEdit.accepts && !stepEdit.accepts do
    throw (IO.userError "unexpected A7 projection")
  let mut output := ByteArray.empty
  for l in [original.down 7, original.up 240, original.down 13, original.up 255] do
    for i in [:256] do
      let .ok v := A5.checked 2 i | throw (IO.userError "byte")
      for tick in [source l, lowered l] do
        let some (.ok y) := execute tick 255 v | throw (IO.userError "unfinished loop")
        output := output.push (UInt8.ofNat y.val.toNat)
  (← IO.getStdout).write output
