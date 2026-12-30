import OwnedBuffer

namespace PartialBuffer
open OwnedBuffer

inductive Stop
  | complete
  | before
  | staged
  | full

/-- Only the initialized prefix and the pending local have owners.
    The untouched suffix describes future constructors. -/
structure Frame (α : Type) (cap : Nat) where
  buffer : Store α cap
  pending : Option α
  untouched : List α
  stop : Stop

variable {α : Type} {cap : Nat}

/-- Attempt up to fuel pushes. A cut may occur on either side of the
    next constructor. Rejection returns the token to the same local. -/
def prepare (b : Store α cap) : List α → Nat → Bool → Frame α cap
  | [], _, _ => ⟨b, none, [], .complete⟩
  | x :: rest, 0, true => ⟨b, some x, rest, .staged⟩
  | x :: rest, 0, false => ⟨b, none, x :: rest, .before⟩
  | x :: rest, n + 1, stage =>
    let step := push b x
    match step.returned with
    | some y => ⟨step.buffer, some y, rest, .full⟩
    | none => prepare step.buffer rest n stage

structure Partition (f : Frame α cap) (initial planned made held : List α) : Prop where
  split : planned = made ++ f.untouched
  layout : Represents f.buffer held
  live : f.pending.toList ++ held = made.reverse ++ initial

theorem prefixOwners {b : Store α cap} {xs : List α} (h : Represents b xs)
    (planned : List α) (fuel : Nat) (stage : Bool) :
    ∃ made held, Partition (prepare b planned fuel stage) xs planned made held := by
  induction planned generalizing b xs fuel with
  | nil => exact ⟨[], xs, rfl, h, rfl⟩
  | cons x rest ih =>
    cases fuel with
    | zero =>
      cases stage with
      | false => exact ⟨[], xs, rfl, h, rfl⟩
      | true => exact ⟨[x], xs, rfl, h, rfl⟩
    | succ n =>
      rw [prepare]
      cases Nat.eq_or_lt_of_le b.fits with
      | inl full =>
        rw [rejects b x full]
        exact ⟨[x], xs, rfl, h, rfl⟩
      | inr room =>
        obtain ⟨moved, after⟩ := accepts h x room
        dsimp only
        rw [moved]
        obtain ⟨made, held, cut⟩ := ih after n
        refine ⟨x :: made, held, congrArg (List.cons x) cut.split, cut.layout, ?_⟩
        rw [List.reverse_cons, List.append_assoc]
        exact cut.live

inductive Exit
  | normal
  | unwind
  | abort
  | unknown

structure Account (α : Type) where
  dropped : List α
  outstanding : List α

/-- The outstanding order on abort is an inventory of obligations.
    No destructor runs on that transition. -/
def finish (f : Frame α cap) : Exit → Option (Account α)
  | .normal => some ⟨f.pending.toList ++ release f.buffer f.buffer.size, []⟩
  | .unwind =>
    let drain := release f.buffer f.buffer.size
    match f.pending with
    | none => some ⟨drain, []⟩
    | some localOwner => some ⟨localOwner :: drain, []⟩
  | .abort => some ⟨[], f.pending.toList ++ release f.buffer f.buffer.size⟩
  | .unknown => none

def required (live : List α) : Exit → Option (Account α)
  | .normal | .unwind => some ⟨live, []⟩
  | .abort => some ⟨[], live⟩
  | .unknown => none

theorem account {f : Frame α cap} {xs planned made held : List α}
    (cut : Partition f xs planned made held) (exit : Exit) :
    finish f exit = required (made.reverse ++ xs) exit := by
  rw [← cut.live]
  cases exit with
  | normal | abort => rw [finish, cleanup cut.layout]; rfl
  | unwind =>
    rw [finish, cleanup cut.layout]
    cases f.pending <;> rfl
  | unknown => rfl

theorem everyCut {b : Store α cap} {xs : List α} (h : Represents b xs)
    (planned : List α) (fuel : Nat) (stage : Bool) :
    let f := prepare b planned fuel stage
    ∃ made, planned = made ++ f.untouched ∧
      (∀ i : Fin cap, (f.buffer.slots i).isSome = decide (i.val < f.buffer.size)) ∧
      ∀ exit, finish f exit = required (made.reverse ++ xs) exit := by
  obtain ⟨made, held, cut⟩ := prefixOwners h planned fuel stage
  exact ⟨made, cut.split, initialized cut.layout, account cut⟩

end PartialBuffer
