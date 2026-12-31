import FifoHistory

/- C4. One attempt has at most one cancellation. Every attempt is settled.
   The trace supplies the actual atomic queue turns, not a proposed order. -/
namespace FifoCancellation
open FifoHistory

structure Attempt where
  id : Nat
  thread : Nat
  start : Nat
  finish : Nat
  item : Option Nat
  cancel : Option Nat
  turn : Option Nat
  reply : Option Action
  deriving Lean.FromJson

def Attempt.completed (x : Attempt) (a : Action) : Call :=
  ⟨x.id, x.thread, x.start, x.finish, a⟩

def Attempt.delivered (x : Attempt) : Option Call := x.reply.map x.completed

def matchesRequest : Option Nat → Action → Bool
  | some item, .push value _ => decide (item = value)
  | none, .pop _ => true
  | none, .push _ _ => false
  | some _, .pop _ => false

-- A cancellation acknowledged before execution cannot have a reply.
-- A cancellation after execution cannot withdraw even a failed operation.
inductive Settled (x : Attempt) : Prop where
  | withdrawn (t : Nat) : x.cancel = some t → x.turn = none → x.reply = none → Settled x
  | returned (t : Nat) (a : Action) : x.turn = some t → x.reply = some a →
      matchesRequest x.item a = true → (∀ c ∈ x.cancel, t < c) → Settled x

def settled (x : Attempt) : Bool :=
  match x.turn, x.reply with
  | none, none => x.cancel.isSome
  | some t, some a => matchesRequest x.item a && x.cancel.all (fun c => decide (t < c))
  | some _, none => false
  | none, some _ => false

theorem settledExact (x : Attempt) : settled x = true ↔ Settled x := by
  constructor
  · intro ok
    unfold settled at ok
    split at ok
    · rename_i hturn hreply
      cases hc : x.cancel with
      | none => rw [hc] at ok; contradiction
      | some t => exact .withdrawn t hc hturn hreply
    · rename_i t a ht ha
      obtain ⟨matchOk, cancels⟩ := Bool.and_eq_true_iff.mp ok
      refine .returned t a ht ha matchOk ?_
      intro c hc
      change x.cancel = some c at hc
      rw [hc] at cancels
      exact of_decide_eq_true cancels
    · contradiction
    · contradiction
  · intro h
    cases h with
    | withdrawn t hc ht hr => unfold settled; rw [hc, ht, hr]; rfl
    | returned t a ht hr ok later =>
      cases hc : x.cancel with
      | none => unfold settled; rw [hc, ht, hr]; exact Bool.and_eq_true_iff.mpr ⟨ok, rfl⟩
      | some c =>
        have lt := later c hc
        unfold settled
        rw [hc, ht, hr]
        exact Bool.and_eq_true_iff.mpr ⟨ok, decide_eq_true lt⟩

def Attempt.times (x : Attempt) := [x.start, x.finish] ++ x.cancel.toList ++ x.turn.toList

def bracketed (x : Attempt) : Prop :=
  x.start < x.finish ∧ (∀ t ∈ x.cancel, x.start < t ∧ t < x.finish) ∧
    (∀ t ∈ x.turn, x.start < t ∧ t < x.finish)

def compatible (x y : Attempt) : Prop :=
  (x.thread ≠ y.thread ∨ x.finish < y.start ∨ y.finish < x.start) ∧
  (∀ a ∈ x.turn, ∀ b ∈ y.turn, a < b)

instance (x : Attempt) : Decidable (bracketed x) := by
  unfold bracketed
  infer_instance

instance (x y : Attempt) : Decidable (compatible x y) := by
  unfold compatible
  infer_instance

def Timed (xs : List Attempt) : Prop :=
  (xs.map Attempt.id).Nodup ∧ (xs.flatMap Attempt.times).Nodup ∧
  xs.all (fun x => decide (bracketed x)) = true ∧ xs.Pairwise compatible

instance (xs : List Attempt) : Decidable (Timed xs) := by unfold Timed; infer_instance

def project (xs : List Attempt) := xs.filterMap Attempt.delivered

def History (cap : Nat) (xs : List Attempt) (q : List Nat) : Prop :=
  Timed xs ∧ (∀ x ∈ xs, Settled x) ∧ valid cap (project xs) ∧ RealTime (project xs) ∧
    Run cap [] (project xs) q

def check (cap : Nat) (xs : List Attempt) : Option (List Nat) :=
  if Timed xs ∧ (∀ x ∈ xs, settled x = true) ∧ valid cap (project xs) ∧ RealTime (project xs) then
    replay cap [] (project xs)
  else none

variable {cap : Nat} {xs : List Attempt} {q : List Nat}

theorem exactCheck : check cap xs = some q ↔ History cap xs q := by
  unfold check
  constructor
  · intro h
    split at h
    · rename_i good
      exact ⟨good.1, fun x hx => (settledExact x).mp (good.2.1 x hx),
        good.2.2.1, good.2.2.2, replayExact.mp h⟩
    · contradiction
  · rintro ⟨clock, done, well, rt, run⟩
    have good : ∀ x ∈ xs, settled x = true := fun x hx => (settledExact x).mpr (done x hx)
    rw [ite_eq_left (And.intro clock ⟨good, well, rt⟩)]
    exact replayExact.mpr run

theorem canceled {x : Attempt} (ok : check cap xs = some q) (hx : x ∈ xs)
    (cancel : x.cancel = some t) (early : ∀ a ∈ x.turn, t < a) :
    x.turn = none ∧ x.delivered = none := by
  cases (exactCheck.mp ok).2.1 x hx with
  | withdrawn _ _ ht hr => exact ⟨ht, by simp [Attempt.delivered, hr]⟩
  | returned a _ ht _ _ later => exact (Nat.lt_asymm (early a ht) (later t cancel)).elim

private theorem inProjection {x : Attempt} {c : Call} (hx : x ∈ xs) (h : x.delivered = some c) :
    c ∈ project xs := by
  induction xs with
  | nil => cases hx
  | cons y ys ih =>
    unfold project
    rw [List.filterMap_cons]
    cases hx with
    | head => rw [h]; exact .head _
    | tail _ hy =>
      cases y.delivered with
      | none => exact ih hy
      | some a => exact .tail _ (ih hy)

theorem retained {x : Attempt} (ok : check cap xs = some q) (hx : x ∈ xs)
    (turn : x.turn = some t) :
    ∃ a, x.reply = some a ∧ x.completed a ∈ project xs ∧ ∀ c ∈ x.cancel, t < c := by
  cases (exactCheck.mp ok).2.1 x hx with
  | withdrawn _ _ ht _ => rw [ht] at turn; contradiction
  | returned a r ht hr _ later =>
    rw [ht] at turn
    cases Option.some.inj turn
    exact ⟨r, hr, inProjection hx (by unfold Attempt.delivered; rw [hr]; rfl), later⟩

theorem linearizable (ok : check cap xs = some q) : Linearizable cap (project xs) := by
  obtain ⟨_, _, well, rt, run⟩ := exactCheck.mp ok
  exact ⟨well, _, q, .refl _, rt, run⟩

theorem conservation (ok : check cap xs = some q) :
    q.length ≤ cap ∧ (project xs).filterMap (inserted ∘ Call.action) =
      (project xs).filterMap (removed ∘ Call.action) ++ q := by
  have run := (exactCheck.mp ok).2.2.2.2
  exact ⟨bounded run (Nat.zero_le _), fifo run⟩

end FifoCancellation
