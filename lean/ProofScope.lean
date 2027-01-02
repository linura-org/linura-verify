import ProofNodes

/- J16. A proof node can have several parents, or occur in two slots of
   one parent. Each route can supply a different number of binders. -/
namespace ProofScope
open ProofData ProofNodes

-- Pair each operand with its local binder increment. Lambda and forall
-- domains and let values see only the enclosing context.
def slots : Node → List (Nat × Nat)
  | .app f x => [(f, 0), (x, 0)]
  | .lam t b | .forallE t b => [(t, 0), (b, 1)]
  | .letE t v b => [(t, 0), (v, 0), (b, 1)]
  | .proj _ _ x => [(x, 0)]
  | .bound _ | .sort _ | .const .. | .nat _ => []

theorem operands (node : Node) : (slots node).map Prod.fst = children node := by
  cases node <;> rfl

def localNeed : Node → Nat
  | .bound index => index + 1
  | .sort _ | .const .. | .nat _ | .proj .. | .app .. | .lam .. | .forallE .. | .letE .. => 0

def read (table : Array Nat) (i : Nat) := table[i]?.getD 513

def imports (table : Array Nat) : List (Nat × Nat) → Nat
  | [] => 0
  | (j, added) :: tail => max (read table j - added) (imports table tail)

def need (table : Array Nat) (node : Node) : Nat :=
  max (localNeed node) (imports table (slots node))

private def extendTable (t : Term) (w : Array Nat) : Nat → Array Nat
  | 0 => w
  | n+1 =>
    match t[w.size]? with
    | none => w
    | some node => extendTable t (w.push (need w node)) n

def witness (t : Term) : Array Nat :=
  extendTable t #[] t.size

def row (t : Term) (w : Array Nat) (i : Nat) : Bool :=
  match t[i]? with
  | none => false
  | some node => decide (localNeed node ≤ 512 ∧ read w i = need w node)

def certificate (t : Term) (p w : Array Nat) : Bool :=
  ProofNodes.check t p && decide (w.size = t.size) && below (row t w) t.size

def check (t : Term) (p w : Array Nat) : Bool :=
  certificate t p w && decide (read w (t.size - 1) = 0)

inductive AtDepth (t : Term) : Nat → Nat → Prop where
  | root : AtDepth t (t.size - 1) 0
  | step {i j d k node} : AtDepth t i d → t[i]? = some node → (j, k) ∈ slots node →
      AtDepth t j (d+k)

def Closed (t : Term) : Prop :=
  ∀ i d x, AtDepth t i d → t[i]? = some (.bound x) → x < d

private theorem covers (w : Array Nat) (xs : List (Nat × Nat)) (d : Nat) :
    imports w xs ≤ d ↔ ∀ j k, (j,k) ∈ xs → read w j ≤ d+k := by
  induction xs with
  | nil => exact ⟨fun _ _ _ h => (by cases h), fun _ => Nat.zero_le _⟩
  | cons pair xs ih =>
    obtain ⟨a,b⟩ := pair
    rw [imports, Nat.max_le, Nat.sub_le_iff_le_add, ih]
    constructor
    · rintro ⟨head, tail⟩ j k edge
      cases edge with
      | head => exact head
      | tail _ h => exact tail _ _ h
    · intro all
      exact ⟨all _ _ (.head _), fun j k h => all j k (.tail _ h)⟩

variable {t : Term} {p w : Array Nat}

private theorem validRow (ok : certificate t p w = true)
    {i node} (hi : i < t.size) (entry : t[i]? = some node) :
    read w i = need w node := by
  have good := each _ _ (Bool.and_eq_true_iff.mp ok).2 i hi
  rw [row, entry] at good
  exact (of_decide_eq_true good).2

private theorem occurrence {j k : Nat} {xs : List (Nat × Nat)}
    (edge : (j,k) ∈ xs) : j ∈ xs.map Prod.fst := by
  induction xs with
  | nil => cases edge
  | cons a xs ih =>
    cases edge with
    | head => exact .head _
    | tail _ h => exact .tail _ (ih h)

private theorem prior (order : Backward t) {i j k node}
    (hi : i < t.size) (entry : t[i]? = some node) (edge : (j,k) ∈ slots node) : j < i := by
  apply order i hi
  rw [uses, entry]
  change j ∈ children node
  rw [← operands]
  exact occurrence edge

-- Check every route from the root, including distinct uses of a shared
-- expression. No expansion of the DAG is needed to check the table.
theorem sound (ok : check t p w = true) : Closed t := by
  rw [check, Bool.and_eq_true, decide_eq_true_eq] at ok
  have graph := ProofNodes.sound _ _ (Bool.and_eq_true_iff.mp (Bool.and_eq_true_iff.mp ok.1).1).1
  have eachPath : ∀ i d, AtDepth t i d → i < t.size ∧ read w i ≤ d := by
    intro i d path
    induction path with
    | root => exact ⟨Nat.sub_lt graph.1 (Nat.zero_lt_succ 0), Nat.le_of_eq ok.2⟩
    | step parent entry edge ih =>
      have bound := ih.2
      rw [validRow ok.1 ih.1 entry, need, Nat.max_le] at bound
      exact ⟨Nat.lt_trans (prior graph.2.2.1 ih.1 entry edge) ih.1, (covers _ _ _).mp bound.2 _ _ edge⟩
  intro i d x path entry
  obtain ⟨hi, h⟩ := eachPath i d path
  rw [validRow ok.1 hi entry, need, Nat.max_le] at h
  exact h.1

theorem complete (ok : certificate t p w = true) (closed : Closed t) :
    check t p w = true := by
  have graph := ProofNodes.sound _ _ (Bool.and_eq_true_iff.mp (Bool.and_eq_true_iff.mp ok).1).1
  have bound : ∀ fuel i, i < fuel → i < t.size → ∀ d, AtDepth t i d → read w i ≤ d := by
    intro fuel
    induction fuel with
    | zero => intro i h; exact False.elim (Nat.not_lt_zero _ h)
    | succ n ih =>
      intro i smaller hi d path
      have entry := Array.getElem?_eq_getElem hi
      rw [validRow ok hi entry, need, Nat.max_le]
      refine ⟨?_, (covers _ _ _).mpr ?_⟩
      · cases h : t[i] with
        | bound x => exact closed i d x path (entry.trans (congrArg some h))
        | _ => exact Nat.zero_le _
      · intro j k edge
        have lt := prior graph.2.2.1 hi entry edge
        exact ih j (Nat.lt_of_lt_of_le lt (Nat.le_of_lt_succ smaller)) (Nat.lt_trans lt hi) _ (.step path entry edge)
  rw [check, Bool.and_eq_true, decide_eq_true_eq]
  have root := Nat.sub_lt graph.1 (Nat.zero_lt_succ 0)
  exact ⟨ok, Nat.eq_zero_of_le_zero (bound _ _ root root _ .root)⟩

end ProofScope

open Lean
run_cmd do
  for root in [``ProofScope.operands, ``ProofScope.witness, ``ProofScope.check,
      ``ProofScope.sound, ``ProofScope.complete] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"
