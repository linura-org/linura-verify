import A7
namespace A7
open A5

def x : F3.Scalar [2] 2 := F3.read .here

def lit (i : M0.Byte) : F3.Scalar [2] 2 :=
  F3.literal ⟨i.val, Int.natCast_nonneg _,
    Int.ofNat_le.mpr (Nat.le_of_lt_succ i.isLt)⟩

def drain (stride : M0.Byte) : Loop :=
  ⟨.done (F3.binary .gt x (lit 0)),
   .early (F3.binary .gt x (lit stride)) (F3.binary .sub x (lit stride)) (.done (lit 0))⟩

def zero : Rule State :=
  ⟨fun _ => true, fun _ => true, fun v => decide (v.val = 0), fun v => v.val.toNat⟩

def fill (limit : M0.Byte) : Loop :=
  ⟨.done (F3.binary .gt (lit limit) x), .done (F3.binary .add x (lit 1))⟩

def target (limit : M0.Byte) : Rule State :=
  ⟨fun v => decide (v.val ≤ limit.val), fun v => decide (v.val ≤ limit.val),
   fun v => decide (v.val = (limit.val : Int)), fun v => limit.val - v.val.toNat⟩

set_option maxRecDepth 4096

theorem drains : Certificate (drain 7) zero := certify _ _ rfl
theorem fills : Certificate (fill 240) (target 240) := certify _ _ rfl
theorem stopsDecreasing : verify (drain 0) zero = false := rfl
theorem wrongExit : verify (fill 239) (target 240) = false := rfl
theorem brokenInvariant : verify (fill 241) (target 240) = false := rfl
theorem wrongStart : verify (fill 240) {target 240 with pre := fun _ => true} = false := rfl

def faulty : Loop := {fill 255 with body := .done (F3.binary .add x (lit 2))}
def badGuard : Loop :=
  {drain 7 with test := .done (F3.binary .gt (F3.binary .sub x (lit 1)) (lit 0))}

theorem updateFault : verify faulty (target 255) = false := rfl
theorem guardFault : verify badGuard zero = false := rfl

example : execute (source (drain 7)) 0 ⟨7, by decide⟩ = none := rfl
example : execute (source (drain 7)) 0 ⟨0, by decide⟩ = some (.ok ⟨0, by decide⟩) := rfl
example : execute (lowered faulty) 1 ⟨254, by decide⟩ = some (.error .overflow) := rfl
example : execute (lowered badGuard) 0 ⟨0, by decide⟩ = some (.error .underflow) := rfl

end A7
