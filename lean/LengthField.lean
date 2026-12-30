import SliceBounds

namespace LengthField
open SliceBounds

abbrev Bytes := Slice (Fin 256)

def declared (s : Bytes) (h : 2 ≤ s.size) : Nat :=
  (s.get ⟨0, Nat.lt_of_lt_of_le (by decide : 0 < 2) h⟩).val + (s.get ⟨1, h⟩).val * 256

theorem headerFits (s : Bytes) (h : 2 ≤ s.size) : declared s h ≤ 65535 := by
  unfold declared
  exact Nat.add_le_add (Nat.le_of_lt_succ (Fin.isLt _))
    (Nat.mul_le_mul_right 256 (Nat.le_of_lt_succ (Fin.isLt _)))

inductive Result (size : Nat) where
  | shortHeader
  | overflow
  | shortPayload
  | field (r : Span size) (bounded : r.start + r.count ≤ 65535)

-- Every operation emits its own event. A fetch must carry an in-bounds index.
inductive Step (size : Nat) where
  | guard | fetch (i : Fin size) | decode | borrow

structure Run (size : Nat) where
  result : Result size
  trace : List (Step size)

def step {n} (op : Step n) (r : Run n) : Run n := ⟨r.result, op :: r.trace⟩

def guardThen {n} (p : Prop) [Decidable p] (failure : Result n) (next : p → Run n) :=
  if h : p then step .guard (next h) else ⟨failure, [.guard]⟩

def fetch (s : Bytes) (i : Fin s.size) (next : Fin 256 → Run s.size) :=
  step (.fetch i) (next (s.get i))

def parse (s : Bytes) : Run s.size :=
  guardThen (2 ≤ s.size) .shortHeader fun h =>
  fetch s ⟨0, Nat.lt_of_lt_of_le (by decide : 0 < 2) h⟩ fun lo =>
  fetch s ⟨1, h⟩ fun hi =>
  step .decode <|
    let n := lo.val + hi.val * 256
    guardThen (n ≤ 65535 - 2) .overflow fun word =>
    guardThen (n ≤ s.size - 2) .shortPayload fun body =>
    let span : Span s.size := ⟨2, n, (fitsRemaining h).mp body⟩
    ⟨.field span ((fitsRemaining (by decide : 2 ≤ 65535)).mp word), [.borrow]⟩

/-- State the outcomes with mathematical end offsets independently of
    the executable checks on remaining capacity. Overflow has priority. -/
def Contract (s : Bytes) : Result s.size → Prop
  | .shortHeader => s.size < 2
  | .overflow => ∃ h : 2 ≤ s.size, 65535 < 2 + declared s h
  | .shortPayload => ∃ h : 2 ≤ s.size, 2 + declared s h ≤ 65535 ∧ s.size < 2 + declared s h
  | .field r _ => ∃ h : 2 ≤ s.size, r.start = 2 ∧ r.count = declared s h ∧
      r.rest.start = 2 + declared s h ∧ r.rest.start + r.rest.count = s.size ∧
      (∀ i, i < r.count → (s.view r).read i = s.read (2 + i)) ∧
      (∀ i, i < r.rest.count → (s.view r.rest).read i = s.read (2 + declared s h + i))

/-- The nonrecursive parser returns a specified result in at most seven
    abstract steps, independently of payload and trailing input lengths. -/
theorem total (s : Bytes) :
    Contract s (parse s).result ∧ (parse s).trace.length ≤ 7 := by
  unfold parse guardThen fetch
  by_cases h : 2 ≤ s.size
  · rw [dite_eq_left h]
    dsimp only
    have cap := fitsRemaining (count := declared s h) (by decide : 2 ≤ 65535)
    by_cases w : declared s h ≤ 65535 - 2
    · unfold declared at w
      rw [dite_eq_left w]
      by_cases b : declared s h ≤ s.size - 2
      · unfold declared at b
        rw [dite_eq_left b]
        exact ⟨⟨h, rfl, rfl, rfl, Nat.add_sub_of_le ((fitsRemaining h).mp b),
          fun i hi => viewRead _ _ i hi, fun i hi => viewRead _ _ i hi⟩, (by decide : 7 ≤ 7)⟩
      · unfold declared at b
        rw [dite_eq_right b]
        exact ⟨⟨h, cap.mp w, Nat.lt_of_not_ge (fun e => b ((fitsRemaining h).mpr e))⟩, (by decide : 6 ≤ 7)⟩
    · unfold declared at w
      rw [dite_eq_right w]
      exact ⟨⟨h, Nat.lt_of_not_ge (fun e => w (cap.mpr e))⟩, (by decide : 5 ≤ 7)⟩
  · rw [dite_eq_right h]
    exact ⟨Nat.lt_of_not_ge h, (by decide : 1 ≤ 7)⟩

end LengthField
