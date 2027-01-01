import MutableViews
import Lean

namespace PairProgram
open SliceBounds SharedViews MutableViews

structure Program where
  leftEnd : Bool
  rightEnd : Bool
  leftEmpty : Bool
  rightEmpty : Bool
  forward : Bool
  reverse : Bool
  firstWins : Bool
  deriving Lean.FromJson, DecidableEq

def required : Program := ⟨true, true, true, true, true, true, true⟩
def accepts (p : Program) := decide (p = required)

def within (inclusive : Bool) (x y : Nat) :=
  if inclusive then decide (x ≤ y) else decide (x < y)

def extent (inclusive : Bool) (limit n a b : Nat) :=
  decide (a+b ≤ limit) && within inclusive (a+b) n

def separate (p : Program) (a b c d : Nat) :=
  (p.leftEmpty && decide (b = 0)) || (p.rightEmpty && decide (d = 0)) ||
    within p.forward (a+b) c || within p.reverse (c+d) a

def select (p : Program) (limit n a b c d : Nat) : Bool × Bool :=
  let x := extent p.leftEnd limit n a b
  let y := extent p.rightEnd limit n c d
  if x && y then
    if separate p a b c d then (true, true)
    else (p.firstWins, !p.firstWins)
  else (x, y)

variable {α : Type} {n : Nat}

def sequential (s : Owner α n) (a b c d : Nat) : Bool × Bool :=
  match borrow s a b with
  | none => (false, (borrow s c d).isSome)
  | some (_, t) => (true, (borrow t c d).isSome)

theorem bound (limit a b : Nat) (size : n ≤ limit) :
    extent true limit n a b = decide (a+b ≤ n) := by
  by_cases fit : a+b ≤ n
  · rw [extent, decide_eq_true (Nat.le_trans fit size)]
    rfl
  · simp only [extent, within, ↓reduceIte, decide_eq_false fit, Bool.and_false]

theorem separated (r q : Span n) :
    separate required r.start r.count q.start q.count = decide (Apart q r) := by
  have eq : separate required r.start r.count q.start q.count = true ↔ Apart r q := by
    simp only [separate, required, within, ↓reduceIte, Bool.true_and, Bool.or_eq_true,
      decide_eq_true_eq, Apart, or_assoc]
  by_cases h : Apart q r
  · rw [decide_eq_true h]
    exact eq.mpr (swap h)
  · rw [decide_eq_false h]
    exact Bool.eq_false_iff.mpr (fun ok => h (swap (eq.mp ok)))

theorem agreement (p : Program) (ok : accepts p = true)
    (s : Owner α n) (live : s.alive = true) (free : s.loans = [])
    (limit a b c d : Nat) (size : n ≤ limit) :
    select p limit n a b c d = sequential s a b c d := by
  have same : p = required := of_decide_eq_true ok
  subst p
  unfold select sequential
  rw [show required.leftEnd = true from rfl, show required.rightEnd = true from rfl,
      bound limit a b size, bound limit c d size]
  by_cases first : a+b ≤ n
  · let r : Span n := ⟨a,b,first⟩
    have issued : borrow s a b = some (⟨s.id,s.next⟩, issue s r) := by
      change borrow s r.start r.count = _
      rw [borrowExact live r, free]
      rfl
    rw [issued, decide_eq_true first]
    by_cases second : c+d ≤ n
    · let q : Span n := ⟨c,d,second⟩
      have allowed : available q (issue s r).loans = decide (Apart q r) := by
        change (decide (Apart q r) && available q s.loans) = _
        rw [free, available, Bool.and_true]
      have again := borrowExact (s := issue s r) live q
      rw [allowed] at again
      have guard : separate required a b c d = decide (Apart q r) := separated r q
      rw [decide_eq_true second, guard]
      dsimp only
      change _ = (true, (borrow (issue s r) q.start q.count).isSome)
      rw [again]
      by_cases good : Apart q r
      · rw [decide_eq_true good]; rfl
      · rw [decide_eq_false good]; rfl
    · rw [decide_eq_false second]
      dsimp only
      rw [borrow, dite_eq_right second]
      rfl
  · rw [decide_eq_false first, borrow, dite_eq_right first]
    dsimp only
    by_cases second : c+d ≤ n
    · let q : Span n := ⟨c,d,second⟩
      rw [decide_eq_true second]
      change _ = (false, (borrow s q.start q.count).isSome)
      rw [borrowExact live q, free]
      rfl
    · rw [borrow, dite_eq_right second, decide_eq_false second]
      rfl

theorem noAlias (p : Program) (ok : accepts p = true) (r q : Span n)
    (both : separate p r.start r.count q.start q.count = true)
    (i : Fin r.count) (j : Fin q.count) : (r.index i).val ≠ (q.index j).val := by
  have same : p = required := of_decide_eq_true ok
  rw [same, separated] at both
  exact distinct (swap (of_decide_eq_true both)) i j

structure Case where
  n : Nat
  a : Nat
  b : Nat
  c : Nat
  d : Nat
  deriving Lean.FromJson

structure Trials where
  rust : List Program
  combinations : List Program
  cases : List Case
  deriving Lean.FromJson

def outcome (i : Case) (p : Program) : Nat :=
  let (first, second) := select p (2^64-1) i.n i.a i.b i.c i.d
  (if first then 1 else 0) + (if second then 2 else 0)

end PairProgram

open Lean
run_cmd do
  for root in [``PairProgram.accepts, ``PairProgram.bound, ``PairProgram.separated,
      ``PairProgram.agreement, ``PairProgram.noAlias] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let text ← IO.FS.readFile "pair-programs.json"
  let batch ← IO.ofExcept (Json.parse text >>= (fromJson? (α := PairProgram.Trials)))
  unless batch.rust.length == 9 && batch.combinations.length == 128 && batch.cases.length == 2278 do
    throw (IO.userError "incomplete mutable pair inventory")
  let decisions := (batch.rust ++ batch.combinations).map PairProgram.accepts
  let outcomes := batch.cases.map fun i => batch.rust.map (PairProgram.outcome i)
  IO.println (toJson (decisions, outcomes)).compress
