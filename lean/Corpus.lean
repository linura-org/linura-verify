import Arithmetic
import ModelFixtures

private def compareModel (name : String) (model : M0.Program) (x y : M0.Byte)
    (expected : Nat) : IO UInt8 := do
  match M0.run model x y with
  | .error fault => throw (IO.userError s!"{name}({x.val}, {y.val}) failed: {repr fault}")
  | .ok value =>
    if value.val != expected then
      throw (IO.userError s!"{name}({x.val}, {y.val}) returned {value.val}, expected {expected}")
    return UInt8.ofNat value.val

def main : IO Unit := do
  let text ← IO.FS.readFile "../contracts/arithmetic-v1.json"
  let (credit, remaining) ← IO.ofExcept (ModelFixtures.load text)
  let mut bytes := ByteArray.empty
  for a in [:256] do
    for b in [:256] do
      if ha : a < 256 then
        if hb : b < 256 then
          let x : M0.Byte := ⟨a, ha⟩
          let y : M0.Byte := ⟨b, hb⟩
          let sum ← compareModel "credit" credit x y (Fixtures.credit a b)
          let difference ← compareModel "remaining" remaining x y (Fixtures.remaining a b)
          bytes := bytes.push sum
          bytes := bytes.push difference
  let output ← IO.getStdout
  output.write bytes
  output.flush
