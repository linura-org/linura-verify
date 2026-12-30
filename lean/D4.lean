import D2

namespace D4
open A5 F3

/-- Zero-based arena with a 16-byte stride. The exclusive end must also
    be representable as an unsigned 32-bit offset. -/
def stride : Nat := 16
def maxOffset : Nat := 4294967295
def policy : String × Nat := ("F3/slot16-u32/v1", 208)

abbrev Peaks := Nat × Nat
abbrev Layout := Nat × Nat

def start (i : Nat) := stride * i
def stop (i : Nat) := start i + stride

/-- End of the operand region, then end of the entire arena. -/
def layout (p : Peaks) : Layout := (start p.1, start (p.1 + p.2))

inductive Refusal
  | zero
  | overflow
  | overBudget

def reserve (budget : Nat) (p : Peaks) : Except Refusal Layout :=
  if budget = 0 ∨ p.1 = 0 ∨ p.2 = 0 then .error .zero
  else if maxOffset < budget ∨ maxOffset < (layout p).2 then .error .overflow
  else if budget < (layout p).2 then .error .overBudget
  else .ok (layout p)

structure Fits (budget : Nat) (p : Peaks) : Prop where
  positive : 0 < budget ∧ 0 < p.1 ∧ 0 < p.2
  total : (layout p).2 ≤ budget
  representable : budget ≤ maxOffset

theorem reserveExact (budget : Nat) (p : Peaks) (l : Layout) :
    reserve budget p = .ok l ↔ Fits budget p ∧ layout p = l := by
  constructor
  · intro h
    unfold reserve at h
    split at h
    · contradiction
    · rename_i nonzero
      split at h
      · contradiction
      · rename_i small
        split at h
        · contradiction
        · rename_i enough
          exact ⟨⟨⟨Nat.pos_of_ne_zero (fun e => nonzero (.inl e)),
                    Nat.pos_of_ne_zero (fun e => nonzero (.inr (.inl e))),
                    Nat.pos_of_ne_zero (fun e => nonzero (.inr (.inr e)))⟩,
                  Nat.le_of_not_gt enough, Nat.le_of_not_gt (fun e => small (.inl e))⟩,
                 Except.ok.inj h⟩
  · rintro ⟨h, rfl⟩
    have nonzero : ¬ (budget = 0 ∨ p.1 = 0 ∨ p.2 = 0) := by
      intro bad
      exact bad.elim (Nat.ne_of_gt h.positive.1)
        (fun e => e.elim (Nat.ne_of_gt h.positive.2.1) (Nat.ne_of_gt h.positive.2.2))
    have small : ¬ (maxOffset < budget ∨ maxOffset < (layout p).2) := by
      intro bad
      exact bad.elim (Nat.not_lt_of_ge h.representable)
        (Nat.not_lt_of_ge (Nat.le_trans h.total h.representable))
    rw [reserve, ite_eq_right nonzero, ite_eq_right small, ite_eq_right (Nat.not_lt_of_ge h.total)]

/-- A nonempty, aligned half-open interval within its region and address space. -/
structure Inside (lo hi i : Nat) : Prop where
  aligned : stride ∣ start i
  lower : lo ≤ start i
  nonempty : start i < stop i
  upper : stop i ≤ hi
  address : stop i ≤ maxOffset

theorem ordered {i j : Nat} (lt : i < j) : stop i ≤ start j := by
  unfold stop start
  rw [← Nat.mul_succ]
  exact Nat.mul_le_mul_left stride lt

theorem inside {a b i : Nat} (left : a ≤ i) (right : i < b)
    (small : start b ≤ maxOffset) : Inside (start a) (start b) i :=
  ⟨Nat.dvd_mul_right _ _, Nat.mul_le_mul_left _ left, Nat.lt_add_of_pos_right (by decide : 0 < stride),
   ordered right, Nat.le_trans (ordered right) small⟩

theorem separated (p : Peaks) (i j : Nat) (operand : i < p.1) :
    stop i ≤ start (p.1 + j) :=
  ordered (Nat.lt_of_lt_of_le operand (Nat.le_add_right _ _))

def Places (p : Peaks) (i : Nat) : D2.Metric → Prop
  | .operands => Inside 0 (layout p).1 i
  | .frames => Inside (layout p).1 (layout p).2 (p.1 + i)

/-- The D2 peaks need not occur at the same time. Even a pair of samples
    taken on different executions will fit in the two disjoint regions. -/
structure Covers (f : A5.Function) (budget : Nat) (p : Peaks) : Prop where
  fits : Fits budget p
  separate : ∀ i j, i < p.1 → stop i ≤ start (p.1 + j)
  samples : ∀ m env,
    (D2.trace m f.entry.target env ()).2 = exec f.entry.target env () ∧
    ∀ n ∈ (D2.trace m f.entry.target env ()).1, ∀ i, i < n → Places p i m

theorem sound (f : A5.Function) (budget : Nat) (fit : Fits budget (D2.entryPeaks f)) :
    Covers f budget (D2.entryPeaks f) := by
  refine ⟨fit, separated _, ?_⟩
  intro m env
  have within := D2.sound m f.entry.target env ()
  refine ⟨within.1, ?_⟩
  intro n hn i live
  have lt := Nat.lt_of_lt_of_le live (within.2 n hn)
  have last := Nat.le_trans fit.total fit.representable
  cases m with
  | operands =>
    have split : (layout (D2.entryPeaks f)).1 ≤ maxOffset :=
      Nat.le_trans (Nat.mul_le_mul_left stride (Nat.le_add_right _ _)) last
    exact inside (Nat.zero_le i) lt split
  | frames =>
    exact inside (Nat.le_add_right _ i) (Nat.add_lt_add_left lt _) last

abbrev Packet := (String × Nat) × D1.Limits × List Layout

def propose (peaks : D1.Limits) : Packet := (policy, peaks, peaks.map layout)

def ready (budget : Nat) (peaks : D1.Limits) : Bool :=
  peaks.all fun p => (reserve budget p).isOk

private theorem each {budget : Nat} {fs : List A5.Function}
    (ok : ready budget (fs.map D2.entryPeaks) = true) :
    ∀ f ∈ fs, Fits budget (D2.entryPeaks f) := by
  induction fs with
  | nil => exact fun _ h => False.elim (List.not_mem_nil h)
  | cons g gs ih =>
    rw [ready, List.map_cons, List.all_cons, Bool.and_eq_true] at ok
    intro f h
    cases List.mem_cons.mp h with
    | inr rest => exact ih ok.2 f rest
    | inl eq =>
      subst f
      cases h : reserve budget (D2.entryPeaks g) with
      | error _ =>
        have accepted := ok.1
        rw [h] at accepted
        cases accepted
      | ok l => exact ((reserveExact _ _ _).mp h).1

structure Certified (rows image : Program) (p : Packet) : Prop where
  occupancy : D2.Certified rows image p.2.1
  policyAndLayout : p = propose p.2.1
  coverage : ∃ fs, compile [] rows = some fs ∧ fs.map exportRow = image ∧
    fs.map D2.entryPeaks = p.2.1 ∧ ∀ f ∈ fs, Covers f policy.2 (D2.entryPeaks f)

theorem certify (rows image : Program) (p : Packet)
    (base : D2.Certified rows image p.2.1) (exactPacket : p = propose p.2.1)
    (ok : ready policy.2 p.2.1 = true) : Certified rows image p := by
  obtain ⟨fs, eq, target, limits, _⟩ := base.coverage
  rw [← limits] at ok
  exact ⟨base, exactPacket, fs, eq, target, limits, fun f h => sound f _ (each ok f h)⟩

end D4
