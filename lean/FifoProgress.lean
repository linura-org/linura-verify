import FifoHistory

namespace FifoProgress
open FifoHistory

/-- One abstract scheduler choice. A service tick runs one atomic dequeue,
    including an empty observation if no item is waiting. -/
inductive Tick where
  | idle
  | offer (item : Nat)
  | service
  deriving DecidableEq, Lean.FromJson

structure State where
  queue : List Nat
  popped : Nat

def action (capacity : Nat) (s : State) : Tick → Option Action
  | .idle => none
  | .offer x => some (.push x (decide (s.queue.length < capacity)))
  | .service => some (.pop s.queue.head?)

def advance (capacity : Nat) (s : State) : Tick → State
  | .idle => s
  | .offer x => if s.queue.length < capacity then { s with queue := s.queue ++ [x] } else s
  | .service => match s.queue with
    | [] => s
    | _ :: xs => ⟨xs, s.popped + 1⟩

theorem refines (cap : Nat) (s : State) (tick : Tick) (fit : s.queue.length ≤ cap) :
    (advance cap s tick).queue.length ≤ cap ∧
    match action cap s tick with
    | none => advance cap s tick = s
    | some a => Step cap s.queue a (advance cap s tick).queue := by
  cases tick with
  | idle => exact ⟨fit, rfl⟩
  | offer x =>
    cases Nat.eq_or_lt_of_le fit with
    | inl full =>
      have no := Nat.not_lt_of_ge (Nat.le_of_eq full.symm)
      rw [advance, action, ite_eq_right no, decide_eq_false no]
      exact ⟨fit, .full full⟩
    | inr space =>
      rw [advance, action, ite_eq_left space, decide_eq_true space]
      refine ⟨?_, .push space⟩
      dsimp only
      rw [List.length_append]
      exact space
  | service =>
    obtain ⟨q, count⟩ := s
    cases q with
    | nil => exact ⟨fit, .empty⟩
    | cons => exact ⟨Nat.le_of_succ_le fit, .pop⟩

abbrev Clock := Nat → Tick

structure Machine where
  capacity : Nat
  seed : List Nat
  clock : Clock

def state (m : Machine) : Nat → State
  | 0 => ⟨m.seed, 0⟩
  | t + 1 => advance m.capacity (state m t) (m.clock t)

theorem bounded (m : Machine) (initial : m.seed.length ≤ m.capacity) (t : Nat) :
    (state m t).queue.length ≤ m.capacity := by
  induction t with
  | zero => exact initial
  | succ t ih => exact (refines _ _ _ ih).1

/-- Every full window of k ticks through the exclusive horizon includes
    a service attempt. The premise inspects no responses or queue state. -/
def Service (clock : Clock) (k horizon : Nat) : Prop :=
  ∀ t, t + k ≤ horizon → ∃ d < k, clock (t + d) = .service

def first (clock : Clock) (t : Nat) : Nat → Option Nat
  | 0 => none
  | k + 1 =>
    match first clock t k with
    | some d => some d
    | none => if clock (t + k) = .service then some k else none

theorem firstExact (clock : Clock) (t k : Nat) :
    match first clock t k with
    | none => ∀ i < k, clock (t + i) ≠ .service
    | some d => d < k ∧ clock (t + d) = .service ∧ ∀ i < d, clock (t + i) ≠ .service := by
  induction k with
  | zero => exact fun _ h => False.elim (Nat.not_lt_zero _ h)
  | succ k ih =>
    rw [first]
    cases h : first clock t k <;> rw [h] at ih
    · dsimp only
      by_cases last : clock (t + k) = .service
      · rw [ite_eq_left last]; exact ⟨Nat.lt_succ_self k, by assumption, ih⟩
      · rw [ite_eq_right last]
        intro i hi
        cases Nat.lt_or_eq_of_le (Nat.le_of_lt_succ hi) with
        | inl lt => exact ih i lt
        | inr eq => exact eq.symm ▸ last
    · exact ⟨Nat.lt_succ_of_lt ih.1, ih.2⟩

private theorem next (clock : Clock) (t k : Nat) :
    (first clock t k).isSome = true ↔ ∃ d < k, clock (t + d) = .service := by
  have h := firstExact clock t k
  cases eq : first clock t k <;> rw [eq] at h
  · exact ⟨fun no => by contradiction, fun ⟨d, lt, yes⟩ => False.elim (h d lt yes)⟩
  · exact ⟨fun _ => ⟨_, h.1, h.2.1⟩, fun _ => rfl⟩

def windows (clock : Clock) (k : Nat) : Nat → Bool
  | 0 => true
  | n + 1 => (first clock n k).isSome && windows clock k n

private theorem windowsExact (clock : Clock) (k n : Nat) :
    windows clock k n = true ↔ ∀ t < n, ∃ d < k, clock (t + d) = .service := by
  induction n with
  | zero => exact ⟨fun _ _ h => False.elim (Nat.not_lt_zero _ h), fun _ => rfl⟩
  | succ n ih =>
    rw [windows, Bool.and_eq_true_iff, next, ih]
    constructor
    · intro ok t ht
      cases Nat.lt_or_eq_of_le (Nat.le_of_lt_succ ht) with
      | inl lt => exact ok.2 t lt
      | inr eq => exact eq.symm ▸ ok.1
    · exact fun h => ⟨h n (Nat.lt_succ_self _), fun i lt => h i (Nat.lt_succ_of_lt lt)⟩

def check (clock : Clock) (k horizon : Nat) : Bool :=
  windows clock k (horizon + 1 - k)

theorem checkExact (clock : Clock) (k horizon : Nat) :
    check clock k horizon = true ↔ Service clock k horizon := by
  rw [check, windowsExact]
  exact ⟨fun h t ht => h t (Nat.lt_sub_iff_add_lt.mpr (Nat.lt_succ_of_le ht)),
    fun h t ht => h t (Nat.le_of_lt_succ (Nat.lt_sub_iff_add_lt.mp ht))⟩

/-- Intervening offers can append but cannot overtake the current prefix. -/
theorem waiting (m : Machine) (t d : Nat) (front rest : List Nat)
    (start : (state m t).queue = front ++ rest)
    (quiet : ∀ i < d, m.clock (t + i) ≠ .service) :
    (state m (t + d)).popped = (state m t).popped ∧
    ∃ tail, (state m (t + d)).queue = front ++ tail := by
  induction d with
  | zero => exact ⟨rfl, rest, start⟩
  | succ d ih =>
    obtain ⟨same, tail, kept⟩ := ih (fun i lt => quiet i (Nat.lt_succ_of_lt lt))
    rw [Nat.add_succ, state]
    cases ev : m.clock (t + d) with
    | service => exact False.elim (quiet d (Nat.lt_succ_self _) ev)
    | idle => exact ⟨same, tail, kept⟩
    | offer x =>
      rw [advance]
      by_cases space : (state m (t + d)).queue.length < m.capacity
      · rw [ite_eq_left space]
        refine ⟨same, tail ++ [x], ?_⟩
        dsimp only
        rw [kept, List.append_assoc]
      · rw [ite_eq_right space]
        exact ⟨same, tail, kept⟩

/-- Identify the occurrence by its zero-based successful removal rank.
    A matching value from an earlier push is insufficient. -/
def Delivered (m : Machine) (rank x tick : Nat) : Prop :=
  (state m tick).popped = rank ∧
  action m.capacity (state m tick) (m.clock tick) = some (.pop (some x)) ∧
  (state m (tick + 1)).popped = rank + 1

private theorem opportunity {clock : Clock} {k t : Nat}
    (within : ∃ d < k, clock (t + d) = .service) :
    ∃ d < k, clock (t + d) = .service ∧ ∀ i < d, clock (t + i) ≠ .service := by
  have scheduled := (next clock t k).mpr within
  have h := firstExact clock t k
  cases eq : first clock t k <;> rw [eq] at h scheduled
  · contradiction
  · exact ⟨_, h⟩

theorem progress (m : Machine) (k horizon : Nat)
    (ahead : List Nat) (x : Nat) (behind : List Nat) (t : Nat)
    (service : ∀ s, t ≤ s → s + k ≤ horizon → ∃ d < k, m.clock (s + d) = .service)
    (pending : (state m t).queue = ahead ++ x :: behind)
    (enough : t + (ahead.length + 1) * k ≤ horizon) :
    ∃ u, t ≤ u ∧ u < horizon ∧ Delivered m ((state m t).popped + ahead.length) x u := by
  induction ahead generalizing t behind with
  | nil =>
    rw [List.length_nil, Nat.one_mul] at enough
    obtain ⟨d, h⟩ := opportunity (service t (Nat.le_refl _) enough)
    obtain ⟨count, tail, queue⟩ := waiting m t d [x] behind pending h.2.2
    refine ⟨t + d, Nat.le_add_right _ _, Nat.lt_of_lt_of_le (Nat.add_lt_add_left h.1 t) enough,
      count, ?_, ?_⟩
    · rw [h.2.1, action, queue]; rfl
    · rw [state, h.2.1, advance, queue]; exact congrArg Nat.succ count
  | cons y ys ih =>
    rw [List.length_cons, Nat.succ_mul, Nat.add_comm (_ * k) k, ← Nat.add_assoc] at enough
    obtain ⟨d, h⟩ := opportunity (service t (Nat.le_refl _)
      (Nat.le_trans (Nat.le_add_right _ _) enough))
    obtain ⟨count, tail, queue⟩ := waiting m t d (y :: ys ++ [x]) behind
      (by rw [List.append_assoc]; exact pending) h.2.2
    have later : t + d + 1 ≤ t + k := Nat.add_le_add_left h.1 t
    have moved : state m (t + d + 1) = ⟨ys ++ x :: tail, (state m t).popped + 1⟩ := by
      rw [state, h.2.1, advance, queue, count, List.cons_append, List.cons_append, List.append_assoc]
      rfl
    have laterStart : t ≤ t + d + 1 := Nat.le_trans (Nat.le_add_right t d) (Nat.le_succ _)
    obtain ⟨u, after, endAt, delivered⟩ := ih tail (t + d + 1)
      (fun s hs => service s (Nat.le_trans laterStart hs)) (by rw [moved])
      (Nat.le_trans (Nat.add_le_add_right later _) enough)
    refine ⟨u, Nat.le_trans laterStart after, endAt, ?_⟩
    rw [moved] at delivered
    dsimp only at delivered
    rw [Nat.add_assoc, Nat.add_comm 1] at delivered
    exact delivered

/-- Check only windows after admission, including when k = 1. -/
theorem afterPush (m : Machine) (k t x : Nat)
    (regular : ∀ s, t < s → ∃ d < k, m.clock (s + d) = .service)
    (accepted : action m.capacity (state m t) (m.clock t) = some (.push x true)) :
    ∃ u, t < u ∧ u ≤ t + m.capacity * k ∧
      Delivered m ((state m t).popped + (state m t).queue.length) x u := by
  cases ev : m.clock t <;> rw [ev, action] at accepted
  · contradiction
  · rename_i y
    obtain ⟨same, fits⟩ := Action.push.inj (Option.some.inj accepted)
    subst y
    have space := of_decide_eq_true fits
    have moved : state m (t + 1) = { state m t with queue := (state m t).queue ++ [x] } := by
      rw [state, ev, advance, ite_eq_left space]
    obtain ⟨u, after, endAt, delivered⟩ :=
      progress m k (t + 1 + m.capacity * k) (state m t).queue x [] (t + 1)
        (fun s later _ => regular s later) (by rw [moved])
        (Nat.add_le_add_left (Nat.mul_le_mul_right k space) _)
    rw [Nat.add_assoc, Nat.add_comm 1, ← Nat.add_assoc] at endAt
    rw [moved] at delivered
    exact ⟨u, after, Nat.le_of_lt_succ endAt, delivered⟩
  · cases accepted

theorem monitored (m : Machine) (k horizon : Nat) (ahead : List Nat) (x : Nat)
    (pending : m.seed = ahead ++ [x]) (observed : check m.clock k horizon = true)
    (enough : (ahead.length + 1) * k ≤ horizon) :
    ∃ u < horizon, Delivered m ahead.length x u := by
  have service := (checkExact ..).mp observed
  obtain ⟨u, _, lt, done⟩ := progress m k horizon ahead x [] 0
    (fun s _ => service s) pending (by rw [Nat.zero_add]; exact enough)
  change Delivered m (0 + ahead.length) x u at done
  rw [Nat.zero_add] at done
  exact ⟨u, lt, done⟩

/-- Feasible transitions and a busy producer alone provide no progress. -/
def starved (x : Nat) : Machine := ⟨1, [x], fun _ => .offer x⟩

theorem starvation (x t : Nat) :
    state (starved x) t = ⟨[x], 0⟩ ∧ ¬ Delivered (starved x) 0 x t := by
  have stuck : state (starved x) t = ⟨[x], 0⟩ := by
    induction t with
    | zero => rfl
    | succ t ih => rw [state, ih]; rfl
  exact ⟨stuck, fun h => by cases h.2.1⟩

end FifoProgress
