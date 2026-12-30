import M0Claims

namespace Meter
open M0

/-- One complete frame per transition. The caller owns framing and ordering. -/
structure Frame where
  tag : Byte
  data : Byte

abbrev Reply := Bool × Nat

/-- Mathematical device contract, independent of the model programs. -/
def expected (s : Nat) (f : Frame) : Reply :=
  match f.tag.val with
  | 0 => if f.data.val = 0 then (true, 0) else (false, s)
  | 1 => (true, min 255 (s + f.data.val))
  | 2 => (true, s - f.data.val)
  | 3 => (f.data.val == 0, s)
  | _ => (false, s)

def specification (s : Nat) : List Frame → List Reply
  | [] => []
  | f :: rest =>
    let reply := expected s f
    reply :: specification reply.2 rest

abbrev Next := Byte → Frame → Except Fault (Bool × Byte)

def step (add sub : Program) : Next := fun s f =>
  match f.tag.val with
  | 0 => if f.data.val = 0 then .ok (true, 0) else .ok (false, s)
  | 1 => (run add s f.data).map (true, ·)
  | 2 => (run sub s f.data).map (true, ·)
  | 3 => .ok (f.data.val == 0, s)
  | _ => .ok (false, s)

def trace (next : Next) (s : Byte) : List Frame → Except Fault (List Reply)
  | [] => .ok []
  | f :: rest => do
    let (ok, updated) ← next s f
    return (ok, updated.val) :: (← trace next updated rest)

def Refines (next : Next) : Prop :=
  ∀ s f, ∃ ok t, next s f = .ok (ok, t) ∧ (ok, t.val) = expected s.val f

theorem simulate {next : Next} (h : Refines next) (s : Byte) (frames : List Frame) :
    trace next s frames = .ok (specification s.val frames) := by
  induction frames generalizing s with
  | nil => rfl
  | cons f rest ih =>
    obtain ⟨ok, t, action, result⟩ := h s f
    rw [trace, action, specification, ← result]
    change (do return (ok, t.val) :: (← trace next t rest)) = _
    rw [ih]
    rfl

theorem progress (s : Nat) (frames : List Frame) :
    (specification s frames).length = frames.length := by
  induction frames generalizing s with
  | nil => rfl
  | cons f rest ih => rw [specification, List.length_cons, List.length_cons, ih]

/-- Every finite prefix has exactly one reply per frame. The device starts empty. -/
def Contract (next : Next) : Prop :=
  ∀ frames, trace next 0 frames = .ok (specification 0 frames) ∧
    (specification 0 frames).length = frames.length

theorem compose {add sub : Program} {aw sw : BranchCases}
    (a : Claims add (fun x y => min 255 (x + y)) aw)
    (b : Claims sub (fun x y => x - y) sw) :
    Contract (step add sub) := by
  have h : Refines (step add sub) := by
    intro s f
    obtain ⟨av, ar, ae⟩ := a.functional s f.data
    obtain ⟨bv, br, be⟩ := b.functional s f.data
    have sim (tag : Nat) (eq : f.tag.val = tag) :
        ∃ ok t, step add sub s f = .ok (ok, t) ∧ (ok, t.val) = expected s.val f := by
      unfold step expected
      rw [eq]
      match tag with
      | 0 =>
        by_cases z : f.data.val = 0
        · rw [ite_eq_left z, ite_eq_left z]
          exact ⟨_, _, rfl, rfl⟩
        · rw [ite_eq_right z, ite_eq_right z]
          exact ⟨_, _, rfl, rfl⟩
      | 1 => exact ⟨true, av, congrArg (Except.map (true, ·)) ar, congrArg (Prod.mk true) ae⟩
      | 2 => exact ⟨true, bv, congrArg (Except.map (true, ·)) br, congrArg (Prod.mk true) be⟩
      | 3 => exact ⟨_, _, rfl, rfl⟩
      | _ + 4 => exact ⟨_, _, rfl, rfl⟩
    exact sim _ rfl
  exact fun frames => ⟨simulate h 0 frames, progress 0 frames⟩

end Meter
