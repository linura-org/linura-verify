import Meter
import F6Use
import SourceUnits

namespace MeterTarget
open M0 F6

/-- Only the corresponding arithmetic fault saturates. Missing code, unknown
    status and a crossed fault lane cannot produce a successful meter reply. -/
def adapt (credit : Bool) : Option Outcome → Outcome
  | some (.ok v) => .ok v
  | some (.error .overflow) => if credit then .ok 255 else .error .overflow
  | some (.error .underflow) => if credit then .error .underflow else .ok 0
  | none => .error .overflow

def call (plus : Bool) (image : Bytes) (s : CPU) : Outcome :=
  adapt plus ((execute image s).bind observe)

def Sum (x y : Byte) : Byte :=
  if h : x.val + y.val < 256 then ⟨x.val + y.val, h⟩ else 255

def Difference (x y : Byte) : Byte :=
  ⟨x.val - y.val, Nat.lt_of_le_of_lt (Nat.sub_le _ _) x.isLt⟩

theorem creditAmount (x y : Byte) : (Sum x y).val = min 255 (x.val + y.val) := by
  unfold Sum
  split
  · rename_i h; exact (Nat.min_eq_right (Nat.le_of_lt_succ h)).symm
  · rename_i h; exact (Nat.min_eq_left (Nat.le_of_lt (Nat.le_of_not_gt h))).symm

theorem creditSource (x y : Byte) : Sources.credit.run x y = .ok (Sum x y) := by
  change (do
    let room ← checkedSub 255 x
    if y.val > room.val then pure (255 : Byte) else checkedAdd x y) = _
  have bound : x.val ≤ 255 := Nat.le_of_lt_succ x.isLt
  rw [checkedSub, ite_eq_right (show ¬ x.val > (255 : Byte).val from Nat.not_lt_of_le bound)]
  change (if y.val > 255 - x.val then Except.ok (255 : Byte) else checkedAdd x y) = _
  by_cases h : x.val + y.val < 256
  · have fits := (Nat.le_sub_iff_add_le bound).mpr (Nat.add_comm x.val y.val ▸ Nat.le_of_lt_succ h)
    rw [ite_eq_right (Nat.not_lt_of_le fits), checkedAdd, dite_eq_left h, Sum, dite_eq_left h]
  · have overflow : 255 - x.val < y.val := by
      apply Nat.lt_of_not_ge
      intro fits
      have small := (Nat.le_sub_iff_add_le bound).mp fits
      rw [Nat.add_comm] at small
      exact h (Nat.lt_succ_of_le small)
    rw [ite_eq_left overflow, Sum, dite_eq_right h]

theorem debitSource (x y : Byte) : Sources.remaining.run x y = .ok (Difference x y) := by
  change (if y.val > x.val then Except.ok (0 : Byte) else checkedSub x y) = _
  by_cases less : x.val < y.val
  · rw [ite_eq_left less]
    exact congrArg Except.ok (Fin.ext (Nat.sub_eq_zero_of_le (Nat.le_of_lt less)).symm)
  · rw [ite_eq_right less, checkedSub, ite_eq_right less]
    rfl

theorem addLane (x y : Byte) : adapt true (some (checkedAdd x y)) = .ok (Sum x y) := by
  unfold checkedAdd Sum
  split <;> rfl

theorem subLane (x y : Byte) : adapt false (some (checkedSub x y)) = .ok (Difference x y) := by
  unfold checkedSub
  split
  · rename_i less
    exact congrArg Except.ok (Fin.ext (Nat.sub_eq_zero_of_le (Nat.le_of_lt less)).symm)
  · rfl

theorem leafCall {op : F1.Op} {parent image : Bytes} (cert : Certified op parent image)
    (s : CPU) (ready : Ready s image) (plus : Bool) :
    call plus image s = adapt plus (some (op.apply s.saved.dil s.saved.sil)) ∧
    ∃ t, execute image s = some t ∧ Preserved s t := by
  obtain ⟨t, ran, result, kept⟩ := cert.behavior s ready
  refine ⟨?_, t, ran, kept⟩
  rw [call, ran, Option.bind_some, result, transfer op cert.prior.binary]

/-- Every arithmetic frame makes a fresh modeled call. Non-arithmetic
    requests never read a leaf or translate a malformed tag to a reset. -/
def next (add sub : Bytes) : Meter.Next := fun s f =>
  match f.tag.val with
  | 0 => if f.data.val = 0 then .ok (true, 0) else .ok (false, s)
  | 1 => (call true add (sample s f.data)).map (true, ·)
  | 2 => (call false sub (sample s f.data)).map (true, ·)
  | 3 => .ok (f.data.val == 0, s)
  | _ => .ok (false, s)

def Corresponds (plus : Bool) (image : Bytes) (unit : R0.Function) : Prop :=
  ∀ s, Ready s image →
    call plus image s = unit.run s.saved.dil s.saved.sil ∧
    ∃ t, execute image s = some t ∧ Preserved s t

/-- The guarded call has an outer availability bit. Loss of a premise must
    withhold a result before any arithmetic status can be interpreted. -/
def guarded (plus : Bool) (a r : Use.Request) (b c : Use.Observation) (s : CPU) :=
  (Use.simulate a r b c s).map (fun t => adapt plus (observe t))

def AtUse (plus : Bool) (image : Bytes) (unit : R0.Function) : Prop :=
  ∀ a r b c s, a.image = image →
    (Use.Stable a r b c s → guarded plus a r b c s = some (unit.run s.saved.dil s.saved.sil)) ∧
    (¬ Use.Stable a r b c s → guarded plus a r b c s = none)

theorem atUse {plus image unit} (h : Corresponds plus image unit) : AtUse plus image unit := by
  intro a r b c s exactImage
  constructor
  · intro valid
    have same : r.image = image := valid.1 ▸ exactImage
    have ready := valid.2.2.2.2.2.2.2
    rw [same] at ready
    obtain ⟨eq, t, ran, _⟩ := h s ready
    rw [guarded, Use.simulate, ite_eq_left valid, same, ran, Option.map_some, ← eq, call, ran]
    rfl
  · intro missing
    rw [guarded, Use.simulate, ite_eq_right missing]
    rfl

structure Linked (a b ai bi : Bytes) : Prop where
  credit : Certified .add a ai
  debit : Certified .sub b bi
  ready : ∀ x y, Ready (sample x y) ai ∧ Ready (sample x y) bi

variable {a b ai bi : Bytes}

theorem creditLinked (h : Linked a b ai bi) : Corresponds true ai Sources.credit := by
  intro s ready
  obtain ⟨value, preserved⟩ := leafCall h.credit s ready true
  exact ⟨value.trans ((addLane _ _).trans (creditSource _ _).symm), preserved⟩

theorem debitLinked (h : Linked a b ai bi) : Corresponds false bi Sources.remaining := by
  intro s ready
  obtain ⟨value, preserved⟩ := leafCall h.debit s ready false
  exact ⟨value.trans ((subLane _ _).trans (debitSource _ _).symm), preserved⟩

theorem stableReplies (h : Linked a b ai bi) : Meter.Refines (next ai bi) := by
  intro s f
  obtain ⟨ra, rb⟩ := h.ready s f.data
  have add := (creditLinked h _ ra).1.trans (creditSource s f.data)
  have sub := (debitLinked h _ rb).1.trans (debitSource s f.data)
  have sim (tag : Nat) (eq : f.tag.val = tag) :
      ∃ ok t, next ai bi s f = .ok (ok, t) ∧ (ok, t.val) = Meter.expected s.val f := by
    unfold next Meter.expected
    rw [eq]
    match tag with
    | 0 =>
      by_cases z : f.data.val = 0
      · rw [ite_eq_left z, ite_eq_left z]
        exact ⟨_, _, rfl, rfl⟩
      · rw [ite_eq_right z, ite_eq_right z]
        exact ⟨_, _, rfl, rfl⟩
    | 1 => exact ⟨true, _, congrArg (Except.map (true, ·)) add, congrArg (Prod.mk true) (creditAmount _ _)⟩
    | 2 => exact ⟨true, _, congrArg (Except.map (true, ·)) sub, rfl⟩
    | 3 => exact ⟨_, _, rfl, rfl⟩
    | _ + 4 => exact ⟨_, _, rfl, rfl⟩
  exact sim _ rfl

/-- Exact reviewed adapter. Its interpretation by next is a trusted boundary. -/
def device : String :=
  "#![forbid(unsafe_code)]\n" ++
  "\n" ++
  "use crate::{credit, remaining};\n" ++
  "\n" ++
  "/// A complete frame has one operation byte and one payload byte.\n" ++
  "#[derive(Default)]\n" ++
  "pub struct Meter(u8);\n" ++
  "\n" ++
  "impl Meter {\n" ++
  "    pub fn receive(&mut self, tag: u8, data: u8) -> (bool, u8) {\n" ++
  "        self.0 = match (tag, data) {\n" ++
  "            (0, 0) => 0,\n" ++
  "            (1, amount) => credit(self.0, amount),\n" ++
  "            (2, amount) => remaining(self.0, amount),\n" ++
  "            (3, 0) => self.0,\n" ++
  "            _ => return (false, self.0),\n" ++
  "        };\n" ++
  "        (true, self.0)\n" ++
  "    }\n" ++
  "}\n"

structure Guarantee (adapter credit debit : String) (a b ai bi : Bytes) : Prop where
  source : adapter = device ∧ credit = Sources.credit.render ∧ debit = Sources.remaining.render
  linked : Linked a b ai bi
  add : Corresponds true ai Sources.credit
  sub : Corresponds false bi Sources.remaining
  creditUse : AtUse true ai Sources.credit
  debitUse : AtUse false bi Sources.remaining
  replies : ∀ s frames, Meter.trace (next ai bi) s frames = .ok (Meter.specification s.val frames)
  progress : Meter.Contract (next ai bi)

theorem compose (h : Linked a b ai bi) :
    Guarantee device Sources.credit.render Sources.remaining.render a b ai bi :=
  ⟨⟨rfl, rfl, rfl⟩, h, creditLinked h, debitLinked h,
    atUse (creditLinked h), atUse (debitLinked h), Meter.simulate (stableReplies h),
    fun frames => ⟨Meter.simulate (stableReplies h) 0 frames, Meter.progress 0 frames⟩⟩

def prior (op : F1.Op) := (F5.encode (parent op)).getD []

theorem approved : Guarantee device Sources.credit.render Sources.remaining.render
    (prior .add) (prior .sub) (encode (code .add .clearScratch)) (encode (code .sub .clearScratch)) := by
  apply compose
  refine ⟨certify _ _ _ rfl rfl, certify _ _ _ rfl rfl, ?_⟩
  intro x y
  change Ready (sample 0 0) _ ∧ Ready (sample 0 0) _
  unfold Ready
  decide

end MeterTarget
