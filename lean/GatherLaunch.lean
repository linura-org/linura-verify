import F9

/- F9. The Rust caller traverses the input, without using the G1 state as
   an oracle. A guard failure in any lane withholds the entire transcript. -/
namespace F9.Launch
open M0 F6 Workgroup GatherNumerics

def source : String := "fn stencil(input: &[u8], width: usize, pad: u8, capacity: usize, out: &mut Vec<u8>) {\n" ++
  "    assert!((1..=16).contains(&width));\n" ++
  "    assert!(input.len() <= capacity && capacity <= 256);\n" ++
  "    assert!(input.len().div_ceil(width) * width <= 256);\n" ++
  "    out.push(0);\n" ++
  "    let flag = out.len();\n" ++
  "    out.push(1);\n" ++
  "    for (index, &value) in input.iter().enumerate() {\n" ++
  "        let local = index % width;\n" ++
  "        let peer = if local + 1 == width {\n" ++
  "            index - local\n" ++
  "        } else {\n" ++
  "            index + 1\n" ++
  "        };\n" ++
  "        let right = input.get(peer).copied().unwrap_or(pad);\n" ++
  "        let row = mix(value, right);\n" ++
  "        if row[0] != 0 {\n" ++
  "            out[flag] = 0;\n" ++
  "        }\n" ++
  "        out.extend_from_slice(&row);\n" ++
  "    }\n" ++
  "    for _ in input.len()..capacity {\n" ++
  "        out.extend_from_slice(&[3, 0, 0]);\n" ++
  "    }\n" ++
  "}\n"

variable {k : Workgroup.Launch Byte} {s : State Byte} {events : List Event}

def peerIndex (k : Workgroup.Launch Byte) (i : Nat) : Nat :=
  let offset := i % k.width
  if offset + 1 = k.width then i - offset else i + 1

theorem peerExact (valid : Valid k) (i : Nat) (active : i < k.input.length) :
    peerIndex k i = index k (peer k (owner k i)) := by
  obtain ⟨owns, same⟩ := coverage valid i active
  have bound : i % k.width < k.width := owns.2
  dsimp only [peerIndex, index, peer, owner] at *
  by_cases last : i % k.width + 1 = k.width
  · rw [ite_eq_left last, ite_eq_right (Nat.not_lt_of_ge (Nat.le_of_eq last.symm))]
    rw [Nat.add_zero]
    exact (congrArg (fun n => n - i % k.width) same.symm).trans (Nat.add_sub_cancel ..)
  · have before := Nat.lt_of_le_of_ne (Nat.succ_le_of_lt bound) last
    rw [ite_eq_right last, ite_eq_left before, ← Nat.add_assoc, same]

structure Sites where
  wa : Frames
  wb : Frames
  ca : Frames
  cb : Frames

def Available (k : Workgroup.Launch Byte) (frames : Nat → Sites)
    (addImage wrapImage : Bytes) : Prop :=
  ∀ i, i < k.input.length →
    F9.ready (frames i).wa wrapImage ∧ F9.ready (frames i).wb wrapImage ∧
    F9.ready (frames i).ca addImage ∧ F9.ready (frames i).cb addImage

def row (k : Workgroup.Launch Byte) (frames : Nat → Sites) (i : Nat) : Option Reading :=
  if h : i < k.input.length then
    let j := peerIndex k i
    let y := if inside : j < k.input.length then k.input[j] else k.pad
    let f := frames i
    F9.run f.wa f.wb f.ca f.cb k.input[i] y
  else none

def extend (rows : Option Bytes) (r : Option Reading) : Option Bytes := do
  let before ← rows
  let next ← r
  return before ++ encodeRow next

def collectRows (f : Nat → Option Reading) : Nat → Option Bytes
  | 0 => some []
  | n+1 => extend (collectRows f n) (f n)

def finish (k : Workgroup.Launch Byte) (flag : Bool) (rows : Bytes) : Bytes :=
  [0, if flag then 1 else 0] ++ rows ++
    (List.replicate (k.capacity - k.input.length) [3,0,0]).flatten

def record (k : Workgroup.Launch Byte) (f : Nat → Option Reading) : Option Bytes :=
  (collectRows f k.input.length).map (finish k (below k.input.length fun i => fits (f i)))

theorem missing {f : Nat → Option Reading} {i : Nat}
    (inside : i < k.input.length) (failed : f i = none) : record k f = none := by
  have loss : ∀ n, i < n → collectRows f n = none := by
    intro n
    induction n with
    | zero => intro impossible; exact False.elim ((Nat.not_lt_zero _) impossible)
    | succ n ih =>
      intro h
      rw [collectRows]
      rcases Nat.lt_or_eq_of_le (Nat.le_of_lt_succ h) with earlier | last
      · rw [ih earlier]; rfl
      · subst n
        rw [failed]
        cases collectRows f i <;> rfl
  rw [record, loss _ inside]
  rfl

theorem completeRows {f : Nat → Option Reading} (n : Nat)
    (present : ∀ i, i < n → (f i).isSome = true) :
    ∃ rows, collectRows f n = some rows ∧ rows.length = 3*n := by
  induction n with
  | zero => exact ⟨[], rfl, rfl⟩
  | succ n ih =>
    obtain ⟨rows, done, count⟩ := ih (fun i h => present i (Nat.lt_succ_of_lt h))
    have current := present n (Nat.lt_succ_self _)
    cases step : f n with
    | none => rw [step] at current; exact False.elim (Bool.noConfusion current)
    | some r =>
      refine ⟨rows ++ encodeRow r, ?_, ?_⟩
      · rw [collectRows, done, step]; rfl
      · have size : (encodeRow r).length = 3 := by
          unfold encodeRow
          cases r.checked <;> rfl
        rw [List.length_append, count, size, Nat.mul_succ]

theorem sameRecord (k : Workgroup.Launch Byte) (f g : Nat → Option Reading)
    (same : ∀ i, i < k.input.length → f i = g i) : record k f = record k g := by
  have parts : ∀ n, n ≤ k.input.length → collectRows f n = collectRows g n ∧
      below n (fun i => fits (f i)) = below n (fun i => fits (g i)) := by
    intro n
    induction n with
    | zero => exact fun _ => ⟨rfl, rfl⟩
    | succ n ih =>
      intro h
      obtain ⟨p, b⟩ := ih (Nat.le_of_succ_le h)
      rw [collectRows, collectRows, p, below, below, b, same n h]
      exact ⟨rfl, rfl⟩
  obtain ⟨p, b⟩ := parts _ (Nat.le_refl _)
  unfold record
  rw [p, b]

structure Guarantee (mixText caller : String) (ap wp ai wi : Bytes) : Prop where
  scalar : F9.Guarantee mixText ap wp ai wi
  spelling : caller = source
  position : ∀ (k : Workgroup.Launch Byte), Valid k → ∀ i, i < k.input.length →
    peerIndex k i = index k (peer k (owner k i))
  computes : ∀ (k : Workgroup.Launch Byte) events s, Workgroup.run k events = .ok s →
    ∀ frames, Available k frames ai wi →
    (∀ i, row k frames i = post k s i) ∧
    record k (row k frames) = record k (post k s) ∧
    (∃ rows : Bytes, rows.length = 3*k.input.length ∧ record k (row k frames) =
      some (finish k (below k.input.length fun i => fits (row k frames i)) rows)) ∧
    (below k.input.length (fun i => fits (row k frames i)) = true ↔
      ∀ (i : Nat) (h : i < k.input.length), total k.input[i] (neighbour k i) < 256)
  withdrawal : ∀ (k : Workgroup.Launch Byte) frames i, i < k.input.length →
    row k frames i = none → record k (row k frames) = none

theorem compose (ap wp ai wi : Bytes) (a : Certified .add ap ai) (w : Certified .wrap wp wi) :
    Guarantee F9.source source ap wp ai wi := by
  have scalar := F9.compose ap wp ai wi a w
  refine ⟨scalar, rfl, fun _ => peerExact, ?_, fun _ _ _ => missing⟩
  intro k events s ok frames available
  have same : ∀ i, row k frames i = post k s i := by
    intro i
    rw [row, postExact ok]
    by_cases active : i < k.input.length
    · obtain ⟨wa, wb, ca, cb⟩ := available i active
      rw [dite_eq_left active, dite_eq_left active, peerExact (runExact.mp ok).1 i active,
          scalar.computes _ _ _ _ wa wb ca cb]
      rfl
    · rw [dite_eq_right active, dite_eq_right active]
  refine ⟨same, sameRecord _ _ _ (fun i _ => same i), ?_, ?_⟩
  · have present : ∀ i, i < k.input.length → (row k frames i).isSome = true := by
      intro i h
      rw [same, postExact ok, dite_eq_left h]
      rfl
    obtain ⟨rows, done, count⟩ := completeRows _ present
    refine ⟨rows, count, ?_⟩
    rw [record, done]
    rfl
  rw [← allFitExact ok, allFit, belowExact, belowExact]
  exact ⟨fun h i hi => (same i) ▸ h i hi, fun h i hi => (same i).symm ▸ h i hi⟩

end F9.Launch
