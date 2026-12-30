/- One caller acquires a resource, calls a helper and then requires the
   original resource to be usable. Include every intervening actor. -/
namespace HelperLifetime

inductive Op
  | release
  | addOther
  | releaseOther

inductive Actor
  | helper
  | outside

structure Event where
  actor : Actor
  op : Op

inductive Rely
  | exclusive
  | stable
  | shared

def keeps : Op → Bool
  | .release => false
  | .addOther | .releaseOther => true

def permitted (p : Rely) (e : Event) : Bool :=
  match e.actor with
  | .helper => true
  | .outside => match p with
    | .exclusive => false
    | .stable => keeps e.op
    | .shared => true

structure Contract (σ : Type) where
  acquire : Option σ
  step : σ → Op → Option σ
  usable : σ → Bool

variable {σ : Type} {c : Contract σ} {p : Rely} {a b d : σ}

/-- A local contract must justify every update of the caller's lifetime,
    including impossibility of reviving an old identity. -/
structure Laws (c : Contract σ) where
  invariant : σ → Bool → Prop
  init : ∀ s, c.acquire = some s → invariant s true
  move : ∀ s t valid op, invariant s valid → c.step s op = some t →
    invariant t (valid && keeps op)
  probe : ∀ s valid, invariant s valid → c.usable s = valid

/-- Only defined steps under the declared interference assumption reach use. -/
inductive Execution (c : Contract σ) (p : Rely) : σ → List Event → σ → Prop where
  | done {s} : Execution c p s [] s
  | next {s t u e es} : permitted p e = true → c.step s e.op = some t →
      Execution c p t es u → Execution c p s (e :: es) u

def run (c : Contract σ) (p : Rely) (s : σ) : List Event → Option σ
  | [] => some s
  | e :: es =>
    if permitted p e then (c.step s e.op).bind fun t => run c p t es else none

theorem exactRun {es} : run c p a es = some b ↔ Execution c p a es b := by
  constructor
  · induction es generalizing a with
    | nil => intro h; cases h; exact .done
    | cons e es ih =>
      rw [run]
      split
      · rename_i ok
        cases st : c.step a e.op with
        | none => intro h; cases h
        | some t => exact fun h => .next ok st (ih h)
      · intro h; cases h
  · intro steps
    induction steps with
    | done => rfl
    | next ok step _ ih => rw [run, ite_eq_left ok, step]; exact ih

theorem compose {left right : List Event} (first : Execution c p a left b)
    (second : Execution c p b right d) : Execution c p a (left ++ right) d := by
  induction first with
  | done => exact second
  | next ok step _ ih => exact .next ok step (ih second)

def survives (es : List Event) : Bool := es.all fun e => keeps e.op

theorem transport (laws : Laws c) {es valid}
    (initial : laws.invariant a valid) (steps : Execution c p a es b) :
    laws.invariant b (valid && survives es) := by
  induction steps generalizing valid with
  | done => rw [survives, List.all_nil, Bool.and_true]; exact initial
  | next _ step _ ih =>
    rw [survives, List.all_cons, ← Bool.and_assoc]
    exact ih (laws.move _ _ _ _ initial step)

theorem atUse (laws : Laws c) {es} (got : c.acquire = some a)
    (steps : Execution c p a es b) : c.usable b = survives es := by
  have final := laws.probe _ _ (transport laws (laws.init a got) steps)
  rw [Bool.true_and] at final
  exact final

/-- An allowed outside event under the stable rely can occur anywhere.
    The helper still has to meet its own preservation obligation. -/
theorem stableCall (laws : Laws c) {es} (got : c.acquire = some a)
    (steps : Execution c .stable a es b)
    (helper : ∀ e ∈ es, e.actor = .helper → keeps e.op = true) : c.usable b = true := by
  rw [atUse laws got steps]
  clear got
  induction steps with
  | done => rfl
  | @next s t u e rest ok _ _ ih =>
    rw [survives, List.all_cons]
    have first : keeps e.op = true := by
      cases e with
      | mk actor op =>
        cases actor with
        | helper => exact helper _ (.head _) rfl
        | outside => exact ok
    rw [first, Bool.true_and]
    exact ih (fun x mem => helper x (.tail _ mem))

inductive Verdict
  | usable
  | released
  | bypass
  | unavailable
  | outsideRely
  | impossible

/-- Each route records all points before the final use. The helper's
    effects and any outside actions form a single ordered schedule. -/
structure Route where
  enters : Bool
  schedule : List Event

inductive Point
  | acquire
  | call
  | effect (event : Event)
  | resume

def Route.beforeUse (r : Route) : List Point :=
  let body := Point.call :: r.schedule.map Point.effect ++ [.resume]
  if r.enters then .acquire :: body else body

def Dominates (routes : List Route) : Prop :=
  routes ≠ [] ∧ ∀ r ∈ routes, Point.acquire ∈ r.beforeUse

def check (c : Contract σ) (p : Rely) (r : Route) : Verdict :=
  if !r.enters then .bypass else
  match c.acquire with
  | none => .unavailable
  | some s =>
    if r.schedule.all (permitted p) then
      match run c p s r.schedule with
      | some t => if c.usable t then .usable else .released
      | none => .impossible
    else .outsideRely

theorem reached (laws : Laws c) {es} (got : c.acquire = some a)
    (steps : Execution c p a es b) :
    check c p ⟨true, es⟩ = if survives es then .usable else .released := by
  have allowed : es.all (permitted p) = true := by
    clear got
    induction steps with
    | done => rfl
    | next ok _ _ ih => rw [List.all_cons, ok, Bool.true_and]; exact ih
  simp only [check, Bool.not_true, Bool.false_eq_true, ↓reduceIte, got, allowed,
    exactRun.mpr steps, atUse laws got steps]

theorem resolved (laws : Laws c) {r : Route} (answer : Bool)
    (reported : check c p r = if answer then .usable else .released) :
    ∃ a b, r.enters = true ∧ c.acquire = some a ∧ Execution c p a r.schedule b ∧
      c.usable b = answer ∧ survives r.schedule = answer := by
  cases r with
  | mk enters es =>
    cases enters with
    | false => cases answer <;> cases reported
    | true =>
      cases got : c.acquire with
      | none => simp only [check, got] at reported; cases answer <;> cases reported
      | some s =>
        cases result : run c p s es with
        | none =>
          simp only [check, got, result, Bool.not_true, Bool.false_eq_true, ↓reduceIte] at reported
          split at reported <;> cases answer <;> cases reported
        | some t =>
          have ex := exactRun.mp result
          rw [reached laws got ex] at reported
          have live : survives es = answer := by
            cases h : survives es <;> rw [h] at reported <;> cases answer <;> first | rfl | cases reported
          exact ⟨s, t, rfl, rfl, ex, (atUse laws got ex).trans live, live⟩

def ordered (rs : List Route) := !rs.isEmpty && rs.all Route.enters

-- Direct induction avoids extending the axiom allowance for list lemmas.
private theorem allTrue {α : Type} (f : α → Bool) (xs : List α) :
    xs.all f = true ↔ ∀ x ∈ xs, f x = true := by
  induction xs with
  | nil => exact ⟨fun _ _ h => (by cases h), fun _ => rfl⟩
  | cons x xs ih =>
    rw [List.all_cons, Bool.and_eq_true, ih]
    constructor
    · intro h y mem
      cases mem with
      | head => exact h.1
      | tail _ rest => exact h.2 _ rest
    · intro h
      exact ⟨h x (.head _), fun y mem => h y (.tail _ mem)⟩

private theorem noAcquire (es : List Event) :
    Point.acquire ∉ es.map Point.effect ++ [.resume] := by
  induction es with
  | nil => intro h; cases h with | tail _ h => cases h
  | cons _ _ ih => intro h; cases h with | tail _ h => exact ih h

theorem onRoute (r : Route) : Point.acquire ∈ r.beforeUse ↔ r.enters = true := by
  cases r with
  | mk enters es =>
    cases enters
    · constructor
      · intro mem
        cases mem with
        | tail _ h => exact False.elim (noAcquire es h)
      · intro h; cases h
    · exact ⟨fun _ => rfl, fun _ => .head _⟩

theorem orderExact (rs : List Route) : ordered rs = true ↔ Dominates rs := by
  rw [ordered, Bool.and_eq_true, allTrue]
  constructor
  · intro h
    refine ⟨?_, fun r mem => (onRoute r).mpr (h.2 r mem)⟩
    intro eq
    subst rs
    cases h.1
  · intro h
    refine ⟨?_, fun r mem => (onRoute r).mp (h.2 r mem)⟩
    cases rs with
    | nil => exact False.elim (h.1 rfl)
    | cons => rfl

/-- A list of alternative schedules must be nonempty and every use must
    succeed. A denied or impossible schedule cannot contribute a pass. -/
def allUsable (c : Contract σ) (p : Rely) (rs : List Route) : Bool :=
  !rs.isEmpty && rs.all fun r => match check c p r with
    | .usable => true
    | .released | .bypass | .unavailable | .outsideRely | .impossible => false

theorem allSound (laws : Laws c) {rs} (safe : allUsable c p rs = true) :
    Dominates rs ∧ ∀ r ∈ rs, ∃ a b, c.acquire = some a ∧ Execution c p a r.schedule b ∧
      c.usable b = true := by
  rw [allUsable, Bool.and_eq_true, allTrue] at safe
  have each (r) (mem : r ∈ rs) := resolved (r := r) (p := p) laws true (by
    have result := safe.2 r mem
    cases h : check c p r <;> rw [h] at result <;> first | rfl | cases result)
  constructor
  · apply (orderExact rs).mp
    rw [ordered, Bool.and_eq_true, allTrue]
    refine ⟨safe.1, ?_⟩
    intro r mem
    obtain ⟨_, _, entered, _⟩ := each r mem
    exact entered
  · intro r mem
    obtain ⟨s, t, _, got, steps, usable, _⟩ := each r mem
    exact ⟨s, t, got, steps, usable⟩

end HelperLifetime
