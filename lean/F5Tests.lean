import F5
import Lean

namespace F5.Tests
set_option maxRecDepth 4096

-- A complete frame with a forward jump over a trap and two packed operands.
private def sample : Bytes :=
  [70,52,1,4,0, 6,241,1,0, 4,0,0,0, 0,15,255,0, 8,15,0,0]

example : decode sample = some [.ble 1 15 1, .trap .overflow, .imm 15 255, .ret 15] := rfl
example : execute sample 254 2 = some (.ok 255) := rfl
example : execute [70,52,1,4,0, 3,16,0,0, 5,0,0,0, 7,0,0,0, 8,0,0,0] 2 3 =
    some (.error .underflow) := rfl
example : execute [70,52,1,4,0, 1,2,0,0, 2,18,0,0, 4,0,0,0, 8,2,0,0] 255 1 =
    some (.error .overflow) := rfl
example : join 253 255 = 65533 := rfl
example : legal 65535 (.jump 65533) = true := rfl
example : legal 65535 (.jump 65534) = false := rfl

example : encode [] = none := rfl
example : encode [.ret 0, .ret 1] = none := rfl
example : encode [.jump 1, .ret 1] = none := rfl
example : encode [.imm 0 0] = none := rfl

example : decode [70,52,1,0,0] = none := rfl
example : decode [70,52,1,1] = none := rfl
example : decode [70,52,1,1,0, 8,0,0] = none := rfl
example : decode [70,52,1,1,0, 8,0,0,0, 0] = none := rfl
example : decode [70,52,1,1,0, 8,0,0,0, 8,0,0,0] = none := rfl
example : decode [70,52,1,2,0, 8,0,0,0] = none := rfl
example : decode [70,52,1,0,1, 8,0,0,0] = none := rfl
example : decode [70,53,1,1,0, 8,0,0,0] = none := rfl
example : decode [70,52,2,1,0, 8,0,0,0] = none := rfl
example : decode [70,52,1,1,0, 8,16,0,0] = none := rfl
example : decode [70,52,1,2,0, 0,0,0,1, 8,0,0,0] = none := rfl
example : decode [70,52,1,2,0, 4,1,0,0, 8,0,0,0] = none := rfl
example : decode [70,52,1,2,0, 6,0,1,0, 8,0,0,0] = none := rfl
-- Even unreachable instructions must be valid.
example : decode [70,52,1,3,0, 7,0,1,0, 9,0,0,0, 8,0,0,0] = none := rfl
example : decode [70,52,1,3,0, 7,0,1,0, 8,0,0,0, 8,0,0,0] = none := rfl
example : decode [70,52,1,3,0, 7,0,1,0, 7,0,1,0, 8,0,0,0] = none := rfl

-- A runtime boundary check. The round-trip theorem covers all encodable images.
run_cmd do
  let code := F4.Instr.jump 65533 :: List.replicate 65533 (F4.Instr.imm 0 0) ++ [.ret 0]
  let some data := encode code | throwError "maximum F5 frame rejected"
  unless data.length == 262145 do throwError "incorrect F5 frame length"
  let some (.ok value) := execute data 254 2 | throwError "maximum F5 frame did not return"
  unless value == 254 do throwError "incorrect F5 jump target"
  unless (encode (.jump 0 :: code)).isNone do throwError "overlong F5 frame accepted"

end F5.Tests
