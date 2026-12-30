import A6
import D2

namespace D3
open A6

abbrev Bounds := (Nat × Nat) × (Nat × Nat)
abbrev Table := List Bounds

def limits (f : Function) : Bounds := (D1.entryLimits (link f), D2.entryPeaks (link f))

def result {t} (x : F3.Eval (F3.Stack [.scalar t])) : A5.Result t := do
  return (← x).1

/-- Each observation refers to the same guarded result, including a first fault. -/
def Covers (f : Function) (bounds : Bounds) : Prop :=
  ∀ env,
    (∀ m, let r := D1.meter m (link f).entry.target env ()
          result r.2 = eval f.flow env ∧ r.1 ≤ match m with
            | .work => bounds.1.1
            | .frames => bounds.1.2) ∧
    (∀ m, let r := D2.trace m (link f).entry.target env ()
          result r.2 = eval f.flow env ∧ ∀ n ∈ r.1, n ≤ match m with
            | .operands => bounds.2.1
            | .frames => bounds.2.2)

theorem sound (f : Function) : Covers f (limits f) := by
  intro env
  have outcome := (link f).entry.agrees env
  constructor
  · intro m
    have h := D1.sound m (link f).entry.target env ()
    exact ⟨(congrArg result h.1).trans outcome, by cases m <;> exact h.2⟩
  · intro m
    have h := D2.sound m (link f).entry.target env ()
    exact ⟨(congrArg result h.1).trans outcome, by cases m <;> exact h.2⟩

/-- Only the executed arm must agree. On a guard fault both may change. -/
def Selected {ctx t} (flag : A5.Result 1) (a b : F3.Scalar ctx t) (p q : Flow ctx t) : Prop :=
  match flag with
  | .error _ => True
  | .ok v => if 1 ≤ v.val then a = b else p = q

def code {ctx t} (flow : Flow ctx t) := (lower flow).emit []

def Lazy : Prop :=
  ∀ {ctx t} (test : F3.Scalar ctx 1) (env : A5.Frame ctx)
    (a b : F3.Scalar ctx t) (p q : Flow ctx t), Selected (test.run env) a b p q →
    (∀ m, D1.meter m (code (.early test a p)) env () =
          D1.meter m (code (.early test b q)) env ()) ∧
    (∀ m, D2.trace m (code (.early test a p)) env () =
          D2.trace m (code (.early test b q)) env ())

theorem lazyGuard : Lazy := by
  intro ctx t test env a b p q chosen
  have value := test.sound env [] ()
  constructor <;> intro m
  case' left =>
    have first := (D1.sound m (test.emit []) env ()).1.trans value
    simp only [code, lower, F3.branch, D1.meter, D1.chain, first]
  case' right =>
    have first := (D2.sound m (test.emit []) env ()).1.trans value
    simp only [code, lower, F3.branch, D2.trace, D2.chain, first]
  all_goals
    cases h : test.run env with
    | error => rfl
    | ok v =>
      rw [h] at chosen
      change (if 1 ≤ v.val then a = b else p = q) at chosen
      have ok : F3.put (s := []) (c := .scalar 1) () (.ok v) = .ok (v, ()) := rfl
      by_cases yes : 1 ≤ v.val
      · rw [ite_eq_left yes] at chosen
        subst b
        simp only [ok, yes, ite_true] <;> rfl
      · rw [ite_eq_right yes] at chosen
        subst q
        simp only [ok, yes, ite_false] <;> rfl

def artifacts (rows : Program) : A5.Program × Table :=
  match compile [] rows with
  | none => ([], [])
  | some fs => ((fs.map link).map F3.exportRow, fs.map limits)

structure Certified (rows : Program) (image : A5.Program) (bounds : Table) : Prop where
  source : A6.Certified rows
  coverage : ∃ fs, compile [] rows = some fs ∧ (fs.map link).map F3.exportRow = image ∧
    fs.map limits = bounds ∧ ∀ f ∈ fs, Covers f (limits f)
  guards : Lazy

theorem certify (rows : Program) (image : A5.Program) (bounds : Table)
    (base : A6.Certified rows) (exactArtifacts : artifacts rows = (image, bounds)) :
    Certified rows image bounds := by
  obtain ⟨fs, eq, _⟩ := base.complete
  rw [artifacts, eq] at exactArtifacts
  exact ⟨base, ⟨fs, eq, congrArg Prod.fst exactArtifacts, congrArg Prod.snd exactArtifacts,
    fun f _ => sound f⟩, lazyGuard⟩

end D3
