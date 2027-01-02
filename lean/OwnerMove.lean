import OwnerKernel

/- B1. Returning an owner from one buffer can feed a second push.
   If that push refuses the owner, restore the original occupied prefix. -/
namespace OwnerMove
open OwnedBuffer

inductive Outcome where
  | empty | full | moved
  deriving DecidableEq

structure Caller where
  fromEmpty : Bool
  toTarget : Bool
  restore : Bool
  onFull : Bool
  onMove : Bool
  deriving Lean.FromJson

structure Link where
  owner : OwnerProgram.Program
  caller : Caller

def accepts (p : Link) : Bool :=
  OwnerProgram.accepts p.owner && p.caller.fromEmpty && p.caller.toTarget &&
    p.caller.restore && p.caller.onFull && p.caller.onMove

theorem provider (p : Link) (ok : accepts p = true) : OwnerProgram.accepts p.owner = true := by
  simp only [accepts, Bool.and_eq_true] at ok
  exact ok.1.1.1.1.1

variable {α : Type} {a b : Nat}

structure Step (A B : Type) where
  outcome : Outcome
  source : A
  target : B

def Step.flip {A B} (s : Step A B) : Step B A := ⟨s.outcome, s.target, s.source⟩

-- Empty and full are normal outcomes. An unresolved link, failed access
-- or refusal during restoration is an interpretation failure.
def attempt (p : Link) (s : Store α a) (t : Store α b) :
    Option (Step (Store α a) (Store α b)) :=
  if !accepts p then none else
    (OwnerProgram.take p.owner s).bind fun taken =>
    match taken.returned with
    | none => some ⟨.empty, taken.buffer, t⟩
    | some x =>
      (OwnerProgram.give p.owner t x).bind fun given =>
      match given.returned with
      | none => some ⟨.moved, taken.buffer, given.buffer⟩
      | some y =>
        (OwnerProgram.give p.owner taken.buffer y).bind fun saved =>
        match saved.returned with
        | none => some ⟨.full, saved.buffer, given.buffer⟩
        | some _ => none

def spec (capacity : Nat) (xs ys : List α) : Step (List α) (List α) :=
  match xs with
  | [] => ⟨.empty, [], ys⟩
  | x :: rest =>
    if ys.length = capacity then ⟨.full, xs, ys⟩ else ⟨.moved, rest, x :: ys⟩

structure Matches (s : Step (Store α a) (Store α b)) (m : Step (List α) (List α)) : Prop where
  result : s.outcome = m.outcome
  left : Represents s.source m.source
  right : Represents s.target m.target

variable {s : Store α a} {t : Store α b} {xs ys : List α}

theorem correct (p : Link) (ok : accepts p = true) (hs : Represents s xs) (ht : Represents t ys) :
    ∃ r, attempt p s t = some r ∧ Matches r (spec b xs ys) := by
  have hp := provider p ok
  unfold attempt
  rw [ok, Bool.not_true, ite_eq_right Bool.false_ne_true, OwnerProgram.removal p.owner hp,
    Option.bind_some]
  cases xs with
  | nil =>
    rw [popEmpty s hs.size]
    exact ⟨_, rfl, rfl, hs, ht⟩
  | cons x xs =>
    obtain ⟨picked, rest⟩ := takes hs
    rw [picked]
    dsimp only
    rw [OwnerProgram.transfer p.owner hp, Option.bind_some]
    cases Nat.eq_or_lt_of_le t.fits with
    | inl full =>
      have room : (pop s).buffer.size < a := by
        rw [rest.size]
        exact Nat.le_trans (Nat.le_of_eq hs.size.symm) s.fits
      obtain ⟨returned, restored⟩ := OwnedBuffer.accepts rest x room
      rw [rejects t x full, spec, ite_eq_left (ht.size.symm.trans full)]
      dsimp only
      rw [OwnerProgram.transfer p.owner hp, Option.bind_some, returned]
      exact ⟨_, rfl, rfl, restored, ht⟩
    | inr room =>
      obtain ⟨consumed, after⟩ := OwnedBuffer.accepts ht x room
      rw [consumed, spec, ite_eq_right (Nat.ne_of_lt (ht.size ▸ room))]
      exact ⟨_, rfl, rfl, rest, after⟩

theorem owners (b : Nat) (xs ys : List α) :
    let r := spec b xs ys
    (r.source ++ r.target).Perm (xs ++ ys) := by
  cases xs with
  | nil => exact .refl _
  | cons x xs =>
    simp only [spec]
    split
    · exact .refl _
    · exact List.perm_middle

def route (p : Link) (forward : Bool) (s : Store α a) (t : Store α b) :=
  if forward then attempt p s t else (attempt p t s).map Step.flip

def model (a b : Nat) (forward : Bool) (xs ys : List α) :=
  if forward then spec b xs ys else (spec a ys xs).flip

theorem direction (p : Link) (ok : accepts p = true) (hs : Represents s xs) (ht : Represents t ys)
    (forward : Bool) :
    let m := model a b forward xs ys
    (∃ r, route p forward s t = some r ∧ Matches r m) ∧
      (m.source ++ m.target).Perm (xs ++ ys) := by
  cases forward with
  | true => exact ⟨correct p ok hs ht, owners b xs ys⟩
  | false =>
    obtain ⟨r, eq, h⟩ := correct p ok ht hs
    refine ⟨⟨r.flip, ?_, h.result, h.right, h.left⟩,
      List.perm_append_comm.trans ((owners a ys xs).trans List.perm_append_comm)⟩
    simp only [route, Bool.false_eq_true, ite_false, eq, Option.map_some]

-- A normal client can alternate directions, then destroy left before
-- right. Include every status in the observation, even after refusal.
def trace (p : Link) (s : Store α a) (t : Store α b) : List Bool → Option (List Outcome × List α)
  | [] => do
    let left ← OwnerProgram.drain p.owner s (s.size + 1)
    let right ← OwnerProgram.drain p.owner t (t.size + 1)
    return ([], left ++ right)
  | op :: ops =>
    (route p op s t).bind fun r =>
    (trace p r.source r.target ops).bind fun rest => some (r.outcome :: rest.1, rest.2)

def run (a b : Nat) (xs ys : List α) : List Bool → List Outcome × List α
  | [] => ([], xs ++ ys)
  | op :: ops =>
    let r := model a b op xs ys
    let rest := run a b r.source r.target ops
    (r.outcome :: rest.1, rest.2)

theorem history (p : Link) (ok : accepts p = true) (hs : Represents s xs) (ht : Represents t ys)
    (ops : List Bool) :
    trace p s t ops = some (run a b xs ys ops) ∧ (run a b xs ys ops).2.Perm (xs ++ ys) := by
  induction ops generalizing s t xs ys with
  | nil =>
    rw [trace, OwnerProgram.cleanupOrder _ (provider p ok) hs, OwnerProgram.cleanupOrder _ (provider p ok) ht]
    exact ⟨rfl, .refl _⟩
  | cons op ops ih =>
    obtain ⟨⟨r, eq, hr⟩, perm⟩ := direction p ok hs ht op
    obtain ⟨replay, all⟩ := ih hr.left hr.right
    refine ⟨?_, all.trans perm⟩
    rw [trace, run, eq, Option.bind_some, replay, Option.bind_some, hr.result]

theorem exactlyOnce (p : Link) (ok : accepts p = true) (hs : Represents s xs) (ht : Represents t ys)
    (ops : List Bool) (fresh : (xs ++ ys).Nodup) :
    ∃ results log, trace p s t ops = some (results, log) ∧ log.Nodup ∧
      ∀ x, x ∈ log ↔ x ∈ xs ++ ys := by
  obtain ⟨eq, perm⟩ := history p ok hs ht ops
  exact ⟨_, _, eq, distinct perm.symm fresh, fun _ => perm.mem_iff⟩

end OwnerMove

open Lean
run_cmd do
  for root in [``OwnerMove.accepts, ``OwnerMove.correct, ``OwnerMove.direction,
      ``OwnerMove.history, ``OwnerMove.exactlyOnce] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"
