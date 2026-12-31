import Meter

namespace Meter.Monitor
open M0

/-- Abstract samples at a single atomic use. A restart always issues reset. -/
inductive Action where
  | restart (expires : Nat)
  | send (sequence : Nat) (frame : Frame)

structure Attempt where
  epoch : Nat
  tick : Nat
  granted : Bool
  ready : Bool
  action : Action

structure Gate where
  epoch : Nat
  tick : Nat
  expires : Nat
  sequence : Nat

def initial : Gate := ⟨0, 0, 0, 0⟩

def Permitted (g : Gate) (a : Attempt) : Prop :=
  g.tick ≤ a.tick ∧ a.granted = true ∧ a.ready = true ∧
  match a.action with
  | .restart deadline => g.epoch < a.epoch ∧ a.tick < deadline
  | .send n _ => g.epoch = a.epoch ∧ n = g.sequence ∧ a.tick < g.expires

abbrev Rule := Gate → Attempt → Bool

def check : Rule := fun g a =>
  g.tick ≤ a.tick && a.granted && a.ready &&
    match a.action with
    | .restart deadline => g.epoch < a.epoch && a.tick < deadline
    | .send n _ => decide (g.epoch = a.epoch) && decide (n = g.sequence) && a.tick < g.expires

theorem exactCheck (g : Gate) (a : Attempt) : check g a = true ↔ Permitted g a := by
  unfold check Permitted
  rw [Bool.and_eq_true, Bool.and_eq_true, Bool.and_eq_true, decide_eq_true_eq, and_assoc, and_assoc]
  cases a.action with
  | restart d => rw [Bool.and_eq_true, decide_eq_true_eq, decide_eq_true_eq]
  | send n f => rw [Bool.and_eq_true, Bool.and_eq_true, decide_eq_true_eq, decide_eq_true_eq, decide_eq_true_eq, and_assoc]

/-- Retain high water marks, including failed attempts. Zero expiry closes the gate. -/
def withdraw (g : Gate) (a : Attempt) : Gate :=
  ⟨max g.epoch a.epoch, max g.tick a.tick, 0, 0⟩

def advance (g : Gate) (a : Attempt) : Gate × Frame :=
  match a.action with
  | .restart deadline => (⟨a.epoch, a.tick, deadline, 0⟩, ⟨0, 0⟩)
  | .send _ frame => (⟨g.epoch, a.tick, g.expires, g.sequence + 1⟩, frame)

def schedule (rule : Rule) (g : Gate) : List Attempt → List (Option Frame)
  | [] => []
  | a :: rest =>
    if rule g a then
      some (advance g a).2 :: schedule rule (advance g a).1 rest
    else
      none :: schedule rule (withdraw g a) rest

theorem refused (g : Gate) (a : Attempt) (rest : List Attempt) (h : ¬ Permitted g a) :
    schedule check g (a :: rest) = none :: schedule check (withdraw g a) rest := by
  rw [schedule, ite_eq_right (fun passed => h ((exactCheck g a).mp passed))]

def Recovery (g : Gate) (a b : Attempt) : Prop :=
    ∃ deadline, b.action = .restart deadline ∧ max g.epoch a.epoch < b.epoch ∧
      max g.tick a.tick ≤ b.tick ∧ b.tick < deadline ∧ (advance (withdraw g a) b).2 = ⟨0, 0⟩

theorem mustRestart (g : Gate) (a b : Attempt) (h : Permitted (withdraw g a) b) : Recovery g a b := by
  obtain ⟨time, _, _, permit⟩ := h
  cases eq : b.action with
  | restart deadline =>
    rw [eq] at permit
    exact ⟨deadline, eq, permit.1, time, permit.2, by rw [advance, eq]⟩
  | send n f =>
    rw [eq] at permit
    exact False.elim (Nat.not_lt_zero _ permit.2.2)

/-- A missing frame is a withheld observation, distinct from a device error reply. -/
def drive (next : Next) (s : Byte) : List (Option Frame) → Except Fault (List (Option Reply))
  | [] => .ok []
  | none :: rest => do return none :: (← drive next s rest)
  | some frame :: rest => do
    let (ok, updated) ← next s frame
    return some (ok, updated.val) :: (← drive next updated rest)

theorem align (next : Next) (s : Byte) (plan : List (Option Frame)) (rs : List Reply)
    (h : trace next s (plan.filterMap id) = .ok rs) :
    ∃ out, drive next s plan = .ok out ∧ out.map Option.isSome = plan.map Option.isSome ∧
      out.filterMap id = rs := by
  induction plan generalizing s rs with
  | nil =>
    have eq := Except.ok.inj h
    exact ⟨[], rfl, rfl, eq⟩
  | cons entry rest ih =>
    cases entry with
    | none =>
      obtain ⟨out, action, mask, replies⟩ := ih s rs h
      rw [drive, action]
      exact ⟨none :: out, rfl, congrArg (List.cons false) mask, replies⟩
    | some frame =>
      change trace next s (frame :: rest.filterMap id) = .ok rs at h
      rw [trace] at h
      cases eq : next s frame with
      | error err => rw [eq] at h; contradiction
      | ok pair =>
        obtain ⟨ok, updated⟩ := pair
        rw [eq] at h
        change (do return (ok, updated.val) :: (← trace next updated (rest.filterMap id))) = _ at h
        cases more : trace next updated (rest.filterMap id) with
        | error err => rw [more] at h; contradiction
        | ok tail =>
          rw [more] at h
          obtain ⟨out, action, mask, replies⟩ := ih updated tail more
          rw [drive, eq]
          change ∃ out, (do return some (ok, updated.val) :: (← drive next updated rest)) = .ok out ∧ _
          rw [action]
          exact ⟨some (ok, updated.val) :: out, rfl, congrArg (List.cons true) mask,
            (congrArg (List.cons (ok, updated.val)) replies).trans (Except.ok.inj h)⟩

/-- The expected schedule states the effects independently of the executable gate. -/
inductive Follows : Gate → List Attempt → List (Option Frame) → Prop where
  | done {g} : Follows g [] []
  | reject {g a rest fs} (no : ¬ Permitted g a)
      (tail : Follows ⟨max g.epoch a.epoch, max g.tick a.tick, 0, 0⟩ rest fs) :
      Follows g (a :: rest) (none :: fs)
  | reset {g a rest fs d} (yes : Permitted g a) (act : a.action = .restart d)
      (tail : Follows ⟨a.epoch, a.tick, d, 0⟩ rest fs) :
      Follows g (a :: rest) (some ⟨0, 0⟩ :: fs)
  | forward {g a rest fs n f} (yes : Permitted g a) (act : a.action = .send n f)
      (tail : Follows ⟨g.epoch, a.tick, g.expires, g.sequence + 1⟩ rest fs) :
      Follows g (a :: rest) (some f :: fs)

theorem scheduling (g : Gate) (attempts : List Attempt) :
    Follows g attempts (schedule check g attempts) := by
  induction attempts generalizing g with
  | nil => exact .done
  | cons a rest ih =>
    by_cases ok : check g a = true
    · have h := (exactCheck g a).mp ok
      rw [schedule, ite_eq_left ok, advance]
      cases act : a.action with
      | restart d => exact .reset h act (ih _)
      | send n f => exact .forward h act (ih _)
    · have no := fun permit => ok ((exactCheck g a).mpr permit)
      rw [refused g a rest no]
      exact .reject no (ih _)

def Contract (rule : Rule) (next : Next) : Prop :=
  (∀ g attempts, Follows g attempts (schedule rule g attempts)) ∧
  (∀ g a b, Permitted (withdraw g a) b → Recovery g a b) ∧
  ∀ attempts, let plan := schedule rule initial attempts
    ∃ out, drive next 0 plan = .ok out ∧ out.map Option.isSome = plan.map Option.isSome ∧
      out.filterMap id = specification 0 (plan.filterMap id)

theorem compose {next : Next} (h : Meter.Contract next) : Contract check next :=
  ⟨scheduling, mustRestart, fun attempts =>
    let plan := schedule check initial attempts
    align next 0 plan _ (h (plan.filterMap id)).1⟩

end Meter.Monitor
