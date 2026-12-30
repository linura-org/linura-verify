import D1

namespace D1.Tests
open A5 F3

private def zero : Value 2 := ⟨0, by decide⟩
private def one : Value 2 := ⟨1, by decide⟩
private def highByte : Value 2 := ⟨255, by decide⟩
private def yes : Value 1 := ⟨1, by decide⟩
private def no : Value 1 := ⟨0, by decide⟩

private def failFirst : Block [] 2 :=
  .seq (.push zero) (.seq (.push one) (.op .sub))

-- A failed initializer never allocates the local or reaches the overflow.
private def unused : Block [] 2 :=
  .seq failFirst (.store (.seq (.push highByte) (.seq (.push one) (.op .add))))

private def guarded (flag : Value 1) : Block [] 2 :=
  .seq (.push flag) (.branch (.seq .empty (.invoke 0 unused)) (.push one))

example : ceiling .work (guarded no) = 11 := rfl
example : ceiling .frames (guarded no) = 2 := rfl
example : meter .work (guarded no) () () = (3, .ok (one, ())) := rfl
example : meter .frames (guarded no) () () = (0, .ok (one, ())) := rfl
example : meter .work (guarded yes) () () = (7, .error .underflow) := rfl
example : meter .frames (guarded yes) () () = (1, .error .underflow) := rfl

-- Even one argument requires a pair, an activation and a fresh callee frame.
private def bump : Block [2] 2 :=
  .seq (.load .here) (.seq (.push one) (.op .add))
private def call : Block [] 2 :=
  .seq (.push highByte) (.seq .empty (.seq .pair (.invoke 0 bump)))

example : meter .work call () () = (7, .error .overflow) := rfl
example : meter .frames call () () = (2, .error .overflow) := rfl
example : ceiling .work call = 7 := rfl
example : ceiling .frames call = 2 := rfl

end D1.Tests
