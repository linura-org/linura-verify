import FifoHistory

/- C5. Project one producer and one consumer onto their atomic payload
   accesses. Round i writes version i+1. Version zero is the initial value.
   The ready and free counters are separate, generation-matched atomics. -/
namespace QueuePublication

structure Order where
  releaseReady : Bool
  acquireReady : Bool
  releaseFree : Bool
  acquireFree : Bool
  deriving Lean.FromJson

def forward (o : Order) := o.releaseReady && o.acquireReady
def reverseEdge (o : Order) := o.releaseFree && o.acquireFree

inductive Access where
  | write (round : Nat)
  | read (round : Nat)

open Access

-- The two cross-thread constructors contract the program-order edges on
-- either side of a release/acquire handoff reading the exact generation.
inductive HB (o : Order) : Access → Access → Prop where
  | producer {i j} : i < j → HB o (write i) (write j)
  | consumer {i j} : i < j → HB o (read i) (read j)
  | ready {i} : forward o = true → HB o (write i) (read i)
  | reuse {i} : reverseEdge o = true → HB o (read i) (write (i+1))
  | trans {a b c} : HB o a b → HB o b c → HB o a c

def path (o : Order) : Access → Access → Prop
  | .write i, .write j | .read i, .read j => i < j
  | .write i, .read j => forward o = true ∧ i ≤ j
  | .read i, .write j => reverseEdge o = true ∧ i < j

variable {o : Order} {i j n v : Nat}

theorem reachable {a b : Access} (h : HB o a b) : path o a b := by
  induction h with
  | producer p | consumer p => exact p
  | ready p => exact ⟨p, Nat.le_refl _⟩
  | reuse p => exact ⟨p, Nat.lt_succ_self _⟩
  | @trans a b c _ _ left right =>
    cases a <;> cases b <;> cases c <;> simp only [path] at *
    · exact Nat.lt_trans left right
    · exact ⟨right.1, Nat.le_trans (Nat.le_of_lt left) right.2⟩
    · exact Nat.lt_of_le_of_lt left.2 right.2
    · exact ⟨left.1, Nat.le_trans left.2 (Nat.le_of_lt right)⟩
    · exact ⟨left.1, Nat.lt_trans left.2 right⟩
    · exact Nat.lt_of_lt_of_le left.2 right.2
    · exact ⟨right.1, Nat.lt_trans left right.2⟩
    · exact Nat.lt_trans left right

-- Atomic coherence relative to all payload writes in producer order.
def Coherent (o : Order) (n i v : Nat) : Prop :=
  i < n ∧ v ≤ n ∧
  (∀ j, j < n → HB o (write j) (read i) → j+1 ≤ v) ∧
  (∀ j, j < n → HB o (read i) (write j) → v ≤ j)

def Allowed (o : Order) (n i v : Nat) : Prop :=
  i < n ∧ v ≤ n ∧ (forward o = true → i+1 ≤ v) ∧ (reverseEdge o = true → v ≤ i+1)

instance (o : Order) (n i v : Nat) : Decidable (Allowed o n i v) := by
  unfold Allowed
  infer_instance

theorem exactBounds : Coherent o n i v ↔ Allowed o n i v := by
  constructor
  · rintro ⟨inside, maxVersion, lower, upper⟩
    refine ⟨inside, maxVersion, fun h => lower i inside (.ready h), ?_⟩
    intro h
    rcases Nat.eq_or_lt_of_le inside with final | more
    · exact Nat.le_trans maxVersion (Nat.le_of_eq final.symm)
    · exact upper (i+1) more (.reuse h)
  · rintro ⟨inside, maxVersion, lower, upper⟩
    refine ⟨inside, maxVersion, ?_, ?_⟩
    · intro k _ h
      obtain ⟨edge, earlier⟩ := reachable h
      exact Nat.le_trans (Nat.succ_le_succ earlier) (lower edge)
    · intro k _ h
      obtain ⟨edge, later⟩ := reachable h
      exact Nat.le_trans (upper edge) later

theorem fresh (publish : forward o = true) (reuse : reverseEdge o = true)
    (ok : Coherent o n i v) : v = i+1 := by
  obtain ⟨_, _, lower, upper⟩ := exactBounds.mp ok
  exact Nat.le_antisymm (upper reuse) (lower publish)

/-- Uniform per-read freshness requires both handoffs. Missing publication
admits the initial version and missing reuse admits the next version. -/
theorem freshnessIff (o : Order) :
    (∀ n i v, Coherent o n i v → v = i + 1) ↔
      forward o = true ∧ reverseEdge o = true := by
  constructor
  · intro all
    constructor
    · apply Decidable.byContradiction
      intro absent
      have witness : Coherent o 1 0 0 := exactBounds.mpr
        ⟨by decide, by decide, fun h => False.elim (absent h), fun _ => by decide⟩
      exact Nat.zero_ne_one (all _ _ _ witness)
    · apply Decidable.byContradiction
      intro absent
      have witness : Coherent o 2 0 2 := exactBounds.mpr
        ⟨by decide, by decide, fun _ => by decide, fun h => False.elim (absent h)⟩
      exact (by decide : 2 ≠ 1) (all _ _ _ witness)
  · rintro ⟨publish, reuse⟩ _ _ _ ok
    exact fresh publish reuse ok

-- A canonical order for completed rounds. These are synthetic C1 intervals,
-- not measurements of invocation or response times on either thread.
def calls (value seen : Nat → Nat) (k : Nat) : Nat → List FifoHistory.Call
  | 0 => []
  | count + 1 =>
    ⟨2*k, 0, 4*k, 4*k+1, .push (value (k+1)) true⟩ ::
    ⟨2*k+1, 1, 4*k+2, 4*k+3, .pop (some (value (seen k)))⟩ ::
    calls value seen (k+1) count

theorem projected (value seen : Nat → Nat) (publish : forward o = true)
    (reuse : reverseEdge o = true) (valid : ∀ k, k < n → Coherent o n k (seen k))
    (start count : Nat) (room : start+count ≤ n) :
    FifoHistory.Run 1 [] (calls value seen start count) [] := by
  induction count generalizing start with
  | zero => exact .nil
  | succ k ih =>
    have inside : start < n :=
      Nat.lt_of_lt_of_le (Nat.lt_add_of_pos_right (Nat.zero_lt_succ k)) room
    rw [calls, fresh publish reuse (valid start inside)]
    exact .cons (.push (by decide)) (.cons .pop (ih (start+1) (by
      change start.succ + k ≤ n
      rw [Nat.succ_add]
      exact room)))

structure Trial where
  order : Order
  items : List Nat    -- initial value followed by the producer stream
  ready : List Nat    -- generation observed by consumer
  free : List Nat     -- generation observed by producer (initially zero)
  versions : List Nat -- generation of the observed payload
  deriving Lean.FromJson

namespace Trial

def rounds (t : Trial) := t.versions.length
def atOrZero : List Nat → Nat → Nat
  | [], _ => 0
  | x :: _, 0 => x
  | _ :: xs, k+1 => atOrZero xs k

def value (t : Trial) (k : Nat) := atOrZero t.items k
def seen (t : Trial) (k : Nat) := atOrZero t.versions k

def matched (t : Trial) : Bool :=
  t.items.length == t.rounds + 1 && t.free == List.range t.rounds &&
  t.ready == (List.range t.rounds).map Nat.succ &&
  t.versions.all (fun v => v ≤ t.rounds)

-- Include read-read coherence of successive payload observations.
def monotone (last : Nat) : List Nat → Bool
  | [] => true
  | v :: vs => decide (last ≤ v) && monotone v vs

def checkReads (t : Trial) : Nat → Bool
  | 0 => true
  | k + 1 => checkReads t k && decide (Allowed t.order t.rounds k (t.seen k))

theorem checked (t : Trial) (m : Nat) (ok : t.checkReads m = true)
    (k : Nat) (hk : k < m) : Coherent t.order t.rounds k (t.seen k) := by
  induction m with
  | zero => exact False.elim (Nat.not_lt_zero _ hk)
  | succ m ih =>
    rw [checkReads] at ok
    obtain ⟨prior, last⟩ := Bool.and_eq_true_iff.mp ok
    rcases Nat.eq_or_lt_of_le (Nat.le_of_lt_succ hk) with eq | lt
    · rw [eq]
      exact exactBounds.mpr (of_decide_eq_true last)
    · exact ih prior lt

def consistent (t : Trial) : Bool :=
  monotone 0 t.versions && t.checkReads t.rounds

def check (t : Trial) : String :=
  if !t.matched then "invalid"
  else if !t.consistent then "forbidden"
  else if FifoHistory.replay 1 [] (calls t.value t.seen 0 t.rounds) != some [] then "violation"
  else if t.versions == t.ready then "fresh"
  else "alias"

theorem replay (t : Trial) (publish : forward t.order = true)
    (reuse : reverseEdge t.order = true) (ok : t.consistent = true) :
    FifoHistory.replay 1 [] (calls t.value t.seen 0 t.rounds) = some [] := by
  apply FifoHistory.replayExact.mpr
  apply projected t.value t.seen publish reuse (n := t.rounds) _ 0 t.rounds
    (by rw [Nat.zero_add]; exact Nat.le_refl _)
  exact checked t t.rounds (Bool.and_eq_true_iff.mp ok).2

end Trial

-- Removing one half of either handoff admits a non-current version.
theorem stale : Coherent ⟨true, false, true, true⟩ 1 0 0 :=
  exactBounds.mpr (by decide)

theorem overwrite : Coherent ⟨true, true, false, true⟩ 2 0 2 :=
  exactBounds.mpr (by decide)

end QueuePublication
