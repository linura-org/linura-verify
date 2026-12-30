import PrefixLog

namespace LogRetry
open PrefixLog

/-- Single writer. One durable slot per request, including an empty payload. -/
abbrev Payload := List Nat
abbrev Log := List Payload

inductive Reply where
  | stored | pending | duplicate | conflict | gap
  deriving DecidableEq, Repr

structure Attempt where
  cut : Cut
  restarts : List Nat

def findSlot : Log → Nat → Option Payload
  | [], _ => none
  | x :: _, 0 => some x
  | _ :: xs, i+1 => findSlot xs i

private theorem longer (xs tail : Log) (body : Payload) :
    xs.length ≠ (xs ++ body :: tail).length := by
  rw [List.length_append, List.length_cons]
  exact Nat.ne_of_lt (Nat.lt_add_of_pos_right (Nat.zero_lt_succ _))

def submit (xs : Log) (slot : Nat) (body : Payload) (a : Attempt) : Reply × Disk Payload :=
  if slot = xs.length then
    let disk := recover (restart (append xs [body] a.cut) a.restarts)
    (match a.cut with | .published => .stored | .during _ => .pending, disk)
  else
    match findSlot xs slot with
    | none => (.gap, committed xs)
    | some saved => (if saved = body then .duplicate else .conflict, committed xs)

def step (xs : Log) (slot : Nat) (body : Payload) (a : Attempt) : Log :=
  observe (submit xs slot body a).2

def attempts (xs : Log) (slot : Nat) (body : Payload) : List Attempt → Log
  | [] => xs
  | a :: rest => attempts (step xs slot body a) slot body rest

theorem nextSlot (xs : Log) (body : Payload) (a : Attempt) :
    (submit xs xs.length body a).2 = committed (expected xs [body] a.cut) := by
  simp [submit, atomicAppend]

theorem stale (xs : Log) (slot : Nat) (body : Payload) (a : Attempt) (h : slot ≠ xs.length) :
    step xs slot body a = xs := by
  unfold step submit
  rw [ite_eq_right h]
  split <;> simp [observe, committed]

theorem replay (xs tail : Log) (body sent : Payload) (a : Attempt) :
    submit (xs ++ body :: tail) xs.length sent a =
      (if body = sent then .duplicate else .conflict, committed (xs ++ body :: tail)) := by
  have position : ∀ prior : Log, findSlot (prior ++ body :: tail) prior.length = some body := by
    intro prior
    induction prior with
    | nil => rfl
    | cons x ys ih => exact ih
  have h : xs.length ≠ (xs ++ body :: tail).length := longer _ _ _
  unfold submit
  rw [ite_eq_right h, position]

theorem unchanged (xs : Log) (slot : Nat) (body : Payload) (history : List Attempt)
    (h : slot ≠ xs.length) : attempts xs slot body history = xs := by
  induction history with
  | nil => rfl
  | cons a rest ih => rw [attempts, stale xs slot body a h, ih]

def published (a : Attempt) := match a.cut with | .published => true | .during _ => false

theorem once (xs : Log) (body : Payload) (history : List Attempt) :
    attempts xs xs.length body history = if history.any published then xs ++ [body] else xs := by
  induction history with
  | nil => rfl
  | cons a rest ih =>
    rw [attempts, step, nextSlot]
    have visible (log : Log) : observe (committed log) = log := by simp [observe, committed]
    rw [visible]
    cases a with
    | mk cut restarts =>
      cases cut with
      | during n => exact ih
      | published =>
        have h : xs.length ≠ (xs ++ [body]).length := longer _ _ _
        exact unchanged _ _ _ _ h

end LogRetry
