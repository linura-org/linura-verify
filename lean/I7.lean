import I6

namespace I7
open I4 I6 A5

abbrev Part := Band × Witness
abbrev Sheet := List Part

/-- Inclusive adjacent slices, each within the I6 tuple limit. -/
def adjacent (lo hi : Nat) : Sheet → Bool
  | [] => decide (lo = hi + 1)
  | ((a, b), _) :: tail =>
    decide (lo = a ∧ a ≤ b ∧ b ≤ hi ∧ b < a + 32) && adjacent (b + 1) hi tail

def valid (input result : Band) (parts : Sheet) : Bool :=
  decide (input.1 ≤ input.2 ∧ input.2 < 256 ∧ result.1 ≤ result.2 ∧ result.2 < 256 ∧
    parts.length ≤ 16) && adjacent input.1 input.2 parts

def hits (x : Nat) (parts : Sheet) := parts.filter fun p => inside p.1 x

/-- Count actual occurrences. Duplicate intervals cannot give a second proof
    of coverage, and the partition includes no input outside the contract. -/
theorem coverage (lo hi : Nat) (parts : Sheet) (ok : adjacent lo hi parts = true) (x : Nat) :
    (hits x parts).length = if lo ≤ x ∧ x ≤ hi then 1 else 0 := by
  induction parts generalizing lo with
  | nil =>
    have eq : lo = hi + 1 := of_decide_eq_true ok
    rw [ite_eq_right (fun h => Nat.not_lt_of_ge h.2 (eq ▸ h.1 : hi + 1 ≤ x))]
    rfl
  | cons p tail ih =>
    obtain ⟨⟨a,b⟩, w⟩ := p
    rw [adjacent, Bool.and_eq_true] at ok
    obtain ⟨rfl, _, last, _⟩ := of_decide_eq_true ok.1
    have rest := ih _ ok.2
    unfold hits at rest ⊢
    rw [List.filter_cons]
    by_cases inHead : lo ≤ x ∧ x ≤ b
    · rw [ite_eq_left (show inside (lo,b) x = true from decide_eq_true inHead), List.length_cons,
        rest, ite_eq_right (fun h => Nat.not_lt_of_ge inHead.2 h.1),
        ite_eq_left (And.intro inHead.1 (Nat.le_trans inHead.2 last))]
    · rw [ite_eq_right (fun h : inside (lo,b) x = true => inHead (of_decide_eq_true h)), rest]
      have bounds : lo ≤ b := (of_decide_eq_true ok.1).2.1
      have same : b + 1 ≤ x ∧ x ≤ hi ↔ lo ≤ x ∧ x ≤ hi :=
        ⟨fun h => ⟨Nat.le_trans bounds (Nat.le_of_lt h.1), h.2⟩,
         fun h => ⟨Nat.lt_of_not_ge (fun hx => inHead ⟨h.1, hx⟩), h.2⟩⟩
      simp only [same]

private theorem member (d : Band) (ps : Sheet) (ok : adjacent d.1 d.2 ps = true)
    (xs : List Nat) : accepts [d] xs = true ↔ ∃ p ∈ ps, accepts [p.1] xs = true := by
  cases xs with
  | nil => exact ⟨nofun, fun ⟨_, _, h⟩ => nomatch h⟩
  | cons x tail =>
    cases tail with
    | cons =>
      constructor
      · intro h
        rw [accepts, Bool.and_eq_true] at h
        cases h.2
      · intro ⟨_, _, h⟩
        rw [accepts, Bool.and_eq_true] at h
        cases h.2
    | nil =>
      have count := coverage _ _ _ ok x
      constructor
      · intro h
        rw [accepts, Bool.and_eq_true] at h
        rw [ite_eq_left (of_decide_eq_true h.1)] at count
        obtain ⟨p, mem⟩ := List.length_pos_iff_exists_mem.mp (show 0 < (hits x ps).length by rw [count]; decide)
        obtain ⟨m, inPart⟩ := List.mem_filter.mp mem
        exact ⟨p, m, by rw [accepts, Bool.and_eq_true]; exact ⟨inPart, rfl⟩⟩
      · intro ⟨p, mem, h⟩
        rw [accepts, Bool.and_eq_true] at h ⊢
        have pos : 0 < (hits x ps).length :=
          List.length_pos_iff_exists_mem.mpr ⟨p, List.mem_filter.mpr ⟨mem, h.1⟩⟩
        rw [count] at pos
        split at pos
        · exact ⟨decide_eq_true (by assumption), rfl⟩
        · cases pos

/-- Deterministic reporting order. Every partition is checked, even when
    an earlier one already refutes the contract. -/
def finding : Sheet → Witness
  | [] => none
  | (_, none) :: rest => finding rest
  | (_, some violation) :: _ => some violation

private theorem selected (ps : Sheet) :
    match finding ps with
    | none => ∀ p ∈ ps, p.2 = none
    | some w => ∃ p ∈ ps, p.2 = some w := by
  induction ps with
  | nil => exact fun _ h => nomatch h
  | cons p tail ih =>
    obtain ⟨band, w⟩ := p
    cases w with
    | some w => exact ⟨_, .head _, rfl⟩
    | none =>
      rw [finding]
      cases h : finding tail with
      | none =>
        rw [h] at ih
        intro p mem
        cases mem with
        | head => rfl
        | tail _ mem => exact ih p mem
      | some w =>
        rw [h] at ih
        obtain ⟨p, mem, eq⟩ := ih
        exact ⟨p, .tail _ mem, eq⟩

theorem compose (f : Run) (input result : Band) (ps : Sheet)
    (ok : adjacent input.1 input.2 ps = true)
    (each : ∀ p ∈ ps, Claim f [p.1] result p.2) : Claim f [input] result (finding ps) := by
  have pick := selected ps
  cases h : finding ps with
  | none =>
    rw [h] at pick
    intro xs legal
    obtain ⟨p, mem, allowed⟩ := (member input ps ok xs).mp legal
    have localClaim := each p mem
    rw [pick p mem] at localClaim
    exact localClaim xs allowed
  | some w =>
    rw [h] at pick
    obtain ⟨p, mem, eq⟩ := pick
    obtain ⟨xs, observed⟩ := w
    have localClaim := each p mem
    rw [eq, Claim] at localClaim
    refine ⟨?_, (member input ps ok xs).mpr ⟨p, mem, localClaim.2.1⟩, localClaim.2.2⟩
    intro promise
    apply localClaim.1
    intro args legal
    exact promise args ((member input ps ok args).mpr ⟨p, mem, legal⟩)

def verify (f : Run) (result : Band) : Sheet → Bool
  | [] => true
  | p :: rest => check f [p.1] result p.2 && verify f result rest

private theorem perPart (f : Run) (result : Band) (ps : Sheet) (ok : verify f result ps = true) :
    ∀ p ∈ ps, check f [p.1] result p.2 = true := by
  induction ps with
  | nil => exact fun _ h => nomatch h
  | cons p tail ih =>
    rw [verify, Bool.and_eq_true] at ok
    intro a mem
    cases mem with
    | head => exact ok.1
    | tail _ h => exact ih ok.2 a h

def unary (rows : Program) (i : Nat) : Bool :=
  match (rows.drop i).head? with
  | none => false
  | some (_, sig, _) => sig == [2, 2]

structure Certified (rows image : Program) (i : Nat) (input result : Band) (ps : Sheet) : Prop where
  signature : unary rows i = true
  linked : F3.Certified rows image
  layout : valid input result ps = true
  exactCoverage : ∀ x, (hits x ps).length = if input.1 ≤ x ∧ x ≤ input.2 then 1 else 0
  partitions : ∀ p ∈ ps, Stack rows image i [p.1] result p.2
  sourceClaim : Claim (run rows i false) [input] result (finding ps)
  targetClaim : Claim (run rows i true) [input] result (finding ps)

theorem certify (rows image : Program) (i : Nat) (input result : Band) (ps : Sheet)
    (typed : A5.Certified rows) (binding : F3.image rows = image)
    (signature : unary rows i = true)
    (layout : valid input result ps = true) (verified : verify (run rows i false) result ps = true) :
    Certified rows image i input result ps := by
  have adm := layout
  rw [valid, Bool.and_eq_true] at adm
  have adj := adm.2
  have parts : ∀ p ∈ ps, Stack rows image i [p.1] result p.2 := fun p h =>
    stack _ _ _ _ _ _ (source _ _ _ _ _ typed (perPart _ _ _ verified p h)) binding
  exact ⟨signature, F3.certify _ _ typed binding, layout, coverage _ _ _ adj, parts,
    compose _ _ _ _ adj fun p h => (parts p h).source.claim,
    compose _ _ _ _ adj fun p h => (parts p h).claim⟩

end I7
