/- G1. CPU model of a tiled gather. Every lane stages a payload, then
   observes its right neighbour in the same tile after a group barrier. -/
namespace Workgroup

structure Launch (α : Type) where
  input : List α
  pad : α
  capacity : Nat
  groups : Nat
  width : Nat
  slots : Nat

structure Lane where
  group : Nat
  localId : Nat
  deriving DecidableEq

structure Event where
  lane : Lane
  release : Bool
  deriving DecidableEq

variable {α : Type}

-- These are abstract profile limits. A padded global index fits in eight bits.
def gridLimit := 256
def slotLimit := 16

def Valid (k : Launch α) : Prop :=
  0 < k.width ∧ k.width ≤ k.slots ∧ k.slots ≤ slotLimit ∧
  k.input.length ≤ k.capacity ∧ k.capacity ≤ gridLimit ∧
  k.input.length ≤ k.groups * k.width ∧ k.groups * k.width ≤ gridLimit ∧
  (k.groups = 0 ∨ (k.groups - 1) * k.width < k.input.length)

instance (k : Launch α) : Decidable (Valid k) := by unfold Valid; infer_instance

def Owns (k : Launch α) (c : Lane) : Prop :=
  c.group < k.groups ∧ c.localId < k.width

instance (k : Launch α) (c : Lane) : Decidable (Owns k c) := by unfold Owns; infer_instance

def index (k : Launch α) (c : Lane) := c.group * k.width + c.localId
def owner (k : Launch α) (i : Nat) : Lane := ⟨i / k.width, i % k.width⟩
def peer (k : Launch α) (c : Lane) : Lane :=
  ⟨c.group, if c.localId + 1 < k.width then c.localId + 1 else 0⟩

-- The only global load is a checked access to the input. Padding is local.
def payload (k : Launch α) (c : Lane) : α :=
  if h : index k c < k.input.length then k.input[index k c] else k.pad

variable {k : Launch α} {c d : Lane}

theorem laneBound (h : Owns k c) : index k c < k.groups * k.width := by
  have bound := Nat.mul_le_mul_right k.width h.1
  rw [Nat.succ_mul] at bound
  exact Nat.lt_of_lt_of_le (Nat.add_lt_add_left h.2 _) bound

theorem peerBound (h : Owns k c) : Owns k (peer k c) := by
  refine ⟨h.1, ?_⟩
  dsimp only [peer]
  split
  · assumption
  · exact Nat.lt_of_le_of_lt (Nat.zero_le _) h.2

theorem safe (launch : Valid k) (h : Owns k c) :
    index k c < gridLimit ∧ c.localId < k.slots ∧ (peer k c).localId < k.slots ∧
    (index k c < k.input.length → index k c < k.capacity) := by
  exact ⟨Nat.lt_of_lt_of_le (laneBound h) launch.2.2.2.2.2.2.1,
         Nat.lt_of_lt_of_le h.2 launch.2.1, Nat.lt_of_lt_of_le (peerBound h).2 launch.2.1,
         fun active => Nat.lt_of_lt_of_le active launch.2.2.2.1⟩

theorem coverage (launch : Valid k) (i : Nat) (inside : i < k.input.length) :
    Owns k (owner k i) ∧ index k (owner k i) = i := by
  have insideGrid := Nat.lt_of_lt_of_le inside launch.2.2.2.2.2.1
  refine ⟨⟨(Nat.div_lt_iff_lt_mul launch.1).mpr insideGrid, Nat.mod_lt _ launch.1⟩, ?_⟩
  rw [index, owner, Nat.mul_comm]
  exact Nat.div_add_mod _ _

theorem invert (h : Owns k c) : owner k (index k c) = c := by
  have pos := Nat.lt_of_le_of_lt (Nat.zero_le _) h.2
  rw [owner, index, Nat.add_comm, Nat.mul_comm, Nat.add_mul_div_left _ _ pos,
      Nat.div_eq_of_lt h.2, Nat.zero_add, Nat.add_mul_mod_self_left, Nat.mod_eq_of_lt h.2]

theorem unique (hc : Owns k c) (hd : Owns k d) (same : index k c = index k d) : c = d :=
  (invert hc).symm.trans ((congrArg (owner k) same).trans (invert hd))

theorem padded (out : k.input.length ≤ index k c) : payload k c = k.pad := by
  rw [payload, dite_eq_right (Nat.not_lt_of_ge out)]

-- A finite executable universal quantifier over lane or group numbers.
def below : Nat → (Nat → Bool) → Bool
  | 0, _ => true
  | n+1, p => p n && below n p

theorem belowExact (n : Nat) (p : Nat → Bool) :
    below n p = true ↔ ∀ i, i < n → p i = true := by
  induction n with
  | zero => exact ⟨fun _ i h => (Nat.not_lt_zero i h).elim, fun _ => rfl⟩
  | succ n ih =>
    rw [below, Bool.and_eq_true_iff, ih]
    constructor
    · intro h i hi
      cases Nat.eq_or_lt_of_le (Nat.le_of_lt_succ hi) with
      | inl eq => rw [eq]; exact h.1
      | inr lt => exact h.2 i lt
    · intro h
      exact ⟨h n (Nat.lt_succ_self _), fun i hi => h i (Nat.lt_succ_of_lt hi)⟩

structure State (α : Type) where
  shared : Lane → Option α
  done : List Lane
  output : Nat → Option α

def empty : State α := ⟨fun _ => none, [], fun _ => none⟩

def ready (k : Launch α) (s : State α) (group : Nat) :=
  below k.width fun i => (s.shared ⟨group, i⟩).isSome

def complete (k : Launch α) (s : State α) :=
  below k.groups fun g => below k.width fun i => decide (Lane.mk g i ∈ s.done)

def arrive (k : Launch α) (s : State α) (c : Lane) : State α :=
  {s with shared := fun x => if x = c then some (payload k c) else s.shared x}

def release (k : Launch α) (s : State α) (c : Lane) (value : α) : State α :=
  {s with done := c :: s.done,
          output := fun i => if i = index k c ∧ i < k.input.length then some value else s.output i}

inductive Fault where
  | launch | budget | lane | duplicate | barrier | incomplete
  deriving DecidableEq

def step (k : Launch α) (s : State α) (e : Event) : Except Fault (State α) :=
  if Owns k e.lane then
    if e.release then
      if e.lane ∈ s.done then .error .duplicate else
      if ready k s e.lane.group then
        match s.shared (peer k e.lane) with
        | some v => .ok (release k s e.lane v)
        | none => .error .barrier
      else .error .barrier
    else if (s.shared e.lane).isSome then .error .duplicate else .ok (arrive k s e.lane)
  else .error .lane

def execute (k : Launch α) (s : State α) : List Event → Except Fault (State α)
  | [] => .ok s
  | e :: es =>
    match step k s e with
    | .error f => .error f
    | .ok t => execute k t es

def run (k : Launch α) (events : List Event) : Except Fault (State α) :=
  if Valid k then
    if events.length ≤ 2 * gridLimit then
      match execute k empty events with
      | .error f => .error f
      | .ok s => if complete k s then .ok s else .error .incomplete
    else .error .budget
  else .error .launch

variable {s t : State α} {e : Event} {events : List Event}

inductive Move (k : Launch α) (s : State α) : Event → State α → Prop where
  | load (c : Lane) : Owns k c → s.shared c = none →
      Move k s ⟨c, false⟩ (arrive k s c)
  | gather (c : Lane) (x : α) : Owns k c → c ∉ s.done →
      ready k s c.group = true → s.shared (peer k c) = some x →
      Move k s ⟨c, true⟩ (release k s c x)

theorem stepExact : step k s e = .ok t ↔ Move k s e t := by
  constructor
  · intro h
    obtain ⟨lane, action⟩ := e
    unfold step at h
    dsimp only at h
    split at h
    · rename_i owns
      cases action with
      | false =>
        simp only [Bool.false_eq_true, ite_false] at h
        cases eq : s.shared lane with
        | none =>
          rw [eq] at h
          cases h
          exact .load _ owns eq
        | some x =>
          rw [eq] at h
          contradiction
      | true =>
        rw [ite_eq_left rfl] at h
        split at h
        · contradiction
        · rename_i fresh
          split at h
          · rename_i barrier
            split at h
            · rename_i val loaded
              cases h
              exact .gather _ val owns fresh barrier loaded
            · contradiction
          · contradiction
    · contradiction
  · intro m
    cases m with
    | load _ owns fresh =>
      simp only [step, ite_eq_left owns, Bool.false_eq_true, ite_false, fresh]
      rfl
    | gather _ _ owns fresh barrier loaded =>
      simp only [step, ite_eq_left owns, ite_eq_left barrier, ite_true, loaded,
        ite_eq_right fresh]

theorem invalidLaunch (bad : ¬ Valid k) (es : List Event) : run k es = .error .launch := by
  rw [run, ite_eq_right bad]

-- One absent arrival blocks every fresh release in the group. In particular
-- this does not depend on the releasing lane reading the missing slot.
theorem mustWait (owns : Owns k c) (fresh : c ∉ s.done)
    (i : Nat) (lane : i < k.width) (missing : s.shared ⟨c.group, i⟩ = none) :
    step k s ⟨c, true⟩ = .error .barrier := by
  have blocked : ¬ ready k s c.group = true := by
    intro h
    have present := (belowExact ..).mp h i lane
    rw [missing] at present
    contradiction
  simp only [step, ite_eq_left owns, ite_true, ite_eq_right fresh, ite_eq_right blocked]

theorem runExact :
    run k events = .ok t ↔ Valid k ∧ events.length ≤ 2 * gridLimit ∧
      execute k empty events = .ok t ∧ complete k t = true := by
  unfold run
  constructor
  · intro h
    split at h
    · rename_i valid
      split at h
      · rename_i budget
        split at h
        · contradiction
        · rename_i st executed
          split at h
          · cases h
            exact ⟨valid, budget, executed, by assumption⟩
          · contradiction
      · contradiction
    · contradiction
  · rintro ⟨valid, budget, ran, allDone⟩
    rw [ite_eq_left valid, ite_eq_left budget, ran]
    exact ite_eq_left allDone

theorem completeExact : complete k s = true ↔ ∀ c, Owns k c → c ∈ s.done := by
  rw [complete, belowExact]
  constructor
  · intro h lane owns
    exact of_decide_eq_true ((belowExact ..).mp (h lane.group owns.1) lane.localId owns.2)
  · intro h g hg
    exact (belowExact ..).mpr fun i hi => decide_eq_true (h ⟨g, i⟩ ⟨hg, hi⟩)

structure Sound (k : Launch α) (s : State α) : Prop where
  shared : ∀ lane value, s.shared lane = some value → Owns k lane ∧ value = payload k lane
  distinct : s.done.Nodup
  stored : ∀ lane ∈ s.done, Owns k lane ∧ (index k lane < k.input.length →
    s.output (index k lane) = some (payload k (peer k lane)))
  outside : ∀ i, k.input.length ≤ i → s.output i = none

theorem initial (k : Launch α) : Sound k empty := by
  exact ⟨fun _ _ h => (nomatch h), List.nodup_nil, fun _ h => (nomatch h), fun _ _ => rfl⟩

theorem preserved (ok : Sound k s) (move : Move k s e t) : Sound k t := by
  cases move with
  | load lane owns =>
    refine ⟨?_, ok.distinct, ok.stored, ok.outside⟩
    intro x value h
    change (if x = lane then some (payload k lane) else s.shared x) = some value at h
    split at h
    · rename_i eq
      subst x
      exact ⟨owns, (Option.some.inj h).symm⟩
    · exact ok.shared _ _ h
  | gather lane x owns fresh _ loaded =>
    have right := (ok.shared _ _ loaded).2
    refine ⟨ok.shared, List.nodup_cons.mpr ⟨fresh, ok.distinct⟩, ?_, ?_⟩
    · intro prior mem
      cases mem with
      | head =>
        refine ⟨owns, fun active => ?_⟩
        dsimp only [release]
        rw [ite_eq_left (And.intro rfl active), right]
      | tail _ prev =>
        obtain ⟨valid, value⟩ := ok.stored prior prev
        have different : index k prior ≠ index k lane := by
          intro same
          have eq := unique valid owns same
          exact fresh (eq ▸ prev)
        refine ⟨valid, fun active => ?_⟩
        dsimp only [release]
        rw [ite_eq_right (fun test => different test.1)]
        exact value active
    · intro i outside
      dsimp only [release]
      rw [ite_eq_right (fun test => Nat.not_lt_of_ge outside test.2)]
      exact ok.outside _ outside

theorem sound (ok : Sound k s) (h : execute k s events = .ok t) : Sound k t := by
  induction events generalizing s with
  | nil => cases h; exact ok
  | cons event rest ih =>
    rw [execute] at h
    split at h
    · contradiction
    · rename_i other moved
      exact ih (preserved ok (stepExact.mp moved)) h

-- Completion forces an initialized output for each input location, and
-- everything beyond the input (including spare output capacity) is untouched.
theorem outputExact (ok : run k events = .ok t) (i : Nat) :
    t.output i = if i < k.input.length then some (payload k (peer k (owner k i))) else none := by
  obtain ⟨valid, _, ran, done⟩ := runExact.mp ok
  have inv := sound (initial _) ran
  split
  · rename_i inside
    obtain ⟨owns, eq⟩ := coverage valid i inside
    have result := (inv.stored _ (completeExact.mp done _ owns)).2
    rw [eq] at result
    exact result inside
  · rename_i outside
    exact inv.outside _ (Nat.le_of_not_lt outside)

def Seen (s : State α) (e : Event) : Prop :=
  if e.release then e.lane ∈ s.done else (s.shared e.lane).isSome = true

private theorem loadMatch (x y : Lane) (v : α) (s : State α) :
    (if x = y then some v else s.shared x).isSome = true ↔
      x = y ∨ (s.shared x).isSome = true := by
  split
  · rename_i eq
    exact ⟨fun _ => .inl eq, fun _ => rfl⟩
  · rename_i ne
    exact ⟨.inr, fun h => h.resolve_left ne⟩

theorem seenStep (move : Move k s e t) (x : Event) : Seen t x ↔ x = e ∨ Seen s x := by
  obtain ⟨lane, action⟩ := x
  cases move with
  | load c _ _ =>
    cases action with
    | false =>
      change (if lane = c then some (payload k c) else s.shared lane).isSome = true ↔ _
      rw [loadMatch]
      simp only [Event.mk.injEq, and_true]
      rfl
    | true =>
      exact ⟨.inr, fun h => h.resolve_left (by intro eq; cases eq)⟩
  | gather c _ _ _ _ _ =>
    cases action with
    | false =>
      exact ⟨.inr, fun h => h.resolve_left (by intro eq; cases eq)⟩
    | true =>
      change lane ∈ c :: s.done ↔ _
      rw [List.mem_cons]
      simp only [Event.mk.injEq, and_true]
      rfl

theorem seenExact (h : execute k s events = .ok t) (x : Event) :
    Seen t x ↔ x ∈ events ∨ Seen s x := by
  induction events generalizing s with
  | nil => cases h; exact ⟨.inr, fun p => p.resolve_left (List.not_mem_nil)⟩
  | cons event rest ih =>
    rw [execute] at h
    split at h
    · contradiction
    · rename_i other moved
      rw [ih h, seenStep (stepExact.mp moved), List.mem_cons, or_comm (a := x ∈ rest), or_assoc,
          or_comm (a := Seen s x), or_assoc]

private theorem freshStep (move : Move k s e t) : ¬ Seen s e := by
  cases move with
  | load c _ missing =>
    change ¬ (s.shared c).isSome = true
    rw [missing]
    exact Bool.false_ne_true
  | gather _ _ _ fresh _ _ => exact fresh

theorem once (h : execute k s events = .ok t) :
    events.Nodup ∧ ∀ x ∈ events, ¬ Seen s x := by
  induction events generalizing s with
  | nil => exact ⟨List.nodup_nil, fun _ mem => (nomatch mem)⟩
  | cons event rest ih =>
    rw [execute] at h
    split at h
    · contradiction
    · rename_i other moved
      obtain ⟨noDup, fresh⟩ := ih h
      have move := stepExact.mp moved
      have more := seenStep move
      have notAgain : event ∉ rest := fun mem => fresh _ mem ((more _).mpr (.inl rfl))
      refine ⟨List.nodup_cons.mpr ⟨notAgain, noDup⟩, ?_⟩
      intro x mem
      cases mem with
      | head => exact freshStep move
      | tail _ member => exact fun before => fresh _ member ((more _).mpr (.inr before))

private theorem first (h : execute k s (e :: events) = .ok t) :
    ∃ r, Move k s e r ∧ execute k r events = .ok t := by
  rw [execute] at h
  split at h
  · contradiction
  · rename_i other move
    exact ⟨other, stepExact.mp move, h⟩

private theorem prefixState {before after : List Event} (h : execute k s (before ++ after) = .ok t) :
    ∃ r, execute k s before = .ok r ∧ execute k r after = .ok t := by
  induction before generalizing s with
  | nil => exact ⟨_, rfl, h⟩
  | cons event rest ih =>
    obtain ⟨_, m, tail⟩ := first h
    obtain ⟨r, start, finish⟩ := ih tail
    refine ⟨r, ?_, finish⟩
    rw [execute, stepExact.mpr m]
    exact start

-- Every release must have a prior arrival from *all* lanes in that group.
-- Padded lanes are included, and another group's arrivals do not count.
theorem barrier (before after : List Event) (h : execute k empty (before ++ ⟨c, true⟩ :: after) = .ok t)
    (i : Nat) (lane : i < k.width) : Event.mk ⟨c.group, i⟩ false ∈ before := by
  obtain ⟨mid, ran, more⟩ := prefixState h
  obtain ⟨_, move, _⟩ := first more
  cases move with
  | gather _ _ _ _ allArrived _ =>
    have seen : Seen mid ⟨⟨c.group, i⟩, false⟩ := (belowExact ..).mp allArrived i lane
    exact ((seenExact ran _).mp seen).resolve_right Bool.false_ne_true

theorem participation (ok : run k events = .ok t) (owns : Owns k c) :
    Event.mk c false ∈ events ∧ Event.mk c true ∈ events := by
  obtain ⟨_, _, ran, full⟩ := runExact.mp ok
  have seen : Seen t ⟨c, true⟩ := completeExact.mp full c owns
  have member := ((seenExact ran _).mp seen).resolve_right List.not_mem_nil
  obtain ⟨before, after, eq⟩ := List.append_of_mem member
  subst events
  exact ⟨List.mem_append.mpr (.inl (barrier before after ran _ owns.2)), member⟩

theorem completeEvents (ok : run k events = .ok t) :
    events.Nodup ∧ ∀ x : Event, x ∈ events ↔ Owns k x.lane := by
  have ran := (runExact.mp ok).2.2.1
  refine ⟨(once ran).1, ?_⟩
  intro event
  constructor
  · intro member
    obtain ⟨_, _, eq⟩ := List.append_of_mem member
    rw [eq] at ran
    obtain ⟨_, _, rest⟩ := prefixState ran
    obtain ⟨_, move, _⟩ := first rest
    cases move with
    | load _ valid => exact valid
    | gather _ _ valid => exact valid
  · intro lane
    obtain ⟨c, release⟩ := event
    cases release with
    | false => exact (participation ok lane).1
    | true => exact (participation ok lane).2

theorem scheduleIndependent {other : List Event} {u : State α}
    (a : run k events = .ok t) (b : run k other = .ok u) (i : Nat) :
    t.output i = u.output i := (outputExact a i).trans (outputExact b i).symm

-- A declarative ordering condition. Each matching arrival must be in the
-- earlier prefix or in the supplied initial state.
def Ordered (k : Launch α) (s : State α) (es : List Event) : Prop :=
  ∀ (before after : List Event) (c : Lane), es = before ++ ⟨c, true⟩ :: after →
    ∀ i, i < k.width →
      let load := Event.mk ⟨c.group, i⟩ false
      load ∈ before ∨ Seen s load

private theorem nextMove (owns : Owns k e.lane) (fresh : ¬ Seen s e)
    (order : Ordered k s (e :: events)) : ∃ t, Move k s e t := by
  obtain ⟨lane, action⟩ := e
  cases action with
  | false =>
    cases h : s.shared lane with
    | none => exact ⟨_, .load lane owns h⟩
    | some x =>
      change ¬ (s.shared lane).isSome = true at fresh
      rw [h] at fresh
      exact (fresh rfl).elim
  | true =>
    have readyNow : ready k s lane.group = true := by
      apply (belowExact ..).mpr
      exact fun i hi => (order [] events lane rfl i hi).resolve_left List.not_mem_nil
    have present : (s.shared (peer k lane)).isSome = true :=
      (belowExact ..).mp readyNow _ (peerBound owns).2
    cases h : s.shared (peer k lane) with
    | some x => exact ⟨_, .gather lane x owns fresh readyNow h⟩
    | none => rw [h] at present; contradiction

private theorem canRun (uniqueEvents : events.Nodup)
    (legal : ∀ x ∈ events, Owns k x.lane ∧ ¬ Seen s x)
    (order : Ordered k s events) : ∃ t, execute k s events = .ok t := by
  induction events generalizing s with
  | nil => exact ⟨_, rfl⟩
  | cons event rest ih =>
    obtain ⟨fresh, uniqueRest⟩ := List.nodup_cons.mp uniqueEvents
    obtain ⟨owns, unseen⟩ := legal event (.head _)
    obtain ⟨t, move⟩ := nextMove owns unseen order
    have legalRest : ∀ x ∈ rest, Owns k x.lane ∧ ¬ Seen t x := by
      intro x mem
      obtain ⟨hx, hu⟩ := legal x (.tail _ mem)
      refine ⟨hx, fun seen => ?_⟩
      rcases (seenStep move x).mp seen with rfl | earlier
      · exact fresh mem
      · exact hu earlier
    have orderedRest : Ordered k t rest := by
      intro before after c eq i lt
      have prior := order (event :: before) after c (congrArg (List.cons event) eq) i lt
      rcases prior with mem | seen
      · cases mem with
        | head => exact .inr ((seenStep move _).mpr (.inl rfl))
        | tail _ h => exact .inl h
      · exact .inr ((seenStep move _).mpr (.inr seen))
    obtain ⟨final, result⟩ := ih uniqueRest legalRest orderedRest
    refine ⟨final, ?_⟩
    rw [execute, stepExact.mpr move]
    exact result

private theorem unseen (x : Event) : ¬ Seen (empty : State α) x := by
  obtain ⟨_, a⟩ := x
  cases a
  · exact Bool.false_ne_true
  · exact List.not_mem_nil

-- Each legal interleaving is executable. No lockstep across groups is required.
theorem scheduleExact :
    (∃ t, run k events = .ok t) ↔
      Valid k ∧ events.length ≤ 2 * gridLimit ∧ events.Nodup ∧
      (∀ x : Event, x ∈ events ↔ Owns k x.lane) ∧ Ordered k empty events := by
  constructor
  · rintro ⟨t, h⟩
    obtain ⟨launch, budget, ran, _⟩ := runExact.mp h
    obtain ⟨onceOnly, members⟩ := completeEvents h
    refine ⟨launch, budget, onceOnly, members, ?_⟩
    intro before after c eq i inside
    rw [eq] at ran
    exact .inl (barrier before after ran i inside)
  · rintro ⟨launch, budget, onceOnly, members, order⟩
    obtain ⟨t, ran⟩ := canRun onceOnly (fun x mem => ⟨(members x).mp mem, unseen x⟩) order
    refine ⟨t, runExact.mpr ⟨launch, budget, ran, completeExact.mpr ?_⟩⟩
    intro lane owns
    exact (seenExact ran ⟨lane, true⟩).mpr (.inl ((members _).mpr owns))

end Workgroup
