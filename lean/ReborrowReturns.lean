import SpanReborrow
import Lean

namespace ReborrowReturns
open SharedViews SpanReborrow

variable {α : Type} {n : Nat}

def drain (s : Scope α n) : List Loan → Option (Scope α n)
  | [] => some s
  | k :: ks => (finish s k).bind fun next => drain next ks

def accepts (path calls tail : List Loan) := decide (path = calls ++ tail)

/-- An exact prefix is necessary and sufficient for a sequence of explicit
    returns to restore the requested ancestor path. A later sibling may
    only be introduced after restoring that ancestor. -/
theorem exact (s : Scope α n) (good : Valid s) (calls tail : List Loan) :
    accepts s.path calls tail = true ↔
      ∃ t, drain s calls = some t ∧ Valid t ∧ t.path = tail := by
  simp only [accepts, decide_eq_true_eq]
  induction calls generalizing s with
  | nil =>
    constructor
    · intro h
      exact ⟨s, rfl, good, h⟩
    · rintro ⟨t, h, _, eq⟩
      cases Option.some.inj h
      exact eq
  | cons k ks ih =>
    constructor
    · intro h
      obtain ⟨r, live⟩ := good.2 k (by rw [h]; exact .head _)
      let next : Scope α n := ⟨retire s.owner k.serial, ks ++ tail⟩
      have step : finish s k = some next := by
        rw [finish, h, List.cons_append]
        simp only [ite_true, (returned _ _ _ live).1, Option.map_some]
        rfl
      obtain ⟨t, rest, valid, path⟩ := (ih next (validFinish good step).1).mp rfl
      exact ⟨t, by rw [drain, step, Option.bind_some, rest], valid, path⟩
    · rintro ⟨t, h, valid, path⟩
      rw [drain] at h
      cases step : finish s k with
      | none => rw [step] at h; cases h
      | some mid =>
        rw [step, Option.bind_some] at h
        have rest := (ih mid (validFinish good step).1).mpr ⟨t, h, valid, path⟩
        unfold finish at step
        cases start : s.path with
        | nil => rw [start] at step; cases step
        | cons a xs =>
          rw [start] at step
          by_cases eq : k = a
          · subst a
            obtain ⟨r, live⟩ := good.2 k (by rw [start]; exact .head _)
            simp only [ite_true, (returned _ _ _ live).1, Option.map_some] at step
            cases step
            exact congrArg (List.cons k) rest
          · simp only [eq, ite_false] at step
            cases step

end ReborrowReturns

open Lean
run_cmd do
  for root in [``ReborrowReturns.accepts, ``ReborrowReturns.exact] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let text ← IO.FS.readFile "returns.json"
  let trials ← IO.ofExcept (Json.parse text >>= (fromJson? (α := List (List Nat × List Nat × List Nat))))
  let loans := fun (xs : List Nat) => xs.map (fun k => SharedViews.Loan.mk 7 k)
  IO.println (toJson (trials.map fun (p, c, t) =>
    ReborrowReturns.accepts (loans p) (loans c) (loans t))).compress
