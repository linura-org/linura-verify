import F4
import F1Artifact

namespace F4
open M0

def lower (block : F1.Block 2) : Option Image :=
  if required block ≤ 16 then some (assemble block) else none

private def rn (r : Reg) := " " ++ F1.slotText r.val

def line : Instr → String
  | .imm d v => "imm" ++ rn d ++ " " ++ R0.decimal v
  | .mov d s => "mov" ++ rn d ++ rn s
  | .add d s => "add" ++ rn d ++ rn s
  | .sub d s => "sub" ++ rn d ++ rn s
  | .trap .overflow => "trap.overflow"
  | .trap .underflow => "trap.underflow"
  | .ble a b off => "ble" ++ rn a ++ rn b ++ " " ++ F1.slotText off
  | .jump off => "jump " ++ F1.slotText off
  | .ret r => "ret" ++ rn r

def render (image : Image) : String :=
  image.foldl (fun text op => text ++ line op ++ "\n") "F4/v1\n"

def artifact (block : F1.Block 2) := render (assemble block)

structure Certified (text stack image : String) (f : R0.Function) (spec : Nat → Nat → Nat) : Prop where
  prior : F1.Certified text stack f spec (F1.compile f)
  linked : ∃ code, lower (F1.compile f) = some code ∧ render code = image ∧
    Preserves (F1.compile f) code ∧ R0.Behavior (Executes code) spec

theorem certify (text stack image : String) (f : R0.Function) (spec : Nat → Nat → Nat)
    (source : R0.Guarantee text f spec) (before : F1.artifact (F1.compile f) = stack)
    (fit : decide (required (F1.compile f) ≤ 16) = true)
    (after : artifact (F1.compile f) = image) : Certified text stack image f spec := by
  have prior := F1.certify text stack f spec _ source before (F1.preserves f)
  have size := of_decide_eq_true fit
  have bridge := preserves _ size
  exact ⟨prior, _, ite_eq_left size, after, bridge, F1.transfer prior.2.2.2 bridge⟩

def hoisted := [.mov 15 0, .add 15 1, .trap .overflow] ++ assemble (F1.compile Sources.credit)

def Witness : Prop :=
  F1.run (F1.compile Sources.credit) 254 2 = .ok 255 ∧
  execute hoisted 254 2 = some (.error .overflow) ∧ ¬ Preserves (F1.compile Sources.credit) hoisted

theorem refuteHoist : Witness := by
  refine ⟨rfl, rfl, ?_⟩
  intro valid
  have wrong := ((valid 254 2 (.error .overflow) []).mp ⟨rfl, rfl⟩).1
  change (Except.ok 255 : Outcome) = .error .overflow at wrong
  cases wrong

end F4
