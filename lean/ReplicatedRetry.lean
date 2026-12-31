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

-- Specialized list lemmas keep the transitive axiom audit within propext.
private theorem foldAppend {β : Type} (f : α → β → α) (a : α) (xs ys : List β) :
    (xs ++ ys).foldl f a = ys.foldl f (xs.foldl f a) := by
  induction xs generalizing a with
  | nil => rfl
  | cons _ _ ih => exact ih _

private theorem recoverPrefix {xs history : Log} (h : xs <+: history) :
    xs = history.take xs.length := by
  obtain ⟨suffix, rfl⟩ := h
  induction xs with
  | nil => rfl
  | cons x _ ih => exact congrArg (List.cons x) ih

-- A command influences the value exactly when it owns a newly published slot.
theorem one (xs : Log) (m : Delivery) :
    receive apply initial (restore apply initial xs) m =
      restore apply initial (step xs m.slot m.body m.attempt) := by
  change (if m.reboot then restore apply initial (step xs m.slot m.body m.attempt)
          else ⟨step xs m.slot m.body m.attempt,
            if answer xs m = .stored then apply (xs.foldl apply initial) m.body else xs.foldl apply initial⟩) = _
  rw [effect]
  by_cases reboot : m.reboot = true
  · rw [ite_eq_left reboot]
  rw [ite_eq_right reboot]
  by_cases h : answer xs m = .stored
  · rw [ite_eq_left h, ite_eq_left h]
    unfold restore
    rw [foldAppend]
    rfl
  · rw [ite_eq_right h, ite_eq_right h]
    rfl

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

theorem agreement {history left right : Log} (l : left <+: history) (r : right <+: history)
    (xs ys : List Delivery) (issuedLeft : ∀ m ∈ xs, Issued history m)
    (issuedRight : ∀ m ∈ ys, Issued history m)
    (same : (run apply initial (restore apply initial left) xs).log.length =
      (run apply initial (restore apply initial right) ys).log.length) :
    run apply initial (restore apply initial left) xs =
      run apply initial (restore apply initial right) ys := by
  obtain ⟨ls, _, hl, a⟩ := preserved apply initial l xs issuedLeft
  obtain ⟨rs, _, hr, b⟩ := preserved apply initial r ys issuedRight
  rw [a, b] at same ⊢
  change ls.length = rs.length at same
  have eq : ls = rs := (recoverPrefix hl).trans
    (by rw [same]; exact (recoverPrefix hr).symm)
  rw [eq]

-- Repair resends the writer's missing suffix in order. Each slot can have
-- its own finite sequence of failed writes, restarts and lost replies.
structure Try where
  attempt : Attempt
  reboot : Bool

abbrev Plan := Nat → List Try

def retry (slot : Nat) (body : Payload) (batch : List Try) : List Delivery :=
  batch.map fun t => ⟨slot, body, t.attempt, t.reboot⟩

theorem batchEffect (xs : Log) (slot : Nat) (body : Payload) (batch : List Try) :
    run apply initial (restore apply initial xs) (retry slot body batch) =
      restore apply initial (attempts xs slot body (batch.map Try.attempt)) := by
  induction batch generalizing xs with
  | nil => rfl
  | cons t ts ih =>
    rw [run, retry, List.map_cons, List.foldl_cons, one, List.map_cons, attempts]
    exact ih _

def resend (plan : Plan) : Nat → Log → List Delivery
  | _, [] => []
  | i, body :: tail => retry i body (plan i) ++ resend plan (i + 1) tail

def PublishedRange (plan : Plan) (first stop : Nat) :=
  ∀ i, first ≤ i → i < stop → ((plan i).map Try.attempt).any published = true

theorem catchUp (plan : Plan) (xs suffix : Log) (success : PublishedRange plan xs.length (xs ++ suffix).length) :
    run apply initial (restore apply initial xs) (resend plan xs.length suffix) =
      restore apply initial (xs ++ suffix) := by
  induction suffix generalizing xs with
  | nil => simp [resend, run]
  | cons body tail ih =>
    have storedHere := success xs.length (Nat.le_refl _) (by simp)
    rw [resend, run, foldAppend]
    change run apply initial (run apply initial _ (retry xs.length body (plan xs.length))) _ = _
    rw [batchEffect, once, ite_eq_left storedHere]
    have later : PublishedRange plan (xs ++ [body]).length (xs ++ [body] ++ tail).length := by
      intro i lo hi
      exact success i (Nat.le_trans (by simp) lo) (by simpa using hi)
    simpa using ih (xs ++ [body]) later

def repair (history : Log) (plan : Plan) (s : Replica α) : Replica α :=
  run apply initial s (resend plan s.log.length (history.drop s.log.length))

theorem convergence {history xs : Log} (prior : xs <+: history) (messages : List Delivery)
    (auth : ∀ m ∈ messages, Issued history m) (plan : Plan)
    (success : PublishedRange plan (run apply initial (restore apply initial xs) messages).log.length
      history.length) :
    repair apply initial history plan (run apply initial (restore apply initial xs) messages) =
      restore apply initial history := by
  obtain ⟨ys, _, valid, same⟩ := preserved apply initial prior messages auth
  have exactSuffix := List.prefix_iff_eq_append.mp valid
  rw [same] at success
  rw [same, repair]
  change run apply initial (restore apply initial ys) (resend plan ys.length (history.drop ys.length)) = _
  rw [catchUp _ _ _ _ _ (by rw [exactSuffix]; exact success), exactSuffix]

-- Diagnostic applicability of the theorem, checked separately from execution.
def applicable (history xs : Log) (messages : List Delivery) (plan : Plan) : Bool :=
  let first := (run apply initial (restore apply initial xs) messages).log.length
  decide (xs = history.take xs.length) &&
    messages.all (fun m => decide (findSlot history m.slot = some m.body)) &&
    (List.range history.length).all (fun i =>
      decide (i < first) || ((plan i).map Try.attempt).any published)

private theorem allMembers {β : Type} {xs : List β} {p : β → Bool}
    (h : xs.all p = true) (x : β) (mem : x ∈ xs) : p x = true := by
  induction xs with
  | nil => contradiction
  | cons y ys ih =>
    rw [List.all_cons, Bool.and_eq_true_iff] at h
    cases mem with
    | head => exact h.1
    | tail _ rest => exact ih h.2 rest

private theorem below {i n : Nat} (h : i < n) : i ∈ List.range n := by
  induction n with
  | zero => contradiction
  | succ n ih =>
    rw [List.range_succ, List.mem_append]
    rcases Nat.eq_or_lt_of_le (Nat.le_of_lt_succ h) with eq | lt
    · exact .inr (by rw [eq]; exact List.Mem.head _)
    · exact .inl (ih lt)

theorem checkedRepair (history xs : Log) (messages : List Delivery) (plan : Plan)
    (checked : applicable apply initial history xs messages plan = true) :
    repair apply initial history plan (run apply initial (restore apply initial xs) messages) =
      restore apply initial history := by
  simp only [applicable, Bool.and_eq_true_iff, decide_eq_true_iff] at checked
  obtain ⟨⟨prior, issued⟩, success⟩ := checked
  have good : xs <+: history := prior.symm ▸ List.take_prefix xs.length history
  have authentic : ∀ m ∈ messages, Issued history m := by
    intro m mem
    unfold Issued
    exact of_decide_eq_true (allMembers issued m mem)
  apply convergence apply initial good messages authentic
  intro i lo hi
  have progress := allMembers success i (below hi)
  rw [decide_eq_false (Nat.not_lt.mpr lo)] at progress
  exact progress

end ReplicatedRetry
