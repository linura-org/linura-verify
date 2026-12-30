import LogRetry

/- One writer assigns a unique command to each slot. Replicas receive
   commands independently and store them through the existing retry log. -/
namespace ReplicatedRetry
open PrefixLog LogRetry

structure Delivery where
  slot : Nat
  body : Payload
  attempt : Attempt
  reboot : Bool

structure Replica (α : Type) where
  log : Log
  value : α

variable {α : Type} (apply : α → Payload → α) (initial : α)

def restore (xs : Log) : Replica α := ⟨xs, xs.foldl apply initial⟩

def answer (xs : Log) (m : Delivery) : Reply :=
  (submit xs m.slot m.body m.attempt).1

-- The receiver never reads another replica or the reference history.
-- A restart loses all volatile state, including any result of applying a command.
def receive (s : Replica α) (m : Delivery) : Replica α :=
  let outcome := submit s.log m.slot m.body m.attempt
  let xs := observe outcome.2
  if m.reboot then restore apply initial xs
  else ⟨xs, if outcome.1 = .stored then apply s.value m.body else s.value⟩

def run (s : Replica α) (messages : List Delivery) :=
  messages.foldl (receive apply initial) s

theorem stored (xs : Log) (m : Delivery) :
    answer xs m = .stored ↔ m.slot = xs.length ∧ published m.attempt = true := by
  unfold answer submit
  split
  · rename_i h
    cases cut : m.attempt.cut <;> simp [h, published, cut]
  · rename_i h
    split <;> simp [h]
    split <;> simp

theorem effect (xs : Log) (m : Delivery) :
    step xs m.slot m.body m.attempt =
      if answer xs m = .stored then xs ++ [m.body] else xs := by
  by_cases next : m.slot = xs.length
  · rw [step, next, nextSlot]
    cases h : m.attempt.cut <;> simp [stored, expected, published, h, next, observe, committed]
    simpa using List.take_length (l := xs ++ [m.body])
  · rw [stale _ _ _ _ next]
    simp [stored, next]

-- A command influences the value exactly when it owns a newly published slot.
theorem one (xs : Log) (m : Delivery) :
    receive apply initial (restore apply initial xs) m =
      restore apply initial (step xs m.slot m.body m.attempt) := by
  change (if m.reboot then restore apply initial (step xs m.slot m.body m.attempt)
          else ⟨step xs m.slot m.body m.attempt,
            if answer xs m = .stored then apply (xs.foldl apply initial) m.body else xs.foldl apply initial⟩) = _
  rw [effect]
  by_cases h : answer xs m = .stored <;> simp [h, restore, List.foldl_append]

-- Authenticity is a premise on the network, not an oracle at the receiver.
def Issued (history : Log) (m : Delivery) := findSlot history m.slot = some m.body

private theorem next (xs tail : Log) :
    findSlot (xs ++ tail) xs.length = findSlot tail 0 := by
  induction xs with
  | nil => rfl
  | cons _ _ ih => exact ih

theorem keepsPrefix {history xs : Log} {m : Delivery} (prior : xs <+: history) (issued : Issued history m) :
    step xs m.slot m.body m.attempt <+: history := by
  rw [effect]
  split
  · rename_i h
    obtain ⟨tail, rfl⟩ := prior
    unfold Issued at issued
    rw [(stored xs m).mp h |>.1, next] at issued
    cases tail with
    | nil => contradiction
    | cons x rest =>
      have same : x = m.body := Option.some.inj issued
      exact ⟨rest, by simp [same]⟩
  · exact prior

theorem preserved {history xs : Log} (prior : xs <+: history) (messages : List Delivery)
    (auth : ∀ m ∈ messages, Issued history m) :
    ∃ ys : Log, xs <+: ys ∧ ys <+: history ∧
      run apply initial (restore apply initial xs) messages = restore apply initial ys := by
  induction messages generalizing xs with
  | nil => exact ⟨xs, ⟨[], by simp⟩, prior, rfl⟩
  | cons m rest ih =>
    have refined := keepsPrefix prior (auth m (by simp))
    have grew : xs <+: step xs m.slot m.body m.attempt := by
      rw [effect]
      split
      · exact ⟨[m.body], rfl⟩
      · exact ⟨[], by simp⟩
    obtain ⟨ys, more, valid, same⟩ := ih refined (fun n mem => auth n (List.mem_cons_of_mem _ mem))
    refine ⟨ys, grew.trans more, valid, ?_⟩
    rw [run, List.foldl_cons, one]
    exact same

end ReplicatedRetry
