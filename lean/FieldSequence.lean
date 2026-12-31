import LengthField

namespace FieldSequence
open SliceBounds LengthField

inductive Problem where
  | shortHeader | overflow | shortPayload

structure Fault where
  depth : Nat
  problem : Problem

/-- Absolute header offset, declared payload size and remaining levels. -/
structure Field where
  offset : Nat
  size : Nat
  depth : Nat

structure Report where
  fields : List Field
  cursor : Nat
  fault : Option Fault
  work : Nat

private def done (base : Nat) : Report := ⟨[], base, none, 1⟩

private def push (head : Field) (charge : Nat) (r : Report) : Report :=
  {r with fields := head :: r.fields, work := r.work + charge}

private def join (child tail : Report) : Report :=
  {tail with fields := child.fields ++ tail.fields, work := child.work + tail.work}

/-- Fuel follows the original byte count. Both recursive arguments are
    strictly smaller views. A failed child suppresses the entire suffix. -/
private def scan : Nat → Nat → Nat → Bytes → Report
  | 0, _, base, _ => done base
  | fuel + 1, depth, base, s =>
    if s.size = 0 then done base else
    let field := LengthField.parse s
    let charge := field.trace.length + 1
    match field.result with
    | .shortHeader => ⟨[], base, some ⟨depth, .shortHeader⟩, charge⟩
    | .overflow => ⟨[], base, some ⟨depth, .overflow⟩, charge⟩
    | .shortPayload => ⟨[], base, some ⟨depth, .shortPayload⟩, charge⟩
    | .field r _ =>
      let head := Field.mk base r.count depth
      let tail := fun _ : Unit => scan fuel depth (base + r.rest.start) (s.view r.rest)
      match depth with
      | 0 => push head charge (tail ())
      | d + 1 =>
        let child := scan fuel d (base + r.start) (s.view r)
        match child.fault with
        | some _ => push head charge child
        | none => push head charge (join child (tail ()))

def parse (depth : Nat) (s : Bytes) := scan s.size depth 0 s

def Failed (s : Bytes) : Problem → Prop
  | .shortHeader => Contract s .shortHeader
  | .overflow => Contract s .overflow
  | .shortPayload => Contract s .shortPayload

/-- Relational grammar over the mathematical single-field contract. Each
    successful header precedes its children. Only a fully consumed child
    permits a sibling. A failure records the offending header's position. -/
inductive Parsed : Nat → Nat → Bytes → List Field → Nat → Option Fault → Prop where
  | empty {d base s} : s.size = 0 → Parsed d base s [] base none
  | error {d base s e} : 0 < s.size → Failed s e →
      Parsed d base s [] base (some ⟨d, e⟩)
  | leaf {base s fields pos fault} {r : Span s.size} {cap} :
      Contract s (.field r cap) →
      Parsed 0 (base + r.rest.start) (s.view r.rest) fields pos fault →
      Parsed 0 base s (⟨base, r.count, 0⟩ :: fields) pos fault
  | innerError {d base s fields pos err} {r : Span s.size} {cap} :
      Contract s (.field r cap) →
      Parsed d (base + r.start) (s.view r) fields pos (some err) →
      Parsed (d+1) base s (⟨base, r.count, d+1⟩ :: fields) pos (some err)
  | nested {d base s children fields pos fault} {r : Span s.size} {cap} :
      Contract s (.field r cap) →
      Parsed d (base + r.start) (s.view r) children (base + r.rest.start) none →
      Parsed (d+1) (base + r.rest.start) (s.view r.rest) fields pos fault →
      Parsed (d+1) base s (⟨base, r.count, d+1⟩ :: (children ++ fields)) pos fault

theorem progress {s : Bytes} {r : Span s.size} {cap} (ok : Contract s (.field r cap)) :
    r.count + r.rest.count + 2 = s.size ∧ r.count < s.size ∧ r.rest.count < s.size := by
  obtain ⟨_, start, _⟩ := ok
  have split := SliceBounds.partition r
  rw [start, Nat.add_assoc, Nat.add_comm] at split
  have less : r.count + r.rest.count < s.size := by
    exact Nat.lt_of_lt_of_eq (Nat.lt_add_of_pos_right (by decide : 0 < 2)) split
  exact ⟨split, Nat.lt_of_le_of_lt (Nat.le_add_right _ _) less,
    Nat.lt_of_le_of_lt (Nat.le_add_left _ _) less⟩

private theorem combine {a b n inner rest cost : Nat} (partition : a + b + 2 = n)
    (left : inner ≤ a * 8 + 1) (right : rest ≤ b * 8 + 1) (step : cost ≤ 8) :
    inner + rest + cost ≤ n * 8 + 1 := by
  apply Nat.le_trans (Nat.add_le_add (Nat.add_le_add left right) step)
  rw [← partition, Nat.add_add_add_comm, Nat.add_mul, Nat.add_mul, Nat.add_assoc _ (1 + 1), Nat.add_assoc _ (2 * 8)]
  exact Nat.add_le_add_left (by decide : 1 + 1 + 8 ≤ 2 * 8 + 1) _

/-- Success ends exactly at the end of the current view. An error is
    positioned strictly inside the view, including a one-byte header. -/
def Position (base size pos : Nat) : Option Fault → Prop
  | none => pos = base + size
  | some _ => base ≤ pos ∧ pos < base + size

private theorem suffix {base n pos} {fault : Option Fault} {r : Span n}
    (h : Position (base + r.start) r.count pos fault) (last : r.start + r.count = n) :
    Position base n pos fault := by
  cases fault with
  | none => exact h.trans ((Nat.add_assoc _ _ _).trans (congrArg (base + ·) last))
  | some _ =>
    have endEq := (Nat.add_assoc base _ _).trans (congrArg (base + ·) last)
    exact ⟨Nat.le_trans (Nat.le_add_right _ _) h.1, Nat.lt_of_lt_of_eq h.2 endEq⟩

theorem position {d base s fields pos fault} (ok : Parsed d base s fields pos fault) :
    Position base s.size pos fault := by
  induction ok with
  | empty z => exact (congrArg (_ + ·) z).symm
  | error nonempty _ => exact ⟨Nat.le_refl _, Nat.lt_add_of_pos_right nonempty⟩
  | @leaf _ _ _ _ _ r _ _ _ ih => exact suffix (r := r.rest) ih (SliceBounds.partition r)
  | @innerError _ base _ _ _ _ r _ _ _ ih =>
    have le := Nat.add_le_add_left r.fits base
    rw [← Nat.add_assoc] at le
    exact ⟨Nat.le_trans (Nat.le_add_right _ _) ih.1, Nat.lt_of_lt_of_le ih.2 le⟩
  | @nested _ _ _ _ _ _ _ r _ _ _ _ _ ih => exact suffix (r := r.rest) ih (SliceBounds.partition r)

def Correct (d base : Nat) (s : Bytes) (answer : Report) : Prop :=
  Parsed d base s answer.fields answer.cursor answer.fault ∧ answer.work ≤ s.size * 8 + 1

private theorem scanCorrect (fuel d base : Nat) (s : Bytes) (room : s.size ≤ fuel) :
    Correct d base s (scan fuel d base s) := by
  induction fuel generalizing d base s with
  | zero =>
    exact ⟨.empty (Nat.eq_zero_of_le_zero room), Nat.succ_le_succ (Nat.zero_le _)⟩
  | succ fuel ih =>
    rw [scan]
    by_cases zero : s.size = 0
    · rw [ite_eq_left zero]
      exact ⟨.empty zero, Nat.succ_le_succ (Nat.zero_le _)⟩
    rw [ite_eq_right zero]
    dsimp only
    obtain ⟨field, cost⟩ := LengthField.total s
    have charge : (LengthField.parse s).trace.length + 1 ≤ 8 := Nat.succ_le_succ cost
    have nonempty := Nat.pos_of_ne_zero zero
    have localBound : (LengthField.parse s).trace.length + 1 ≤ s.size * 8 + 1 :=
      Nat.le_trans charge (Nat.le_trans (Nat.mul_le_mul_right 8 nonempty) (Nat.le_succ _))
    cases parsed : (LengthField.parse s).result with
    | shortHeader | overflow | shortPayload =>
      rw [parsed] at field
      exact ⟨.error nonempty field, localBound⟩
    | field r cap =>
      rw [parsed] at field
      obtain ⟨split, left, right⟩ := progress field
      have tail := ih d (base + r.rest.start) (s.view r.rest) (Nat.le_of_lt_succ (Nat.lt_of_lt_of_le right room))
      cases d with
      | zero =>
        refine ⟨.leaf field tail.1, ?_⟩
        have bound := combine split (Nat.zero_le _) tail.2 charge
        rw [Nat.zero_add] at bound
        exact bound
      | succ d =>
        dsimp only
        have child := ih d (base + r.start) (s.view r) (Nat.le_of_lt_succ (Nat.lt_of_lt_of_le left room))
        cases eq : (scan fuel d (base + r.start) (s.view r)).fault with
        | some err =>
          have sub := child.1
          rw [eq] at sub
          simp only [Correct, push, eq]
          exact ⟨.innerError field sub, combine split child.2 (Nat.zero_le _) charge⟩
        | none =>
          have sub := child.1
          rw [eq] at sub
          have consumed := position sub
          change (scan fuel d (base + r.start) (s.view r)).cursor = base + r.start + r.count at consumed
          rw [Nat.add_assoc] at consumed
          rw [consumed] at sub
          exact ⟨.nested field sub tail.1, combine split child.2 tail.2 charge⟩

theorem total (depth : Nat) (s : Bytes) : Correct depth 0 s (parse depth s) :=
  scanCorrect _ _ _ _ (Nat.le_refl _)

/-- Byte identity through any number of nested payload and suffix views. -/
def Origin (root : Bytes) (base : Nat) (s : Bytes) : Prop :=
  base + s.size ≤ root.size ∧ ∀ i, i < s.size → s.read i = root.read (base + i)

theorem subview {root base s} (h : Origin root base s) (r : Span s.size) :
    Origin root (base + r.start) (s.view r) := by
  constructor
  · rw [Nat.add_assoc]
    exact Nat.le_trans (Nat.add_le_add_left r.fits _) h.1
  · intro i bound
    rw [viewRead s r i bound, h.2 (r.start + i) (r.index ⟨i, bound⟩).isLt, Nat.add_assoc]

def Genuine (root : Bytes) (f : Field) : Prop :=
  f.offset + (2 + f.size) ≤ root.size ∧ 2 + f.size ≤ 65535 ∧
  ∃ lo hi : Fin 256, root.read f.offset = some lo ∧ root.read (f.offset + 1) = some hi ∧
    f.size = lo.val + hi.val * 256

private theorem current {root base s} (atBase : Origin root base s) {r : Span s.size} {cap}
    (ok : Contract s (.field r cap)) (d : Nat) : Genuine root ⟨base, r.count, d⟩ := by
  obtain ⟨h, start, size, _⟩ := ok
  have fits := r.fits
  rw [start] at fits cap
  have first : 0 < s.size := Nat.lt_of_lt_of_le (by decide : 0 < 2) h
  refine ⟨Nat.le_trans (Nat.add_le_add_left fits _) atBase.1, cap, s.get ⟨0, first⟩, s.get ⟨1, h⟩,
    ?_, ?_, size⟩
  · exact (atBase.2 0 first).symm.trans (readInside s 0 first)
  · exact (atBase.2 1 h).symm.trans (readInside s 1 h)

theorem genuine {d base s fields pos fault} (ok : Parsed d base s fields pos fault)
    (root : Bytes) (h : Origin root base s) : ∀ f ∈ fields, Genuine root f := by
  induction ok with
  | empty | error => exact fun _ mem => nomatch mem
  | @leaf _ _ _ _ _ r _ single _ ih | @innerError _ _ _ _ _ _ r _ single _ ih =>
    intro f mem
    cases mem with
    | head => exact current h single _
    | tail _ rest => exact ih (subview h _) f rest
  | @nested _ _ _ _ _ _ _ r _ single _ _ inner rest =>
    intro f mem
    cases mem with
    | head => exact current h single _
    | tail _ children =>
      cases List.mem_append.mp children with
      | inl yes => exact inner (subview h r) f yes
      | inr no => exact rest (subview h r.rest) f no

theorem original (depth : Nat) (s : Bytes) : ∀ f ∈ (parse depth s).fields, Genuine s f := by
  apply genuine (total depth s).1
  exact ⟨Nat.le_of_eq (Nat.zero_add _), fun i _ => by rw [Nat.zero_add]⟩

end FieldSequence
