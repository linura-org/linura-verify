import OwnerKernel
import PartialRecords

namespace GuardProgram
open OwnedBuffer PartialBuffer

/-- Effects from the guard's constructor, local declarations and Drop body.
    The observer and the explicit no-cleanup branch are fixed. -/
structure Program where
  owner : OwnerProgram.Program
  inclusive : Bool
  fullRange : Bool
  localFirst : Bool
  stagePositive : Bool
  keepStaged : Bool
  keepReturned : Bool
  unwindLocal : Bool
  destroy : Bool
  deriving Lean.FromJson

def accepts (p : Program) : Bool :=
  OwnerProgram.accepts p.owner && p.localFirst && p.stagePositive && p.keepStaged &&
  p.keepReturned && p.unwindLocal && p.destroy && p.fullRange

variable {α : Type} {cap : Nat}

def interrupted (inclusive : Bool) (issued fuel : Nat) : Bool :=
  if inclusive then decide (fuel ≤ issued) else decide (issued = fuel)

/-- Count constructors upward as the Rust loop does. An interpretation error
    is distinct from a full buffer returning its owner. -/
def construct (p : Program) (fuel : Nat) (stage : Bool) (b : Store α cap)
    (issued : Nat) : List α → Option (Frame α cap)
  | [] => some ⟨b, none, [], .complete⟩
  | x :: rest =>
    if !p.fullRange && issued == 127 then some ⟨b, none, x :: rest, .complete⟩
    else if interrupted p.inclusive issued fuel then
      if stage == p.stagePositive then
        some ⟨b, if p.keepStaged then some x else none, rest, .staged⟩
      else some ⟨b, none, x :: rest, .before⟩
    else (OwnerProgram.give p.owner b x).bind fun step =>
      match step.returned with
      | some y => some ⟨step.buffer, if p.keepReturned then some y else none, rest, .full⟩
      | none => construct p fuel stage step.buffer (issued + 1) rest

theorem atLimit (inclusive : Bool) (issued : Nat) :
    interrupted inclusive issued issued = true := by
  cases inclusive with
  | false => exact decide_eq_true (Eq.refl issued)
  | true => exact decide_eq_true (Nat.le_refl issued)

theorem belowLimit (inclusive : Bool) (issued fuel : Nat) (h : issued < fuel) :
    interrupted inclusive issued fuel = false := by
  cases inclusive <;> simp [interrupted, Nat.ne_of_lt h, Nat.not_le_of_lt h]

theorem constructorCut (p : Program) (ok : accepts p = true) (b : Store α cap) (planned : List α)
    (issued n : Nat) (stage : Bool) :
    construct p (issued + n) stage b issued planned = some (prepare b planned n stage) := by
  simp only [accepts, Bool.and_eq_true] at ok
  obtain ⟨⟨⟨⟨⟨⟨⟨owner, _⟩, positive⟩, staged⟩, returned⟩, _⟩, _⟩, full⟩ := ok
  induction planned generalizing issued n b with
  | nil => rfl
  | cons x rest ih =>
    cases n with
    | zero =>
      rw [construct, full, Bool.not_true, Bool.false_and, ite_eq_right (by decide : ¬ false = true),
          Nat.add_zero, atLimit, positive, staged]
      cases stage <;> rfl
    | succ n =>
      have lt : issued < issued + (n + 1) := Nat.lt_add_of_pos_right (Nat.zero_lt_succ n)
      rw [construct, full, Bool.not_true, Bool.false_and, ite_eq_right (by decide : ¬ false = true),
          belowLimit _ _ _ lt, OwnerProgram.transfer _ owner, prepare]
      rw [ite_eq_right (by decide : ¬ false = true), Option.bind_some]
      cases h : (push b x).returned with
      | some y => dsimp only; rw [returned, h]; rfl
      | none =>
        have next : issued + (n + 1) = issued + 1 + n := by
          rw [Nat.add_comm n, Nat.add_assoc]
        dsimp only
        rw [next, ih, h]

/-- Abort reports the live inventory without running cleanup. The inner
    none withholds an unknown account. The outer none is failed execution. -/
def leave (p : Program) (f : Frame α cap) (exit : Exit) : Option (Option (Account α)) :=
  let cleanup := fun (retain : Bool) =>
    (OwnerProgram.drain p.owner f.buffer (f.buffer.size + 1)).map fun slots =>
      let pending := if retain then f.pending.toList else []
      let order := if p.localFirst then pending ++ slots else slots ++ pending
      some (⟨if p.destroy then order else [], []⟩ : Account α)
  match exit with
  | .normal => cleanup true
  | .unwind => cleanup p.unwindLocal
  | .abort => some (some ⟨[], f.pending.toList ++ release f.buffer f.buffer.size⟩)
  | .unknown => some none

theorem exits (p : Program) (ok : accepts p = true) (f : Frame α cap)
    {xs : List α} (layout : Represents f.buffer xs) (exit : Exit) :
    leave p f exit = some (finish f exit) := by
  simp only [accepts, Bool.and_eq_true] at ok
  obtain ⟨⟨⟨⟨⟨⟨⟨owner, first⟩, _⟩, _⟩, _⟩, unwind⟩, destroy⟩, _⟩ := ok
  cases exit with
  | abort | unknown => rfl
  | normal | unwind =>
    rw [leave, finish]
    dsimp only
    rw [OwnerProgram.cleanupOrder _ owner layout, cleanup layout, Option.map_some]
    rw [first, destroy]
    all_goals try rw [unwind]
    all_goals cases f.pending <;> rfl

def run (p : Program) (cap : Nat) (planned : List α) (fuel : Nat) (stage : Bool) (exit : Exit) :
    Option (Frame α cap × Option (Account α)) :=
  (OwnerProgram.create p.owner cap).bind fun b =>
    (construct p fuel stage b 0 planned).bind fun frame =>
      (leave p frame exit).map fun answer => (frame, answer)

theorem corresponds (p : Program) (ok : accepts p = true) (cap : Nat) (planned : List α)
    (fuel : Nat) (stage : Bool) (exit : Exit) :
    let f := prepare (FixedBuffer.empty cap none) planned fuel stage
    run p cap planned fuel stage exit = some (f, finish f exit) := by
  have owner : OwnerProgram.accepts p.owner = true := by
    simp only [accepts, Bool.and_eq_true] at ok
    exact ok.1.1.1.1.1.1.1
  obtain ⟨_, _, cut⟩ := prefixOwners (initial cap) planned fuel stage
  have built := constructorCut p ok (FixedBuffer.empty cap none) planned 0 fuel stage
  rw [Nat.zero_add] at built
  rw [run, OwnerProgram.starts _ owner, Option.bind_some]
  dsimp only
  rw [built, Option.bind_some]
  rw [exits p ok _ cut.layout, Option.map_some]

/-- For distinct owners, every constructed identity occurs exactly once in
    the ordered cleanup or the abort debt. Future constructors stay separate. -/
theorem inventory (p : Program) (ok : accepts p = true) (planned : List α)
    (fresh : planned.Nodup) (fuel : Nat) (stage : Bool) (exit : Exit)
    (f : Frame α cap) (a : Account α)
    (observed : run p cap planned fuel stage exit = some (f, some a)) :
    let all := (a.dropped ++ a.outstanding) ++ f.untouched
    all.Nodup ∧ (∀ x, x ∈ all ↔ x ∈ planned) ∧ f.buffer.size = min planned.length (min fuel cap) := by
  rw [corresponds _ ok] at observed
  obtain ⟨rfl, seen⟩ := Prod.mk.inj (Option.some.inj observed)
  have result := PartialBuffer.conservation (initial cap) planned fuel stage
    (by rw [List.append_nil]; exact fresh) exit a seen
  have size := progress (initial cap) planned fuel stage
  rw [List.append_nil] at result
  rw [show (FixedBuffer.empty cap (none : Option α)).size = 0 from rfl, Nat.sub_zero, Nat.zero_add] at size
  exact ⟨result.left, result.right, size⟩

/-- With byte-sized total, the snapshot and every available drop/debt list
    fit their byte lengths. The optional local is a separate live owner. -/
theorem byteLengths (p : Program) (ok : accepts p = true) (planned : List α)
    (bound : planned.length ≤ 255) (fuel : Nat) (stage : Bool) (exit : Exit)
    (f : Frame α cap) (r : Option (Account α))
    (seen : run p cap planned fuel stage exit = some (f, r)) :
    f.pending.toList.length + f.buffer.size + f.untouched.length = planned.length ∧
    ∀ a, r = some a → a.dropped.length + a.outstanding.length =
      f.pending.toList.length + f.buffer.size ∧ a.dropped.length + a.outstanding.length ≤ 255 := by
  rw [corresponds _ ok] at seen
  obtain ⟨rfl, rfl⟩ := Prod.mk.inj (Option.some.inj seen)
  obtain ⟨made, held, cut⟩ := prefixOwners (initial cap) planned fuel stage
  have count := congrArg List.length cut.live
  rw [List.append_nil, List.length_reverse, List.length_append, ← cut.layout.size] at count
  have split := congrArg List.length cut.split
  rw [List.length_append] at split
  refine ⟨by rw [count, ← split], ?_⟩
  intro a evidence
  rw [account cut, List.append_nil] at evidence
  have total : a.dropped.length + a.outstanding.length = made.length := by
    cases exit with
    | unknown => cases evidence
    | normal | unwind | abort => cases evidence; simp only [List.length_nil, List.length_reverse,
        Nat.add_zero, Nat.zero_add]
  rw [total, count]
  rw [split] at bound
  exact ⟨rfl, Nat.le_trans (Nat.le_add_right _ _) bound⟩

end GuardProgram

open Lean
run_cmd do
  for root in [``GuardProgram.accepts, ``GuardProgram.constructorCut, ``GuardProgram.exits,
      ``GuardProgram.corresponds, ``GuardProgram.inventory, ``GuardProgram.byteLengths] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let data ← IO.FS.readBinFile "guard-cuts.bin"
  let trials ← IO.FS.readFile "guards.json"
  let programs ← IO.ofExcept (Json.parse trials >>= (fromJson? (α := List GuardProgram.Program)))
  let mut out := ByteArray.empty
  for p in programs do
    out := out.push (if GuardProgram.accepts p then 1 else 0)
    for i in [0:data.size:5] do
      if i + 5 > data.size || data[i+3]! > 1 then throw (IO.userError "invalid interruption")
      let planned := (List.range data[i+1]!.toNat).map fun j => UInt8.ofNat (j + 1)
      let tag := data[i+4]!
      let some (f, reply) := GuardProgram.run p data[i]!.toNat planned data[i+2]!.toNat
          (data[i+3]! == 1) (PartialRecords.decode tag) | throw (IO.userError "invalid guard effect")
      out := PartialRecords.write f tag reply out
  (← IO.getStdout).write out
