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

end QueuePublication
