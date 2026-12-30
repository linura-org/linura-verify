import Meter

/- E1. Chunk boundaries carry no protocol meaning. A pending tag is data,
   including tag zero, and only its operand can cause a transition. -/
namespace Meter.Framing
open M0

abbrev Chunks := List (List Byte)

-- The wire specification pairs bytes without consulting the receiver.
def wire : List Frame → Option Byte → List Byte
  | [], tag => tag.toList
  | f :: fs, tag => f.tag :: f.data :: wire fs tag

def split : List Byte → List Frame × Option Byte
  | [] => ([], none)
  | [tag] => ([], some tag)
  | tag :: value :: rest =>
    let done := split rest
    (⟨tag, value⟩ :: done.1, done.2)

theorem reconstruct (bytes : List Byte) : wire (split bytes).1 (split bytes).2 = bytes := by
  match bytes with
  | [] => rfl
  | [_] => rfl
  | t :: x :: xs =>
    exact congrArg (fun ys => t :: x :: ys) (reconstruct xs)

theorem splitWire (fs : List Frame) (tail : Option Byte) : split (wire fs tail) = (fs, tail) := by
  induction fs with
  | nil => cases tail <;> rfl
  | cons f fs ih => rw [wire, split, ih]

theorem byteCount (fs : List Frame) (tail : Option Byte) :
    (wire fs tail).length = tail.toList.length + 2 * fs.length := by
  induction fs with
  | nil => rfl
  | cons f fs ih =>
    rw [wire, List.length_cons, List.length_cons, ih, List.length_cons, Nat.mul_succ, ← Nat.add_assoc]

structure State where
  balance : Byte
  pending : Option Byte
  reversed : List Reply

abbrev Status := Except Fault State

def initial : Status := .ok ⟨0, none, []⟩

def advance (next : Next) (state : Status) (x : Byte) : Status :=
  match state with
  | .error e => .error e
  | .ok s =>
    match s.pending with
    | none => .ok {s with pending := some x}
    | some tag =>
      match next s.balance ⟨tag, x⟩ with
      | .error e => .error e
      | .ok (ok, updated) => .ok ⟨updated, none, (ok, updated.val) :: s.reversed⟩

def feed (next : Next) (state : Status) : List Byte → Status
  | [] => state
  | x :: xs => feed next (advance next state x) xs

def run (next : Next) (state : Status) : Chunks → Status
  | [] => state
  | chunk :: chunks => run next (feed next state chunk) chunks

theorem feedAppend (next : Next) (s : Status) (xs ys : List Byte) :
    feed next s (xs ++ ys) = feed next (feed next s xs) ys := by
  induction xs generalizing s with
  | nil => rfl
  | cons _ xs ih => exact ih _

theorem flatten (next : Next) (s : Status) (chunks : Chunks) :
    run next s chunks = feed next s chunks.flatten := by
  induction chunks generalizing s with
  | nil => rfl
  | cons _ _ ih => rw [run, ih, List.flatten_cons, feedAppend]

-- Equality includes the exact balance, all replies, pending tag and any fault.
theorem independent (next : Next) (s : Status) (a b : Chunks) (same : a.flatten = b.flatten) :
    run next s a = run next s b := by
  rw [flatten, flatten, same]

theorem resume (next : Next) (s : Status) (a b : Chunks) :
    run next s (a ++ b) = run next (run next s a) b := by
  rw [flatten, List.flatten_append, feedAppend, flatten, flatten]

-- An unmatched byte cannot produce a reply or change the balance.
theorem awaitOperand (next : Next) (s t : Byte) (prior : List Reply) :
    feed next (.ok ⟨s, none, prior⟩) [t] = .ok ⟨s, some t, prior⟩ := rfl

theorem failed (next : Next) (e : Fault) (xs : List Byte) :
    feed next (.error e) xs = .error e := by
  induction xs with
  | nil => rfl
  | cons _ _ ih => exact ih

-- A successful prefix leaves exactly the balance reported most recently.
def consistent : Status → Prop
  | .error _ => True
  | .ok s => s.balance.val = (s.reversed.head?.map Prod.snd).getD 0

private theorem advances (next : Next) (state : Status) (x : Byte) (ok : consistent state) :
    consistent (advance next state x) := by
  cases state with
  | error => exact True.intro
  | ok s =>
    obtain ⟨balance, pending, replies⟩ := s
    cases pending with
    | none => exact ok
    | some tag =>
      change consistent (match next balance ⟨tag, x⟩ with
        | .error e => .error e
        | .ok (yes, updated) => .ok ⟨updated, none, (yes, updated.val) :: replies⟩)
      cases next balance ⟨tag, x⟩ with
      | error => exact True.intro
      | ok pair => cases pair; rfl

theorem balanceExact (next : Next) (s : Status) (xs : List Byte) (ok : consistent s) :
    consistent (feed next s xs) := by
  induction xs generalizing s with
  | nil => exact ok
  | cons _ _ ih => exact ih _ (advances _ _ _ ok)

def report : Status → Except Fault (List Reply × Option Byte)
  | .error e => .error e
  | .ok s => .ok (s.reversed.reverse, s.pending)

private def attach (prior : List Reply) (tail : Option Byte) :
    Except Fault (List Reply) → Except Fault (List Reply × Option Byte)
  | .error e => .error e
  | .ok replies => .ok (prior.reverse ++ replies, tail)

-- The online state machine acts once per complete frame. This holds even
-- for a device that might fault before the end of the stream.
theorem traceExact (next : Next) (s : Byte) (prior : List Reply) (fs : List Frame) (tail : Option Byte) :
    report (feed next (.ok ⟨s, none, prior⟩) (wire fs tail)) =
      attach prior tail (trace next s fs) := by
  induction fs generalizing s prior with
  | nil =>
    rw [trace, attach, List.append_nil]
    cases tail <;> rfl
  | cons f rest ih =>
    rw [wire, feed, feed, trace]
    change report (feed next (match next s f with
      | .error e => .error e
      | .ok (ok, updated) => .ok ⟨updated, none, (ok, updated.val) :: prior⟩) _) = _
    cases next s f with
    | error e =>
      change report (feed next (.error e) _) = _
      rw [failed]
      rfl
    | ok pair =>
      obtain ⟨ok, updated⟩ := pair
      change report (feed next (.ok ⟨updated, none, (ok, updated.val) :: prior⟩) _) =
        attach prior tail (do return (ok, updated.val) :: (← trace next updated rest))
      rw [ih]
      cases trace next updated rest with
      | error => rfl
      | ok replies =>
        rw [attach, List.reverse_cons, List.append_assoc]
        rfl

def Independent (receive : Chunks → Status) : Prop :=
  ∀ a b : Chunks, a.flatten = b.flatten → receive a = receive b

def Accounted (receive : Chunks → Status) : Prop :=
  ∀ input : Chunks,
    let bytes := input.flatten
    let frames := (split bytes).1
    let pending := (split bytes).2
    let replies := specification 0 frames
    wire frames pending = bytes ∧
    report (receive input) = .ok (replies, pending) ∧
    replies.length = frames.length ∧
    bytes.length = pending.toList.length + 2 * replies.length ∧
    consistent (receive input)

def Contract (receive : Chunks → Status) : Prop :=
  Independent receive ∧ Accounted receive

theorem compose (next : Next) (meter : Meter.Contract next) :
    Contract (run next initial) := by
  refine ⟨independent next initial, ?_⟩
  intro input
  dsimp only
  have exactBytes := reconstruct input.flatten
  obtain ⟨traceOK, count⟩ := meter (split input.flatten).1
  refine ⟨exactBytes, ?_, count, ?_, ?_⟩
  · have eq := traceExact next 0 [] (split input.flatten).1 (split input.flatten).2
    rw [exactBytes, traceOK] at eq
    rw [flatten]
    exact eq
  · have eq := byteCount (split input.flatten).1 (split input.flatten).2
    rw [exactBytes] at eq
    rw [count]
    exact eq
  · rw [flatten]
    exact balanceExact next initial _ rfl

end Meter.Framing
