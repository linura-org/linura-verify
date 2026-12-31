import FixedBuffer

/- Contract at the by-value field boundary. Length and operation are widened
   from unsigned bytes. No address or ownership token enters the model. -/
namespace BufferAbi
open FixedBuffer

abbrev Byte := Fin 256

structure Frame where
  len : Nat
  first : Byte
  second : Byte
  deriving DecidableEq

structure Reply where
  status : Nat
  value : Byte
  frame : Frame
  deriving DecidableEq

def zero : Frame := ⟨0, 0, 0⟩

-- The specification acts directly on the caller's fields.
private def valid (f : Frame) (tag : Nat) (x : Byte) : Reply :=
  match tag with
  | 0 =>
    if x.val < f.len then ⟨0, if x.val = 0 then f.first else f.second, f⟩
    else ⟨1, 0, f⟩
  | 1 =>
    match f.len with
    | 0 => ⟨2, 0, ⟨1, x, 0⟩⟩
    | 1 => ⟨2, 0, ⟨2, f.first, x⟩⟩
    | _ => ⟨3, x, f⟩
  | _ => ⟨5, 0, zero⟩

def spec (f : Frame) (tag : Nat) (x : Byte) : Reply :=
  match f.len with
  | 0 => valid zero tag x
  | 1 => valid ⟨1, f.first, 0⟩ tag x
  | 2 => valid f tag x
  | _ => ⟨4, 0, zero⟩

-- The implementation reconstructs the prefix by checked pushes, then
-- serializes both slots through the public read operation.
def decode (f : Frame) : Option (Buffer Byte 2) :=
  let b := empty 2 (0 : Byte)
  match f.len with
  | 0 => some b
  | 1 => some (push b f.first).buffer
  | 2 => some (push (push b f.first).buffer f.second).buffer
  | _ => none

def report (b : Buffer Byte 2) (status : Nat) (value : Byte) : Reply :=
  ⟨status, value, b.size, (get b 0).value.getD 0, (get b 1).value.getD 0⟩

def invoke (f : Frame) (tag : Nat) (x : Byte) : Reply :=
  match decode f with
  | none => report (empty 2 0) 4 0
  | some b =>
    match tag with
    | 0 =>
      match (get b x.val).value with
      | some v => report b 0 v
      | none => report b 1 0
    | 1 =>
      let out := push b x
      match out.rejected with
      | some v => report out.buffer 3 v
      | none => report out.buffer 2 0
    | _ => report (empty 2 0) 5 0

theorem contract (f : Frame) (tag : Nat) (x : Byte) : invoke f tag x = spec f tag x := by
  obtain ⟨n, a, b⟩ := f
  rcases n with _ | _ | _ | n
  all_goals rcases tag with _ | _ | t
  all_goals try rfl
  all_goals
    obtain ⟨i, h⟩ := x
    rcases i with _ | _ | i
    all_goals rfl

theorem hiddenSpare (a b c : Byte) (tag : Nat) (x : Byte) :
    invoke ⟨1, a, b⟩ tag x = invoke ⟨1, a, c⟩ tag x ∧
    invoke ⟨0, a, b⟩ tag x = invoke zero tag x := ⟨rfl, rfl⟩

theorem fullPreserved (a b x : Byte) :
    invoke ⟨2, a, b⟩ 1 x = ⟨3, x, ⟨2, a, b⟩⟩ := rfl

theorem invalidLength (n : Nat) (a b x : Byte) (tag : Nat) :
    invoke ⟨n+3, a, b⟩ tag x = ⟨4, 0, zero⟩ := rfl

def Encodable (r : Reply) : Prop :=
  r.status < 6 ∧ r.frame.len ≤ 2 ∧
  (r.frame.len = 0 → r.frame.first = 0) ∧ (r.frame.len ≤ 1 → r.frame.second = 0)

private theorem canonical (b : Buffer Byte 2) (status : Nat) (x : Byte) (bound : status < 6) :
    Encodable (report b status x) := by
  refine ⟨bound, b.fits, ?_, ?_⟩
  · intro h
    change b.size = 0 at h
    change (get b 0).value.getD 0 = 0
    rw [hidden b 0 (Nat.le_of_eq h)]
    rfl
  · intro h
    change (get b 1).value.getD 0 = 0
    rw [hidden b 1 h]
    rfl

theorem encodable (f : Frame) (tag : Nat) (x : Byte) : Encodable (invoke f tag x) := by
  unfold invoke
  split
  · exact canonical _ _ _ (by decide)
  · split
    · split <;> exact canonical _ _ _ (by decide)
    · dsimp only
      split <;> exact canonical _ _ _ (by decide)
    · exact canonical _ _ _ (by decide)

end BufferAbi
