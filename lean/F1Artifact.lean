import F1
import SourceUnits
import Arithmetic

namespace F1
open M0

/-- Slots are natural numbers, including beyond the byte range. Use the
    source decimal renderer for each digit so the kernel can reduce the
    spelling without invoking a runtime number formatter. -/
private def digits : Nat → Nat → String
  | 0, _ => ""
  | fuel + 1, n =>
    let last := R0.decimal ⟨n % 10, Nat.lt_trans (Nat.mod_lt n (by decide : 0 < 10)) (by decide)⟩
    if n < 10 then last else digits fuel (n / 10) ++ last

def slotText (n : Nat) := digits (n + 1) n

/-- Postfix instruction stream. Sequencing is concatenation and nested
    branches have explicit delimiters. Only checked operators are emitted. -/
def Code.render {n} : {i j : Nat} → Code n i j → String
  | _, _, .push v => "push " ++ R0.decimal v ++ "\n"
  | _, _, .load i => "load " ++ slotText i.val ++ "\n"
  | _, _, .op .add => "add.checked\n"
  | _, _, .op .sub => "sub.checked\n"
  | _, _, .op .wrap => "add.wrap\n"
  | _, _, .branch yes no => "if.gt\n" ++ yes.render ++ "else\n" ++ no.render ++ "end\n"
  | _, _, .seq a b => a.render ++ b.render

def Block.render : {n : Nat} → Block n → String
  | _, .ret code => code.render ++ "return\n"
  | _, .store code next => code.render ++ "store\n" ++ next.render

def artifact (target : Block 2) : String := "F1/v1\n" ++ target.render

def Certified (source image : String) (f : R0.Function) (spec : Nat → Nat → Nat)
    (target : Block 2) : Prop :=
  R0.Guarantee source f spec ∧ artifact target = image ∧ Preserves f target ∧
    R0.Behavior (Executes target) spec

theorem certify (source image : String) (f : R0.Function) (spec : Nat → Nat → Nat)
    (target : Block 2) (checked : R0.Guarantee source f spec) (bytes : artifact target = image)
    (bridge : Preserves f target) : Certified source image f spec target :=
  ⟨checked, bytes, bridge, transport f target spec checked.2 bridge⟩

/-- An independently valid target with a different local contract. -/
def wrapping : Block 2 := .ret (.seq (.load 0) (.seq (.load 1) (.op .wrap)))

def wrapSpec (x y : Nat) := (x + y) % 256

theorem wrappingCorrect : R0.Behavior (Executes wrapping) wrapSpec := by
  intro x y
  refine ⟨wrap x y, rfl, ?_⟩
  intro r events
  change ((Except.ok (wrap x y) : Outcome) = r ∧ events = []) ↔ _
  exact and_congr eq_comm Iff.rfl

/-- Moving the sum before the guard faults even when the high arm
    would have returned 255. The new slot holds the speculative result. -/
def hoisted : Block 2 :=
  .store (.seq (.push 255) (.seq (.load 0) (.op .sub)))
    (.store (.seq (.load 0) (.seq (.load 1) (.op .add)))
      (.ret (.seq (.load 1) (.seq (.load 2) (.branch (.push 255) (.load 3))))))

def Counterexample (f : R0.Function) (target : Block 2) (x y : Byte) (r : Outcome) : Prop :=
  Executes target x y r [] ∧ ¬ R0.Executes f x y r [] ∧ ¬ Preserves f target

theorem mismatch (f : R0.Function) (target : Block 2) (x y : Byte) (r : Outcome)
    (actual : run target x y = r) (different : f.run x y ≠ r) :
    Counterexample f target x y r := by
  have obs : Executes target x y r [] := ⟨actual, rfl⟩
  exact ⟨obs, fun h => different h.1, fun h => different ((h x y r []).mp obs).1⟩

def WrapWitness : Prop :=
  R0.Executes Sources.credit 254 2 (.ok 255) [] ∧
  Counterexample Sources.credit wrapping 254 2 (.ok 0)

def HoistWitness : Prop :=
  R0.Executes Sources.credit 254 2 (.ok 255) [] ∧
  Counterexample Sources.credit hoisted 254 2 (.error .overflow)

theorem wrapMismatch : WrapWitness := by
  refine ⟨⟨rfl, rfl⟩, mismatch Sources.credit wrapping 254 2 (.ok 0) rfl ?_⟩
  intro h
  change (Except.ok 255 : Outcome) = .ok 0 at h
  exact (by decide : (255 : Byte) ≠ 0) (Except.ok.inj h)

theorem hoistMismatch : HoistWitness := by
  refine ⟨⟨rfl, rfl⟩, mismatch Sources.credit hoisted 254 2 (.error .overflow) rfl ?_⟩
  intro h
  change (Except.ok 255 : Outcome) = .error .overflow at h
  cases h

end F1
