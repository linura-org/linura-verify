import F4Artifact

namespace F4.Tests
open M0

private def nested : Nat → Expr 2
  | 0 => .slot 0
  | d+1 => .add (.slot 1) (nested d)

private def block (depth : Nat) : F1.Block 2 := .ret (F1.emit (nested depth) 0)

example : required (block 13) = 16 := rfl
example : lower (block 13) = some (assemble (block 13)) := rfl
example : required (block 14) = 17 := rfl
example : lower (block 14) = none := rfl
example : execute (assemble (block 13)) 1 1 = some (.ok 14) := rfl

-- At (254,255) both computations could fault. The initializer wins.
def ordered : F1.Block 2 :=
  .store (.seq (.load 0) (.seq (.load 1) (.op .sub)))
    (.ret (.seq (.load 0) (.seq (.load 1) (.op .add))))

example : execute (assemble ordered) 254 255 = some (.error .underflow) := rfl
example : execute (assemble ordered) 255 254 = some (.error .overflow) := rfl
example : execute (assemble F1.wrapping) 254 2 = some (.ok 0) := rfl
example : execute [.jump 1, .ret 0] 1 2 = none := rfl
example : execute [.ble 0 1 1, .ret 0, .ret 1] 3 4 = some (.ok 4) := rfl

end F4.Tests
