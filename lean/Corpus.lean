import Arithmetic

def main : IO Unit := do
  let mut bytes := ByteArray.empty
  for a in [:256] do
    for b in [:256] do
      let sum := Fixtures.credit a b
      let difference := Fixtures.remaining a b
      if sum > 255 || difference > 255 then
        throw (IO.userError "fixture result outside byte range")
      bytes := bytes.push (UInt8.ofNat sum)
      bytes := bytes.push (UInt8.ofNat difference)
  let output ← IO.getStdout
  output.write bytes
  output.flush
