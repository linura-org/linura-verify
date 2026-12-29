import Lean

/- J1 operates on typed observations of one request. The consumer supplies
   the required goals and eligible identities independently of the bundle.
   The kernel and the projection from wire records remain trusted. -/
namespace Admission
open Lean

-- Identity numbers are opaque. The test adapter interns identifiers
-- injectively within a request and never compares across requests.
inductive Code where
  | CHECKED | COUNTEREXAMPLE | INVALID_EVIDENCE | TIMEOUT
  | UNRESOLVED_PREMISE | UNSUPPORTED_FEATURE | REVOKED_CHECKER
  | POLICY_VIOLATION | STALE_TRUST | UNSUPPORTED_SCOPE
  | MISSING_BRIDGE | OPEN_GOAL | PROOF_AND_REFUTATION
  deriving DecidableEq, FromJson, ToJson

-- Keep the literal digest for comparison with the decoded reference.
structure ContentRef where
  kind : String
  revision : Nat
  bytes : Nat
  sha256 : List Nat
  deriving DecidableEq, FromJson, ToJson

structure Key where
  target : Nat
  claim : Nat
  deriving DecidableEq, FromJson

structure Goal where
  key : Key
  statement : ContentRef
  assumptions : List Nat
  deps : List Nat
  deriving DecidableEq, FromJson

structure Candidate where
  checker : ContentRef
  payload : ContentRef
  origin : ContentRef
  deriving DecidableEq, FromJson

structure Observation where
  used : Candidate
  code : Code
  deriving FromJson

structure Row where
  goal : Goal
  submission : Key
  finding : Key
  candidates : List Candidate
  results : List Observation
  deriving FromJson

-- The consumer computes three references. The six reported links must
-- agree with those three values, even when the reports agree with each other.
structure Records where
  request : ContentRef
  graph : ContentRef
  bundle : ContentRef
  deriving FromJson

structure Links where
  graphRequest : ContentRef
  bundleRequest : ContentRef
  bundleGraph : ContentRef
  request : ContentRef
  graph : ContentRef
  bundle : ContentRef
  deriving DecidableEq, FromJson

def Records.links (r : Records) : Links :=
  ⟨r.request, r.request, r.graph, r.request, r.graph, r.bundle⟩

structure Batch where
  targets : List Nat
  bridge : Nat
  claims : List Nat
  order : List Nat
  required : List Goal
  expected : Records
  observed : Links
  approved : List ContentRef
  revoked : List (List Nat)
  rows : List Row
  issues : List Code
  deriving FromJson

inductive Verdict where
  | invalid | refuted | unsupported | inconclusive | accepted
  deriving DecidableEq

def priority (valid refuted unsupported complete : Bool) : Verdict :=
  if !valid then .invalid
  else if refuted then .refuted
  else if unsupported then .unsupported
  else if !complete then .inconclusive
  else .accepted

theorem precedence (v r u c : Bool) :
    (priority v r u c = .invalid ↔ v = false) ∧
    (priority v r u c = .refuted ↔ v = true ∧ r = true) ∧
    (priority v r u c = .unsupported ↔ v = true ∧ r = false ∧ u = true) ∧
    (priority v r u c = .inconclusive ↔ v = true ∧ r = false ∧ u = false ∧ c = false) ∧
    (priority v r u c = .accepted ↔ v = true ∧ r = false ∧ u = false ∧ c = true) := by
  cases v <;> cases r <;> cases u <;> cases c <;> decide

def keys (b : Batch) : List Key :=
  b.targets.flatMap fun t => b.claims.map fun k => ⟨t, k⟩

def eligible (b : Batch) (c : Candidate) : Prop :=
  c.checker ∈ b.approved ∧
  (b.revoked.any fun digest => decide (digest = c.checker.sha256)) = false ∧
  (b.revoked.any fun digest => decide (digest = c.payload.sha256)) = false

instance (b : Batch) (c : Candidate) : Decidable (eligible b c) := by
  unfold eligible
  infer_instance

def permitted (b : Batch) (o : Observation) : Bool :=
  decide (eligible b o.used) &&
    decide ((o.code = Code.CHECKED → o.used.payload.kind = "proof") ∧
      (o.code = Code.COUNTEREXAMPLE → o.used.payload.kind = "witness") ∧
      (o.used.payload.kind = "proof" ∨ o.used.payload.kind = "witness") ∧
      o.code ∈ [Code.CHECKED, Code.COUNTEREXAMPLE, Code.TIMEOUT, Code.UNRESOLVED_PREMISE, Code.UNSUPPORTED_FEATURE])

def codes (r : Row) := r.results.map Observation.code

def proved (r : Row) := decide (Code.CHECKED ∈ codes r)

def counter (r : Row) := (codes r).contains Code.COUNTEREXAMPLE

def reasons (b : Batch) (r : Row) : List Code :=
  if r.results.isEmpty then
    [if r.goal.key.claim == b.bridge then Code.MISSING_BRIDGE else Code.OPEN_GOAL]
  else if proved r && counter r then Code.PROOF_AND_REFUTATION :: codes r
  else codes r

def rank (b : Batch) (claim : Nat) := b.order.idxOf claim

def supports (b : Batch) (r : Row) (dep : Nat) (p : Row) : Bool :=
  decide (p.goal.key = ⟨r.goal.key.target, dep⟩ ∧ rank b p.goal.key.claim < rank b r.goal.key.claim) && proved p

def soundRow (b : Batch) (r : Row) : Bool :=
  decide (r.submission = r.goal.key ∧ r.finding = r.goal.key ∧
    r.results.map Observation.used = r.candidates) &&
  (r.results.all (permitted b) &&
  (!(proved r && counter r) &&
  (!proved r || r.goal.deps.all fun d => b.rows.any (supports b r d))))

def shape (b : Batch) : Prop :=
  b.targets ≠ [] ∧ b.claims ≠ [] ∧ b.targets.Nodup ∧ b.claims.Nodup ∧ b.expected.links = b.observed ∧
  b.required.map Goal.key = keys b ∧ b.rows.map Row.goal = b.required

instance (b : Batch) : Decidable (shape b) := by
  unfold shape
  infer_instance

def valid (b : Batch) : Bool :=
  decide (shape b) && (b.rows.all (soundRow b) &&
    b.issues.all fun i => i == Code.STALE_TRUST || i == Code.UNSUPPORTED_SCOPE)

def complete (b : Batch) : Bool :=
  b.issues.isEmpty && b.rows.all fun r =>
    proved r && r.results.all fun o => decide (o.code = Code.CHECKED)

def evaluate (b : Batch) : Verdict :=
  priority (valid b) (b.rows.any counter)
    (b.issues.contains Code.UNSUPPORTED_SCOPE ||
      b.rows.any fun r => (codes r).contains Code.UNSUPPORTED_FEATURE)
    (complete b)

theorem acceptance (b : Batch) (h : evaluate b = .accepted) :
    valid b = true ∧ complete b = true := by
  unfold evaluate at h
  have facts := (precedence _ _ _ _).2.2.2.2.mp h
  exact ⟨facts.1, facts.2.2.2⟩

private theorem partsOf {a b : Bool} (h : (a && b) = true) : a = true ∧ b = true := by
  cases a <;> cases b <;> simp_all

-- These directions alone are needed for the admission proofs. Derive
-- them by structural induction to keep the dependency audit constructive.
private theorem mapIn {α β : Type} {f : α → β} {xs : List α} {x : α}
    (h : x ∈ xs) : f x ∈ xs.map f := by
  induction h with
  | head => exact List.Mem.head _
  | tail _ _ ih => exact List.Mem.tail _ ih

private theorem mapOut {α β : Type} {f : α → β} {xs : List α} {y : β}
    (h : y ∈ xs.map f) : ∃ x ∈ xs, f x = y := by
  induction xs with
  | nil => cases h
  | cons x xs ih =>
    change y ∈ f x :: xs.map f at h
    cases h with
    | head => exact ⟨x, List.Mem.head _, rfl⟩
    | tail _ mem =>
      obtain ⟨a, ha, eq⟩ := ih mem
      exact ⟨a, List.Mem.tail _ ha, eq⟩

private theorem every {α : Type} {f : α → Bool} {xs : List α}
    (h : xs.all f = true) (x : α) (hx : x ∈ xs) : f x = true := by
  induction hx with
  | head => exact (partsOf h).1
  | tail _ _ ih => exact ih (partsOf h).2

private theorem someMember {α : Type} {f : α → Bool} {xs : List α}
    (h : xs.any f = true) : ∃ x ∈ xs, f x = true := by
  induction xs with
  | nil => contradiction
  | cons x xs ih =>
    change (f x || xs.any f) = true at h
    cases hx : f x with
    | true => exact ⟨x, List.Mem.head _, hx⟩
    | false =>
      rw [hx] at h
      obtain ⟨a, ha, ok⟩ := ih h
      exact ⟨a, List.Mem.tail _ ha, ok⟩

theorem aligned (b : Batch) (h : evaluate b = .accepted) : shape b := by
  have ok := (acceptance b h).1
  exact of_decide_eq_true (partsOf ok).1

theorem referenceBinding (b : Batch) (h : evaluate b = .accepted) :
    b.observed.graphRequest = b.expected.request ∧
    b.observed.bundleRequest = b.expected.request ∧
    b.observed.bundleGraph = b.expected.graph ∧
    b.observed.request = b.expected.request ∧
    b.observed.graph = b.expected.graph ∧
    b.observed.bundle = b.expected.bundle := by
  obtain ⟨_, _, _, _, links, _, _⟩ := aligned b h
  rw [← links]
  exact ⟨rfl, rfl, rfl, rfl, rfl, rfl⟩

theorem requiredGoal (b : Batch) (h : evaluate b = .accepted) (r : Row) (hr : r ∈ b.rows) :
    r.goal ∈ b.required := by
  obtain ⟨_, _, _, _, _, _, rows⟩ := aligned b h
  rw [← rows]
  exact mapIn (f := Row.goal) hr

-- Direct list induction keeps the coverage proof within the replay
-- axiom budget. The general library flatMap lemma uses quotient soundness.
private theorem memberProduct (ts ks : List Nat) (t k : Nat)
    (ht : t ∈ ts) (hk : k ∈ ks) :
    (⟨t, k⟩ : Key) ∈ ts.flatMap (fun a => ks.map fun b => ⟨a, b⟩) := by
  induction ht with
  | head => exact List.mem_append_left _ (mapIn (f := fun b => (⟨t, b⟩ : Key)) hk)
  | tail _ _ ih => exact List.mem_append_right _ ih

theorem coverage (b : Batch) (h : evaluate b = .accepted)
    (t k : Nat) (ht : t ∈ b.targets) (hk : k ∈ b.claims) :
    ∃ r ∈ b.rows, r.goal.key = ⟨t, k⟩ := by
  have mem : (⟨t, k⟩ : Key) ∈ keys b :=
    memberProduct _ _ t k ht hk
  obtain ⟨_, _, _, _, _, goals, rows⟩ := aligned b h
  rw [← goals, ← rows] at mem
  obtain ⟨g, hg, he⟩ := mapOut mem
  obtain ⟨r, hr, rfl⟩ := mapOut hg
  exact ⟨r, hr, he⟩

theorem rowFacts (b : Batch) (h : evaluate b = .accepted) (r : Row) (hr : r ∈ b.rows) :
    soundRow b r = true ∧ proved r = true := by
  obtain ⟨ok, done⟩ := acceptance b h
  have rows := (partsOf (partsOf ok).2).1
  have checked := (partsOf done).2
  exact ⟨every rows r hr,
    (partsOf (every checked r hr)).1⟩

theorem evidenceBound (b : Batch) (h : evaluate b = .accepted) (r : Row) (hr : r ∈ b.rows) :
    r.submission = r.goal.key ∧ r.finding = r.goal.key ∧
    r.results.map Observation.used = r.candidates ∧
    ∃ c ∈ r.candidates, eligible b c ∧ c.payload.kind = "proof" := by
  obtain ⟨ok, checked⟩ := rowFacts b h r hr
  have parts := partsOf ok
  obtain ⟨sub, found, alignedRows⟩ := of_decide_eq_true parts.1
  have mem : Code.CHECKED ∈ codes r := of_decide_eq_true checked
  obtain ⟨o, ho, code⟩ := mapOut mem
  have allowed := every (partsOf parts.2).1 o ho
  have pair := partsOf allowed
  refine ⟨sub, found, alignedRows, o.used, ?_, of_decide_eq_true pair.1, ?_⟩
  · rw [← alignedRows]
    exact mapIn ho
  · exact (of_decide_eq_true pair.2).1 code

theorem allEligible (b : Batch) (h : evaluate b = .accepted) (r : Row) (hr : r ∈ b.rows)
    (c : Candidate) (hc : c ∈ r.candidates) : eligible b c := by
  rw [← (evidenceBound b h r hr).2.2.1] at hc
  obtain ⟨o, ho, rfl⟩ := mapOut hc
  have allowed := (partsOf (partsOf (rowFacts b h r hr).1).2).1
  exact of_decide_eq_true (partsOf (every allowed o ho)).1

-- The matching observation covers the entire submitted candidate, including
-- its origin. Kernel truth and the origin's authenticity remain external.
theorem checkedCandidate (b : Batch) (h : evaluate b = .accepted) (r : Row) (hr : r ∈ b.rows)
    (c : Candidate) (hc : c ∈ r.candidates) :
    eligible b c ∧ ∃ o ∈ r.results, o.used = c ∧ o.code = Code.CHECKED := by
  refine ⟨allEligible b h r hr c hc, ?_⟩
  rw [← (evidenceBound b h r hr).2.2.1] at hc
  obtain ⟨o, ho, eq⟩ := mapOut hc
  have done := (partsOf (acceptance b h).2).2
  have checked := (partsOf (every done r hr)).2
  exact ⟨o, ho, eq, of_decide_eq_true (every checked o ho)⟩

theorem noConflict (b : Batch) (h : evaluate b = .accepted) (r : Row) (hr : r ∈ b.rows) :
    counter r = false := by
  obtain ⟨ok, checked⟩ := rowFacts b h r hr
  have clean := (partsOf (partsOf (partsOf ok).2).2).1
  simpa [checked] using clean

/-- Edges are declared by target and claim, independently of rank. -/
def Edge (b : Batch) (r p : Row) : Prop :=
  r ∈ b.rows ∧ p ∈ b.rows ∧ p.goal.key.target = r.goal.key.target ∧
  p.goal.key.claim ∈ r.goal.deps

theorem premise (b : Batch) (h : evaluate b = .accepted) (r : Row) (hr : r ∈ b.rows)
    (d : Nat) (hd : d ∈ r.goal.deps) :
    ∃ p ∈ b.rows, p.goal.key = ⟨r.goal.key.target, d⟩ ∧
      rank b p.goal.key.claim < rank b r.goal.key.claim ∧ proved p = true := by
  obtain ⟨ok, checked⟩ := rowFacts b h r hr
  have deps := (partsOf (partsOf (partsOf ok).2).2).2
  rw [checked] at deps
  have allDeps : (r.goal.deps.all fun d => b.rows.any (supports b r d)) = true := deps
  obtain ⟨p, hp, support⟩ := someMember (every allDeps d hd)
  have parts := partsOf support
  have keyRank := of_decide_eq_true parts.1
  exact ⟨p, hp, keyRank.1, keyRank.2, parts.2⟩

inductive Path (b : Batch) : Row → Row → Prop where
  | one {r p} : Edge b r p → Path b r p
  | step {r p q} : Edge b r p → Path b p q → Path b r q

theorem descent (b : Batch) (h : evaluate b = .accepted) {r p : Row}
    (edge : Edge b r p) : rank b p.goal.key.claim < rank b r.goal.key.claim := by
  obtain ⟨w, _, key, lt, _⟩ := premise b h r edge.1 p.goal.key.claim edge.2.2.2
  rw [key] at lt
  exact lt

theorem transitive (b : Batch) (h : evaluate b = .accepted) {r p : Row}
    (path : Path b r p) :
    rank b p.goal.key.claim < rank b r.goal.key.claim ∧
    p.goal.key.target = r.goal.key.target ∧ p ∈ b.rows := by
  induction path with
  | one e => exact ⟨descent b h e, e.2.2.1, e.2.1⟩
  | step e _ ih =>
    exact ⟨Nat.lt_trans ih.1 (descent b h e), ih.2.1.trans e.2.2.1, ih.2.2⟩

theorem acyclic (b : Batch) (h : evaluate b = .accepted) (r : Row) : ¬ Path b r r := by
  intro loop
  exact Nat.lt_irrefl _ (transitive b h loop).1

end Admission
