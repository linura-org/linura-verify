import D2

namespace D2.Tests
open A5 F3

private def one : Value 2 := ⟨1, by decide⟩
private def top : Value 2 := ⟨255, by decide⟩

-- Each caller keeps a pending addend while its argument moves to the callee.
private def nested : Nat → Block [2] 2
  | 0 => .seq (.load .here) (.seq (.push one) (.op .add))
  | n + 1 => .seq (.push one) (.seq (.load .here) (.seq .empty
      (.seq .pair (.seq (.invoke n (nested n)) (.op .add)))))

private def observed (m : Metric) (code : Block [2] 2) (arg : Value 2) :=
  (trace m code (arg, ()) ()).1.foldl max 0

example : peak .operands (nested 5) = 7 := rfl
example : peak .frames (nested 5) = 12 := rfl
section
-- Reduction of these concrete trace lists runs only in the test module.
set_option maxRecDepth 4096
example : observed .operands (nested 5) one = 7 := rfl
example : observed .frames (nested 5) one = 12 := rfl
example : observed .operands (nested 5) top = 7 := rfl
example : observed .frames (nested 5) top = 12 := rfl
end
example : (trace .frames (nested 5) (top, ()) ()).2 = .error .overflow := rfl

-- A callee and its local are released before the second call. The first
-- result stays on the operand stack and does not become a frame slot.
private def child : Block [] 2 := .seq (.push one) (.store (.load .here))
private def twice : Block [] 2 := .seq .empty (.seq (.invoke 0 child)
  (.seq .empty (.seq (.invoke 0 child) (.op .add))))

example : D1.ceiling .frames twice = 4 := rfl
example : peak .frames twice = 3 := rfl
example : peak .operands twice = 2 := rfl
example : (trace .frames twice () ()).1.foldl max 0 = 3 := by decide
example : (trace .operands twice () ()).1.foldl max 0 = 2 := by decide

private def guarded (flag : Value 1) : Block [2] 2 :=
  .seq (.push flag) (.branch (nested 5) (.push one))

example : observed .frames (guarded ⟨0, by decide⟩) top = 2 := by decide
example : observed .operands (guarded ⟨0, by decide⟩) top = 1 := by decide
example : peak .frames (guarded ⟨0, by decide⟩) = 12 := rfl

-- Failure of the initializer prevents both the store and the nested calls.
private def early : Block [] 2 := .seq (.push top) (.seq (.push one)
  (.seq (.op .add) (.store (nested 5))))

example : (trace .frames early () ()).1.foldl max 0 = 1 := by decide
example : (trace .operands early () ()).1.foldl max 0 = 2 := by decide
example : (trace .frames early () ()).2 = .error .overflow := rfl
example : peak .frames early = 12 := rfl

end D2.Tests
