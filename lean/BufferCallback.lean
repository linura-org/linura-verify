import BufferAbi

/- Synchronous B7 callbacks. The observation includes the ordered arguments
   and decision even when replacing a callback would preserve the result. -/
namespace BufferCallback
open BufferAbi

abbrev Policy := Frame → Byte → Byte
structure Event where
  offered : Frame
  operand : Byte
  decision : Byte
  deriving DecidableEq

structure Outcome where
  reply : Reply
  calls : List Event
  deriving DecidableEq

def refused (before : Frame) (operand : Byte) (status : Nat) : Reply :=
  ⟨status, operand, before⟩

-- Use a read of slot zero to reconstruct and canonicalize, then make the
-- immutable offer. A nonzero result withholds the original push entirely.
def run (f : Frame) (x : Byte) (guard : Option Policy) : Outcome :=
  if f.len ≥ 2 then ⟨invoke f 1 x, []⟩ else
  let visible := (invoke f 0 0).frame
  match guard with
  | none => ⟨refused visible x 6, []⟩
  | some allow =>
    let d := allow visible x
    ⟨if d ≠ 0 then refused visible x 7 else invoke visible 1 x, [⟨visible, x, d⟩]⟩

-- An independent field contract describes both possible states directly.
def offer (before after : Frame) (x : Byte) (guard : Option Policy) : Outcome :=
  match guard with
  | none => ⟨⟨6, x, before⟩, []⟩
  | some allow =>
    let d := allow before x
    ⟨if d = 0 then ⟨2, 0, after⟩ else ⟨7, x, before⟩, [⟨before, x, d⟩]⟩

def contract (f : Frame) (x : Byte) (guard : Option Policy) : Outcome :=
  match f.len with
  | 0 => offer zero ⟨1, x, 0⟩ x guard
  | 1 => offer ⟨1, f.first, 0⟩ ⟨2, f.first, x⟩ x guard
  | 2 => ⟨⟨3, x, f⟩, []⟩
  | _ => ⟨⟨4, 0, zero⟩, []⟩

theorem correct (f : Frame) (x : Byte) (g : Option Policy) :
    run f x g = contract f x g := by
  obtain ⟨n, a, b⟩ := f
  rcases n with _ | _ | _ | n
  · cases g with
    | none => rfl
    | some p =>
      have read : (invoke ⟨0, a, b⟩ 0 0).frame = zero := rfl
      by_cases h : p zero x = 0 <;> simp [run, contract, offer, read, h] <;> rfl
  · cases g with
    | none => rfl
    | some p =>
      have read : (invoke ⟨1, a, b⟩ 0 0).frame = ⟨1, a, 0⟩ := rfl
      by_cases h : p ⟨1, a, 0⟩ x = 0 <;> simp [run, contract, offer, read, h] <;> rfl
  · rfl
  · rfl

theorem budget (f : Frame) (x : Byte) (g : Option Policy) :
    (run f x g).calls.length = if f.len < 2 ∧ g.isSome then 1 else 0 := by
  rw [correct]
  obtain ⟨n, a, b⟩ := f
  rcases n with _ | _ | _ | n <;> cases g <;> simp [contract, offer]

theorem spare (a b c x : Byte) (g : Option Policy) :
    run ⟨0, a, b⟩ x g = run zero x g ∧
    run ⟨1, a, b⟩ x g = run ⟨1, a, c⟩ x g := by
  simp only [correct]
  exact ⟨rfl, rfl⟩

-- The closed C policy makes a single, non-dispatching read back into Rust.
def inspect (visible : Frame) (operand : Byte) : Byte :=
  let nested := invoke visible 0 0
  if nested.status = 0 then nested.value else operand

theorem readBack (visible : Frame) (operand : Byte) (valid : visible.len < 2) :
    inspect visible operand = if visible.len = 0 then operand else visible.first := by
  obtain ⟨n, a, b⟩ := visible
  rcases n with _ | _ | n
  · rfl
  · rfl
  · change n+2 < 2 at valid
    exact False.elim (Nat.not_lt_of_ge (Nat.le_add_left 2 n) valid)

end BufferCallback
