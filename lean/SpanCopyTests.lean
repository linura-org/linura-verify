import PairProgram
import SpanCopy
open Lean SliceBounds SharedViews MutableViews PairProgram

namespace SpanCopy

variable {α : Type} {n : Nat}

-- Reject before evaluating the first read or write.
def attempt (p : Program) (limit : Nat) (s : Owner α n)
    (_free : s.alive = true ∧ s.loans = []) (a b c d : Nat) : Bool × Owner α n :=
  if width : b = d then
    if left : a + b ≤ n then
      if right : c + d ≤ n then
        if select p limit n a b c d = (true,true) then
          (true, walk ⟨a,b,left⟩ ⟨c,d,right⟩ width s b)
        else (false, s)
      else (false, s)
    else (false, s)
  else (false,s)

theorem refused (p : Program) (limit : Nat) (s : Owner α n) (a b c d : Nat)
    (free : s.alive = true ∧ s.loans = []) (no : (attempt p limit s free a b c d).1 = false) :
    (attempt p limit s free a b c d).2 = s := by
  unfold attempt at *
  split <;> first | rfl | skip
  split <;> first | rfl | skip
  split <;> first | rfl | skip
  split
  · rename_i width left right selected
    rw [dite_eq_left width, dite_eq_left left, dite_eq_left right, ite_eq_left selected] at no
    contradiction
  · rfl

theorem eligibility (p : Program) (ok : accepts p = true)
    (limit : Nat) (s : Owner α n) (size : n ≤ limit) (free : s.alive = true ∧ s.loans = [])
    (a b c d : Nat) :
    (attempt p limit s free a b c d).1 = true ↔ b = d ∧ sequential s a b c d = (true, true) := by
  rw [← agreement p ok s free.1 free.2 limit a b c d size]
  have same : p = required := of_decide_eq_true ok
  subst p
  have fit (both : select required limit n a b c d = (true, true)) : a+b ≤ n ∧ c+d ≤ n := by
    rw [select, show required.leftEnd = true from rfl, show required.rightEnd = true from rfl,
        bound limit a b size, bound limit c d size] at both
    by_cases left : a+b ≤ n
    · by_cases right : c+d ≤ n
      · exact ⟨left, right⟩
      · rw [decide_eq_true left, decide_eq_false right] at both
        have impossible : false = true := congrArg Prod.snd both
        contradiction
    · rw [decide_eq_false left] at both
      have impossible : false = true := congrArg Prod.fst both
      contradiction
  constructor
  · intro yes
    unfold attempt at yes
    split at yes <;> try contradiction
    rename_i width
    split at yes <;> try contradiction
    split at yes <;> try contradiction
    split at yes <;> try contradiction
    exact ⟨width, by assumption⟩
  · rintro ⟨width, both⟩
    rw [attempt, dite_eq_left width, dite_eq_left (fit both).1, dite_eq_left (fit both).2, ite_eq_left both]

theorem granted (p : Program) (ok : accepts p = true)
    (limit : Nat) (s : Owner α n) (size : n ≤ limit) (src dst : Span n)
    (free : s.alive = true ∧ s.loans = []) (width : src.count = dst.count) :
    let result := attempt p limit s free src.start src.count dst.start dst.count
    (result.1 = true ↔ Apart src dst) ∧
    (result.1 = true → (∀ i, result.2.data (atDest src dst width i) = s.data (src.index i)) ∧
      (∀ j, (∀ i, j ≠ atDest src dst width i) → result.2.data j = s.data j)) := by
  have same : p = required := of_decide_eq_true ok
  subst p
  have left : extent required.leftEnd limit n src.start src.count = true :=
    (bound limit _ _ size).trans (decide_eq_true src.fits)
  have right : extent required.rightEnd limit n dst.start dst.count = true :=
    (bound limit _ _ size).trans (decide_eq_true dst.fits)
  dsimp only
  rw [attempt, dite_eq_left width, dite_eq_left src.fits, dite_eq_left dst.fits,
      select, left, right, separated]
  by_cases safe : Apart src dst
  · rw [decide_eq_true (swap safe)]
    exact ⟨⟨fun _ => safe, fun _ => rfl⟩, fun _ => copied src dst width s safe⟩
  · rw [decide_eq_false (fun h => safe (swap h))]
    exact ⟨⟨by nofun, fun h => False.elim (safe h)⟩, by nofun⟩

run_cmd do
  for root in [``outside, ``preserved, ``written, ``copied, ``refused, ``eligibility, ``granted] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

end SpanCopy

def main : IO Unit := do
  let text ← IO.FS.readFile "copies.json"
  let requests ← IO.ofExcept (Json.parse text >>= (fromJson? (α := Array PairProgram.Case)))
  unless requests.size == 2318 do throw (IO.userError "incomplete copy batch")
  let mut output := ByteArray.empty
  for q in requests do
    unless q.n ≤ 256 do throw (IO.userError "owner too large")
    let owner := initial 7 (⟨q.n, fun i => UInt8.ofNat i.val⟩ : Slice UInt8)
    let (ok, after) := SpanCopy.attempt required (2^64-1) owner ⟨rfl, rfl⟩ q.a q.b q.c q.d
    output := output.push (if ok then 1 else 0)
    for i in [:q.n] do
      if hi : i < q.n then output := output.push (after.data ⟨i,hi⟩)
  (← IO.getStdout).write output
