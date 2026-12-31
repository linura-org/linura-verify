import F6Bridge
import Init.Data.List.FinRange
open F6

example : leaf .wrap = F1.wrapping := rfl
example : decode [0xc3, 0xc3] = none := rfl
example : decode [0x40, 0x88] = none := rfl
example : decode [0x00, 0xc8] = none := rfl
example : decode [0xb3, 0, 0xc3] = some [.clearSaved] := rfl
example : observe (run (sample 255 1) (code .add .clearScratch)) = some (.error .overflow) := rfl
example : observe (run (sample 0 1) (code .sub .clearScratch)) = some (.error .underflow) := rfl
example : observe (run (sample 255 1) (code .wrap .clearScratch)) = some (.ok 0) := rfl

def main : IO Unit := do
  let domain := List.finRange 256
  let mut result := ByteArray.empty
  for name in ["add", "sub", "wrap"] do
    let data ← IO.FS.readBinFile (name ++ ".x64")
    if data.size > 32 then throw (IO.userError "oversize F6 image")
    let some ops := decode (data.data.toList.map UInt8.toFin) | throw (IO.userError "invalid F6 image")
    for x in domain do
      for y in domain do
        let t := run (sample x y) ops
        if t.rsp != 4104 || t.rip != 8192 then throw (IO.userError "bad return")
        for v in [t.al, t.dl, t.saved.bl] do result := result.push (UInt8.ofNat v.val)
  (← IO.getStdout).write result
