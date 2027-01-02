import Lean

/- A Q14 trace is checked after both observations. This model has no authority
   to issue a proof decision or omit a replay. -/
namespace Impact

structure Declaration where
  key : Nat
  value : Nat
  imports : List (Nat × Nat)
  deriving DecidableEq, Lean.FromJson

structure Claim where
  prior : List Declaration
  current : List Declaration
  revoked : List Nat
  roots : List Nat
  order : List Nat
  selected : List Nat
  before : List (Nat × Nat)
  after : List (Nat × Nat)
  deriving Lean.FromJson

def seeds (c : Claim) : List Nat :=
  if c.revoked.isEmpty then
    ((c.prior ++ c.current).filter fun d =>
      decide (d ∉ c.prior ∨ d ∉ c.current)).map Declaration.key
  else c.revoked

def edges (c : Claim) : List (Nat × Nat) :=
  let rows := if c.revoked.isEmpty then c.prior ++ c.current else c.current
  rows.flatMap fun d => d.imports.map fun dep => (dep.2, d.key)

inductive Reached (c : Claim) : Nat → Prop
  | seed {x} : x ∈ seeds c → Reached c x
  | step {x y} : (x,y) ∈ edges c → Reached c x → Reached c y

def anyOf {α : Type} (xs : List α) (test : α → Bool) : Bool :=
  match xs with
  | [] => false
  | x :: rest => test x || anyOf rest test

def allOf {α : Type} (xs : List α) (test : α → Bool) : Bool :=
  match xs with
  | [] => true
  | x :: rest => test x && allOf rest test

theorem splitOr {x y : Bool} (ok : (x || y) = true) : x = true ∨ y = true := by
  cases x <;> cases y <;> simp only [Bool.false_or, Bool.true_or] at ok
  · contradiction
  · exact .inr rfl
  · exact .inl rfl
  · exact .inl rfl

theorem anyFound {α : Type} {xs : List α} {test : α → Bool} (ok : anyOf xs test = true) :
    ∃ x ∈ xs, test x = true := by
  induction xs with
  | nil => contradiction
  | cons x xs ih =>
    rcases splitOr ok with yes | tail
    · exact ⟨x, .head _, yes⟩
    · obtain ⟨y, inTail, yes⟩ := ih tail
      exact ⟨y, .tail _ inTail, yes⟩

theorem allFound {α : Type} {xs : List α} {test : α → Bool} (ok : allOf xs test = true)
    {x : α} (mem : x ∈ xs) : test x = true := by
  induction xs with
  | nil => contradiction
  | cons y ys ih =>
    rcases List.mem_cons.mp mem with rfl | tail
    · exact (Bool.and_eq_true_iff.mp ok).1
    · exact ih (Bool.and_eq_true_iff.mp ok).2 tail

def has : List Nat → Nat → Bool
  | [], _ => false
  | y :: ys, x => decide (x = y) || has ys x

theorem found (xs : List Nat) (x : Nat) : has xs x = true ↔ x ∈ xs := by
  induction xs with
  | nil => simp [has]
  | cons y ys ih => simp only [has, Bool.or_eq_true, decide_eq_true_eq, ih, List.mem_cons]

-- A witness is in reverse derivation order. A cycle cannot justify itself.
def supported (c : Claim) : List Nat → Bool
  | [] => true
  | x :: rest => supported c rest &&
      (has (seeds c) x || anyOf rest fun p => anyOf (edges c) fun e => decide (e = (p,x)))

def closed (c : Claim) : Bool :=
  (allOf (seeds c) fun x => has c.order x) &&
  (allOf (edges c) fun edge => (!has c.order edge.1 || has c.order edge.2))

def check (c : Claim) : Bool :=
  supported c c.order && closed c &&
  decide (c.selected = c.roots.filter fun root => has c.order root)

theorem sound (c : Claim) (xs : List Nat) (ok : supported c xs = true)
    (x : Nat) (hit : x ∈ xs) : Reached c x := by
  induction xs generalizing x with
  | nil => simp at hit
  | cons y ys ih =>
    have pair := Bool.and_eq_true_iff.mp ok
    rcases List.mem_cons.mp hit with rfl | tail
    · rcases splitOr pair.2 with seed | more
      · exact .seed ((found _ _).mp seed)
      · obtain ⟨parent, h, yes⟩ := anyFound more
        obtain ⟨edge, link, equal⟩ := anyFound yes
        have bind : edge = (parent, _) := of_decide_eq_true equal
        exact .step (bind ▸ link) (ih pair.1 parent h)
    · exact ih pair.1 x tail

theorem complete (c : Claim) (ok : closed c = true)
    {x : Nat} (hit : Reached c x) : x ∈ c.order := by
  have pair := Bool.and_eq_true_iff.mp ok
  induction hit with
  | seed h => exact (found _ _).mp (allFound pair.1 h)
  | @step a b link _ ih =>
    have step := allFound pair.2 link
    have earlier := (found _ _).mpr ih
    simp only [earlier, Bool.not_true, Bool.false_or, found] at step
    exact step

theorem exactSelection (c : Claim) (ok : check c = true) (x : Nat) :
    x ∈ c.selected ↔ x ∈ c.roots ∧ Reached c x := by
  simp only [check, Bool.and_eq_true, decide_eq_true_eq] at ok
  rw [ok.2]
  simp only [List.mem_filter, found]
  exact and_congr_right fun _ =>
    ⟨sound c c.order ok.1.1 x, complete c ok.1.2⟩

-- Validate the transport domain separately. Imported keys are local to
-- their generation. Repeated uses are legitimate under distinct roles.
def table (rows : List Declaration) : Bool :=
  let keys := rows.map Declaration.key
  decide (rows.length ≤ 256) && decide (keys.Pairwise (· < ·)) &&
    allOf rows fun d => decide (d.imports.length ≤ 64) &&
      decide ((d.imports.map Prod.fst).Nodup) &&
      allOf d.imports fun dep => has keys dep.2

def domain (c : Claim) : Bool :=
  let keys := c.current.map Declaration.key
  table c.prior && table c.current && !c.roots.isEmpty &&
    decide (c.roots.Pairwise (· < ·)) && decide (c.revoked.Pairwise (· < ·)) &&
    decide c.order.Nodup && allOf (c.roots ++ c.revoked) (has keys)

def accepts (c : Claim) : Bool := domain c && check c

-- Walk *from* a root down each current import path. Unlike a reverse
-- index, the path supplies its actual declaration, role and premise.
inductive Uses (c : Claim) (root : Nat) : Nat → Prop
  | self : Uses c root root
  | premise {d : Declaration} {role key} : Uses c root d.key → d ∈ c.current →
      (role, key) ∈ d.imports → Uses c root key

-- Keep membership witnesses constructive under the propext-only audit.
private theorem mapped {α β : Type} (f : α → β) {xs : List α} {x} (h : x ∈ xs) :
    f x ∈ xs.map f := by
  induction h with
  | head => exact .head _
  | tail _ _ ih => exact .tail _ ih

private theorem origin {α β : Type} (f : α → β) (xs : List α) (y : β) (h : y ∈ xs.map f) :
    ∃ x ∈ xs, f x = y := by
  induction xs with
  | nil => contradiction
  | cons x xs ih =>
    rcases List.mem_cons.mp h with eq | tail
    · exact ⟨x, .head _, eq.symm⟩
    obtain ⟨z, mem, hz⟩ := ih tail
    exact ⟨z, .tail _ mem, hz⟩

private theorem through {α β : Type} (f : α → List β) {xs : List α} {x y}
    (mem : x ∈ xs) (hit : y ∈ f x) : y ∈ xs.flatMap f := by
  induction mem with
  | head => exact List.mem_append_left _ hit
  | tail _ _ ih => exact List.mem_append_right _ ih

private theorem currentEdge (c : Claim) (d : Declaration) (h : d ∈ c.current)
    (role key : Nat) (use : (role, key) ∈ d.imports) : (key, d.key) ∈ edges c := by
  unfold edges
  refine through _ (x := d) ?_ (mapped (fun dep => (dep.2, d.key)) use)
  split
  · exact List.mem_append_right _ h
  · exact h

theorem untouched (c : Claim) (ok : accepts c = true)
    {root key} (mandatory : root ∈ c.roots) (skip : root ∉ c.selected)
    (path : Uses c root key) : ¬ Reached c key := by
  induction path with
  | self =>
    intro hit
    exact skip ((exactSelection c (Bool.and_eq_true_iff.mp ok).2 _).mpr ⟨mandatory, hit⟩)
  | premise _ h use ih =>
    intro hit
    exact ih (.step (currentEdge c _ h _ _ use) hit)

theorem present (c : Claim) (ok : accepts c = true)
    {root key} (mandatory : root ∈ c.roots) (path : Uses c root key) :
    ∃ d ∈ c.current, d.key = key := by
  have shape := (Bool.and_eq_true_iff.mp ok).1
  simp only [domain, Bool.and_eq_true] at shape
  apply origin Declaration.key c.current key
  apply (found _ _).mp
  cases path with
  | self => exact allFound shape.2 (List.mem_append_left _ mandatory)
  | premise _ h use =>
    have rows := shape.1.1.1.1.1.2
    exact allFound (Bool.and_eq_true_iff.mp (allFound (Bool.and_eq_true_iff.mp rows).2 h)).2 use

-- A denial trace only certifies freedom from the current denial seeds.
-- It cannot establish equality to an earlier generation of declarations.
theorem boundary (c : Claim) (ok : accepts c = true)
    {root key} (mandatory : root ∈ c.roots) (skip : root ∉ c.selected)
    (path : Uses c root key) :
    ∃ d ∈ c.current, d.key = key ∧ key ∉ c.revoked ∧
      (c.revoked = [] → d ∈ c.prior) := by
  obtain ⟨d, mem, eq⟩ := present c ok mandatory path
  have outside : key ∉ seeds c := fun seed => untouched c ok mandatory skip path (.seed seed)
  refine ⟨d, mem, eq, ?_, ?_⟩
  · cases h : c.revoked with
    | nil => simp
    | cons x xs =>
      simp only [seeds, h, List.isEmpty_cons, Bool.false_eq_true, ite_false] at outside
      exact outside
  · intro empty
    by_cases earlier : d ∈ c.prior
    · exact earlier
    exfalso
    apply outside
    simp only [seeds, empty, List.isEmpty_nil, ite_true]
    rw [← eq]
    apply mapped Declaration.key
    exact List.mem_filter.mpr ⟨List.mem_append_right _ mem, decide_eq_true (Or.inl earlier)⟩

-- The old reachability witness need not visit an unchanged cycle. Check
-- each generation separately: their union need not itself be acyclic.
abbrev Levels := List (Nat × Nat)

def level (key : Nat) : Levels → Nat
  | [] => 0
  | (x,n) :: rest => if x = key then n else level key rest

def layered (rows : List Declaration) (ranks : Levels) : Bool :=
  decide (ranks.map Prod.fst = rows.map Declaration.key) &&
    allOf rows fun d =>
      decide (level d.key ranks < rows.length) &&
      (allOf d.imports fun dep => decide (level dep.2 ranks < level d.key ranks)) &&
      (decide (level d.key ranks = 0) ||
        anyOf d.imports fun dep => decide (level d.key ranks = level dep.2 ranks + 1))

def certified (c : Claim) : Bool :=
  accepts c && layered c.prior c.before && layered c.current c.after

inductive Path (rows : List Declaration) : Nat → Nat → Nat → Prop
  | stop (x) : Path rows x x 0
  | step {d : Declaration} {role next last n} : d ∈ rows → (role,next) ∈ d.imports →
      Path rows next last n → Path rows d.key last (n+1)

variable {rows : List Declaration} {ranks : Levels} {x y n : Nat}

theorem pathBound (ok : layered rows ranks = true) (path : Path rows x y n) :
    level y ranks + n ≤ level x ranks := by
  induction path with
  | stop => exact Nat.le_refl _
  | step mem edge _ ih =>
    have valid := allFound (Bool.and_eq_true_iff.mp ok).2 mem
    have edges := (Bool.and_eq_true_iff.mp (Bool.and_eq_true_iff.mp valid).1).2
    exact Nat.lt_of_le_of_lt ih (of_decide_eq_true (allFound edges edge))

theorem acyclic (ok : layered rows ranks = true) (closed : Path rows x x n) : n = 0 := by
  have bound := pathBound ok closed
  cases n with
  | zero => rfl
  | succ n => exact False.elim ((Nat.not_lt_of_ge (Nat.le_add_right _ _)) bound)

-- The reported number is attained, not merely an upper bound or a
-- topological position. Every positive value has a predecessor witness.
theorem attained (domainOk : table rows = true) (ok : layered rows ranks = true)
    (d : Declaration) (mem : d ∈ rows) : ∃ last, Path rows d.key last (level d.key ranks) := by
  generalize eq : level d.key ranks = k
  induction k generalizing d with
  | zero => exact ⟨_, .stop d.key⟩
  | succ k ih =>
    have valid := allFound (Bool.and_eq_true_iff.mp ok).2 mem
    rcases splitOr (Bool.and_eq_true_iff.mp valid).2 with zero | support
    · exact False.elim ((Nat.succ_ne_zero k) (eq.symm.trans (of_decide_eq_true zero)))
    obtain ⟨⟨role, key⟩, dep, atDepth⟩ := anyFound support
    have height : level d.key ranks = level key ranks + 1 := of_decide_eq_true atDepth
    have deps := (Bool.and_eq_true_iff.mp (allFound (Bool.and_eq_true_iff.mp domainOk).2 mem)).2
    have present : key ∈ rows.map Declaration.key := (found _ _).mp (allFound deps dep)
    obtain ⟨next, member, same⟩ := origin Declaration.key rows key present
    have rank : level next.key ranks = k := by
      rw [same]
      exact Nat.succ.inj (height.symm.trans eq)
    obtain ⟨last, path⟩ := ih next member rank
    rw [same] at path
    exact ⟨last, .step mem dep path⟩

-- Use only unselected paths in the two-generation edit relation. A
-- revocation trace alone cannot compare the two sets of declarations.
private theorem transfer (c : Claim) (edit : c.revoked = [])
    (fromRows toRows : List Declaration)
    (both : ∀ d ∈ fromRows, d ∈ c.prior ++ c.current)
    (side : ∀ d, d ∉ toRows → d ∉ c.prior ∨ d ∉ c.current)
    (path : Path fromRows x y n) (clear : ¬ Reached c x) : Path toRows x y n := by
  induction path with
  | stop => exact .stop _
  | @step d role dep last count mem used _ ih =>
    have source := both d mem
    have target : d ∈ toRows := by
      by_cases existsHere : d ∈ toRows
      · exact existsHere
      apply False.elim
      apply clear
      apply Reached.seed
      simp only [seeds, edit, List.isEmpty_nil, ite_true]
      exact mapped Declaration.key (List.mem_filter.mpr ⟨source, decide_eq_true (side d existsHere)⟩)
    have edge : (dep,d.key) ∈ edges c := by
      simp only [edges, edit, List.isEmpty_nil, ite_true]
      exact through _ source (mapped (fun pair => (pair.2, d.key)) used)
    exact .step target used (ih fun hit => clear (.step edge hit))

-- Even if unrelated edits change the graph's longest chain, every
-- declaration used by an unselected mandatory root keeps its depth.
theorem stableDepth (c : Claim) (ok : certified c = true) (edit : c.revoked = [])
    {root key} (mandatory : root ∈ c.roots) (skip : root ∉ c.selected)
    (path : Uses c root key) : level key c.before = level key c.after := by
  obtain ⟨left, after⟩ := Bool.and_eq_true_iff.mp ok
  obtain ⟨accepted, before⟩ := Bool.and_eq_true_iff.mp left
  obtain ⟨d, mem, eq, _, prior⟩ := boundary c accepted mandatory skip path
  have clear := untouched c accepted mandatory skip path
  have shape := (Bool.and_eq_true_iff.mp accepted).1
  simp only [domain, Bool.and_eq_true] at shape
  obtain ⟨a, earlier⟩ := attained shape.1.1.1.1.1.1 before d (prior edit)
  obtain ⟨b, later⟩ := attained shape.1.1.1.1.1.2 after d mem
  rw [eq] at earlier later
  have toCurrent := transfer c edit c.prior c.current
    (fun _ h => List.mem_append_left _ h) (fun _ h => .inr h) earlier clear
  have toPrior := transfer c edit c.current c.prior
    (fun _ h => List.mem_append_right _ h) (fun _ h => .inl h) later clear
  exact Nat.le_antisymm (Nat.le_trans (Nat.le_add_left _ _) (pathBound after toCurrent))
    (Nat.le_trans (Nat.le_add_left _ _) (pathBound before toPrior))
end Impact

open Lean
run_cmd do
  for root in [``Impact.seeds, ``Impact.edges, ``Impact.check, ``Impact.sound, ``Impact.complete,
               ``Impact.exactSelection, ``Impact.accepts, ``Impact.untouched, ``Impact.present,
               ``Impact.boundary, ``Impact.certified, ``Impact.pathBound, ``Impact.acyclic,
               ``Impact.attained, ``Impact.stableDepth] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let input ← IO.FS.readFile "impact.json"
  let trials ← IO.ofExcept (Json.parse input >>= (fromJson? (α := List Impact.Claim)))
  IO.println (toJson (trials.map fun c => [Impact.check c, Impact.accepts c, Impact.certified c])).compress
