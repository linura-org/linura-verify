import I7

namespace I7.Tests
open I6

private def slices : Sheet := [((3, 3), none), ((4, 35), none), ((36, 40), none)]

example : valid (3, 40) (0, 255) slices = true := rfl
example : (hits 35 slices).length = 1 := rfl
example : (hits 36 slices).length = 1 := rfl
example : (hits 41 slices).length = 0 := rfl
example : valid (3, 41) (0, 255) slices = false := rfl
example : valid (4, 40) (0, 255) slices = false := rfl
example : valid (3, 40) (0, 256) slices = false := rfl
example : valid (3, 2) (0, 255) [] = false := rfl
example : valid (3, 40) (0, 255) [((3, 34), none), ((36, 40), none)] = false := rfl
example : valid (3, 40) (0, 255) [((3, 34), none), ((34, 40), none)] = false := rfl
example : valid (3, 40) (0, 255) [((3, 35), none), ((36, 40), none)] = false := rfl
example : unary [("echo", [2,3], [[1,0]])] 0 = false := rfl

private def echo : Run
  | [x] => some (.ok x)
  | _ => none

-- Only a real violation in this particular slice can refute the claim.
example : verify echo (0, 31) [((32, 63), some ([32], [0,32]))] = true := rfl
example : verify echo (0, 31) [((32, 63), some ([32], [0,33]))] = false := rfl
example : verify echo (0, 31) [((32, 63), some ([64], [0,64]))] = false := rfl
example : verify echo (0, 31) [((32, 63), none)] = false := rfl
example : verify (fun _ => none) (0, 31) [((32, 63), some ([32], []))] = false := rfl
example : verify echo (0, 31) [((32, 63), some ([32], [0,32])), ((64, 95), none)] = false := rfl

end I7.Tests
