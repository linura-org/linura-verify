import FrameLimit
import FieldWireKernel

open Lean FieldSequence SliceBounds

namespace FieldBinding

deriving instance DecidableEq for Problem
deriving instance DecidableEq for Fault

structure Checks where
  count : Bool
  depth : Bool
  offset : Bool
  size : Bool
  terminal : Bool
  deriving DecidableEq, FromJson

def required : Checks := ⟨true, true, true, true, true⟩
def accepts (p : Checks) := decide (p = required)

-- The Rust zip stops at either end. Length equality is an independent guard.
def pairs (p : Checks) : List Field → List Field → Bool
  | x :: xs, y :: ys =>
    (!p.depth || decide (x.depth = y.depth)) &&
    (!p.offset || decide (x.offset = y.offset)) &&
    (!p.size || decide (x.size = y.size)) && pairs p xs ys
  | [], _ => true
  | _ :: _, [] => true

def check (p : Checks) (r : Report) (packet : TerminalWire.Packet) : Bool :=
  match FieldWire.read [] packet with
  | some (fs, terminal, []) =>
    (!p.count || decide (fs.length = r.fields.length)) &&
    pairs p fs r.fields &&
    (!p.terminal || decide (terminal = (r.fault, r.cursor)))
  | none => false
  | some (_, _, _ :: _) => false

theorem zipped (xs ys : List Field) :
    xs.length = ys.length ∧ pairs required xs ys = true ↔ xs = ys := by
  induction xs generalizing ys with
  | nil =>
    cases ys with
    | nil => exact ⟨fun _ => rfl, fun _ => ⟨rfl,rfl⟩⟩
    | cons => exact ⟨fun h => False.elim (Nat.succ_ne_zero _ h.1.symm), by nofun⟩
  | cons x xs ih =>
    cases ys with
    | nil => exact ⟨fun h => False.elim (Nat.succ_ne_zero _ h.1), by nofun⟩
    | cons y ys =>
      rcases x with ⟨a,b,c⟩
      rcases y with ⟨i,j,k⟩
      simp only [List.length_cons, Nat.succ.injEq, pairs, Bool.and_eq_true, required,
                 Bool.not_true, Bool.false_or, decide_eq_true_eq, List.cons.injEq]
      constructor
      · rintro ⟨length, ⟨⟨hc,ha⟩,hb⟩,same⟩
        subst a b c
        exact ⟨rfl, (ih ys).mp ⟨length, same⟩⟩
      · rintro ⟨h, rfl⟩
        cases h
        exact ⟨rfl, ⟨⟨rfl,rfl⟩,rfl⟩, ((ih xs).mpr rfl).2⟩

theorem exactReport (p : Checks) (ok : accepts p = true) (r : Report) (packet : TerminalWire.Packet) :
    check p r packet = true ↔
      FieldWire.read [] packet = some (r.fields, (r.fault,r.cursor), []) := by
  have eq : p = required := of_decide_eq_true ok
  subst p
  unfold check
  cases FieldWire.read [] packet with
  | none => exact ⟨by nofun, by nofun⟩
  | some result =>
    obtain ⟨fs, terminal, rest⟩ := result
    cases rest with
    | cons => exact ⟨by nofun, by nofun⟩
    | nil =>
      simp only [Bool.and_eq_true, required, Bool.not_true, Bool.false_or, decide_eq_true_eq,
                 Option.some.injEq, Prod.mk.injEq, and_true]
      exact and_congr (zipped fs r.fields) Iff.rfl

-- The receiver returns views from the current parse. No supplied offset
-- is used as authority for a borrow, even after an inner failure.
theorem sound (p : Checks) (ok : accepts p = true) (d : Nat) (s : LengthField.Bytes)
    (packet : TerminalWire.Packet) (fs : List Field) (terminal : Option Fault × Nat)
    (read : FieldWire.read [] packet = some (fs, terminal, []))
    (pass : check p (parse d s) packet = true) :
    Parsed d 0 s fs terminal.2 terminal.1 ∧ Position 0 s.size terminal.2 terminal.1 ∧
    ∀ f ∈ fs, Genuine s f ∧ ∃ span : Span s.size,
      span.start = f.offset + 2 ∧ span.count = f.size ∧
      ∀ i, i < f.size → (s.view span).read i = s.read (f.offset + 2 + i) := by
  have eq := (exactReport p ok _ _).mp pass
  rw [read] at eq
  obtain ⟨rfl, same⟩ := Prod.mk.inj (Option.some.inj eq)
  have he := (Prod.mk.inj same).1
  subst terminal
  have grammar := (total d s).1
  refine ⟨grammar, position grammar, ?_⟩
  intro f hf
  have valid := original d s f hf
  have fits : f.offset + 2 + f.size ≤ s.size := by
    rw [Nat.add_assoc]
    exact valid.1
  exact ⟨valid, ⟨f.offset + 2, f.size, fits⟩, rfl, rfl, fun i h => viewRead _ _ i h⟩

theorem receives (l : LinkedScanner.Link) (approved : LinkedScanner.accepts l = true)
    (layout : FieldWire.Layout) (correct : FieldWire.accepts layout = true)
    (arms : ResultPatterns.Program) (writer : TerminalWire.Writer)
    (valid : TerminalWire.accepts arms writer = true) (p : Checks) (ok : accepts p = true)
    (d : Nat) (s : LengthField.Bytes) (depth : d < 256) (small : s.size < 4294967296) :
    ∃ bytes, FieldWire.write layout arms writer (LinkedScanner.run l approved d s) = some bytes ∧
      check p (parse d s) bytes = true := by
  obtain ⟨bytes, wrote, _, recovered, _⟩ :=
    FieldWire.linked l approved layout correct arms writer valid d s depth small
  refine ⟨bytes, wrote, (exactReport p ok _ _).mpr ?_⟩
  have read := recovered []
  rw [List.append_nil, (LinkedScanner.correspondence l approved d s).1] at read
  exact read

run_cmd do
  for root in [``zipped, ``exactReport, ``sound, ``receives] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

end FieldBinding

namespace BoundedBinding
open FieldBinding SequenceFrames

private theorem witness {α β : Type} {x : Option α} {f : α → β} {y : β}
    (h : x.map f = some y) : ∃ a, f a = y := by
  cases x with
  | none => contradiction
  | some a => exact ⟨a, Option.some.inj h⟩

-- The decoder reads exactly one record and may leave an arbitrary suffix.
theorem width {acc fields : List Field} {packet rest : TerminalWire.Packet}
    {terminal : Option Fault × Nat}
    (read : FieldWire.read acc packet = some (fields, terminal, rest)) :
    8 * acc.length + packet.length = 8 * fields.length + 6 + rest.length := by
  have shift (x y n : Nat) : x + (y + n) = x + n + y := by
    rw [Nat.add_comm y n, Nat.add_assoc]
  fun_induction FieldWire.read acc packet
  all_goals try contradiction
  all_goals first
    | (obtain ⟨_, eq⟩ := witness read
       cases eq
       simp only [List.length_cons, List.length_reverse]
       exact shift _ _ 6)
    | (rename_i ih
       have h := ih read
       simp only [List.length_cons] at h ⊢
       rw [← h, Nat.mul_succ]
       exact shift _ _ 8)

theorem headers {d base s fs pos fault} (h : Parsed d base s fs pos fault) :
    2 * fs.length ≤ s.size := by
  induction h with
  | empty _ | error _ _ => exact Nat.zero_le _
  | leaf c _ tail =>
    rw [List.length_cons, Nat.mul_succ, ← (progress c).1]
    exact Nat.add_le_add_right (Nat.le_trans tail (Nat.le_add_left _ _)) _
  | innerError c _ child =>
    rw [List.length_cons, Nat.mul_succ, ← (progress c).1]
    exact Nat.add_le_add_right (Nat.le_trans child (Nat.le_add_right _ _)) _
  | nested c _ _ child tail =>
    rw [List.length_cons, Nat.mul_succ, List.length_append, Nat.mul_add, ← (progress c).1]
    exact Nat.add_le_add_right (Nat.add_le_add child tail) _

inductive Decision where
  | blocked (field : Field)
  | mismatch
  | matched

-- The model characterizes an early stop using the complete current
-- parse. The Rust receiver reaches that header without scanning ahead.
def inspect (r : Report) (d slots : Nat) (packet : TerminalWire.Packet) : Decision :=
  match FrameLimit.first d slots r.fields with
  | some f => .blocked f
  | none => if check required r packet then .matched else .mismatch

theorem matchIff (r : Report) (d n : Nat) (bytes : TerminalWire.Packet) :
    inspect r d n bytes = .matched ↔
      peak d r.fields ≤ n ∧ FieldWire.read [] bytes = some (r.fields, (r.fault, r.cursor), []) := by
  rw [← FrameLimit.fits, ← exactReport required rfl]
  unfold inspect
  cases FrameLimit.first d n r.fields with
  | some => simp
  | none => simp

theorem retry (r : Report) (d n m : Nat) (first : peak d r.fields ≤ n)
    (larger : n ≤ m) (packet : TerminalWire.Packet) :
    inspect r d n packet = inspect r d m packet := by
  unfold inspect
  rw [(FrameLimit.fits d n _).mpr first, (FrameLimit.fits d m _).mpr (Nat.le_trans first larger)]

theorem withhold (d slots : Nat) (s : LengthField.Bytes) (f : Field)
    (hit : FrameLimit.first d slots (parse d s).fields = some f) :
    (∀ packet, inspect (parse d s) d slots packet = .blocked f) ∧
    Genuine s f ∧ FrameLimit.need d f = slots+1 ∧ slots+1 ≤ peak d (parse d s).fields := by
  refine ⟨?_, FrameLimit.location hit⟩
  intro packet
  unfold inspect
  rw [hit]

theorem publish (d n : Nat) (s : LengthField.Bytes) (bytes : TerminalWire.Packet)
    (matched : inspect (parse d s) d n bytes = .matched) :
    let r := parse d s
    Bounded n d 0 s r.fields r.cursor r.fault ∧
    FieldWire.read [] bytes = some (r.fields, (r.fault, r.cursor), []) ∧
    ∀ f ∈ r.fields, Genuine s f ∧ ∃ span : Span s.size,
      span.start = f.offset + 2 ∧ span.count = f.size ∧
      ∀ i, i < f.size → (s.view span).read i = s.read (f.offset + 2 + i) := by
  obtain ⟨room, read⟩ := (matchIff _ _ _ _).mp matched
  have checked := (exactReport required rfl _ _).mpr read
  exact ⟨(exactPeak d s n).mpr room, read, (sound required rfl d s bytes _ _ read checked).2.2⟩

theorem complete (l : LinkedScanner.Link) (approved : LinkedScanner.accepts l = true)
    (layout : FieldWire.Layout) (correct : FieldWire.accepts layout = true)
    (arms : ResultPatterns.Program) (writer : TerminalWire.Writer)
    (valid : TerminalWire.accepts arms writer = true)
    (d : Nat) (s : LengthField.Bytes) (depth : d < 256) (small : s.size < 4294967296) :
    ∃ bytes, FieldWire.write layout arms writer (LinkedScanner.run l approved d s) = some bytes ∧
      ∀ slots, inspect (parse d s) d slots bytes = .matched ↔ peak d (parse d s).fields ≤ slots := by
  obtain ⟨bytes, wrote, pass⟩ :=
    receives l approved layout correct arms writer valid required rfl d s depth small
  refine ⟨bytes, wrote, fun slots => ?_⟩
  rw [matchIff]
  exact ⟨And.left, fun fits => ⟨fits, (exactReport required rfl _ _).mp pass⟩⟩

run_cmd do
  for root in [``matchIff, ``retry, ``withhold, ``publish, ``complete] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def preflight (r : Report) (d slots : Nat) (packet : TerminalWire.Packet) : Decision × Bool :=
  match FrameLimit.first d slots r.fields with
  | some f => (.blocked f, false)
  | none =>
    if packet.length = 8 * r.fields.length + 6 then
      (if check required r packet then .matched else .mismatch, true)
    else (.mismatch, false)

theorem preserves (r : Report) (d n : Nat) (packet : TerminalWire.Packet) :
    (preflight r d n packet).1 = inspect r d n packet := by
  unfold preflight inspect
  cases FrameLimit.first d n r.fields with
  | some => rfl
  | none =>
    by_cases h : check required r packet = true
    · have eq := width ((exactReport required rfl _ _).mp h)
      simp only [List.length_nil, Nat.mul_zero, Nat.zero_add, Nat.add_zero] at eq
      simp [eq]
    · simp [h]
      split <;> rfl

theorem called (r : Report) (d n : Nat) (packet : TerminalWire.Packet) :
    (preflight r d n packet).2 = true ↔
      peak d r.fields ≤ n ∧ packet.length = 8 * r.fields.length + 6 := by
  rw [← FrameLimit.fits]
  unfold preflight
  cases FrameLimit.first d n r.fields with
  | some => simp
  | none => by_cases h : packet.length = 8 * r.fields.length + 6 <;> simp [h]

-- Even malformed packets cannot supply more complete eight-byte steps
-- than the current scan. A terminal or a partial step adds no descriptor.
theorem decoderBound (d n : Nat) (s : LengthField.Bytes) (packet : TerminalWire.Packet)
    (gate : (preflight (parse d s) d n packet).2 = true) :
    packet.length ≤ 4 * s.size + 6 ∧
    ∀ count, 8 * count ≤ packet.length → count ≤ (parse d s).fields.length := by
  have eq := ((called _ _ _ _).mp gate).2
  constructor
  · rw [eq, show 8 = 4 * 2 from rfl, Nat.mul_assoc]
    exact Nat.add_le_add_right (Nat.mul_le_mul_left _ (headers (total d s).1)) _
  · intro count h
    rw [eq] at h
    apply Nat.le_of_not_gt
    intro larger
    have wrong := Nat.le_trans (Nat.mul_le_mul_left 8 larger) h
    rw [Nat.mul_succ] at wrong
    exact Nat.not_le_of_lt (Nat.add_lt_add_left (by decide : 6 < 8) _) wrong

run_cmd do
  for root in [``width, ``headers, ``preserves, ``called, ``decoderBound] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def record (out : ByteArray) (d : Nat) (result : Decision) : ByteArray := Id.run do
  match result with
  | .mismatch => return out.push 0
  | .matched => return out.push 1
  | .blocked f =>
    let mut res := ((out.push 2).push (UInt8.ofNat f.depth)).push (UInt8.ofNat (FrameLimit.need d f))
    for k in [:4] do res := res.push (UInt8.ofNat (f.offset / 256^k))
    return res

end BoundedBinding

open FieldBinding

def main : IO Unit := do
  let text ← IO.FS.readFile "binding-checks.json"
  let checks ← IO.ofExcept (Json.parse text >>= (fromJson? (α := Array Checks)))
  let cases ← IO.FS.readBinFile "sequences.bin"
  let trials ← IO.FS.readBinFile "bindings.bin"
  unless cases.size ≤ 1048576 && trials.size ≤ 1048576 && checks.size == 6 do
    throw (IO.userError "bad campaign")
  let mut route := ByteArray.empty
  let mut bit := 0
  let mut flags := 0
  let mut limited := ByteArray.empty
  let mut out := ByteArray.empty
  for p in checks do
    out := out.push (if accepts p then 1 else 0)
  let mut pos := 0
  let mut atTrial := 0
  while pos < cases.size do
    unless pos + 5 ≤ cases.size && atTrial < trials.size do throw (IO.userError "missing case")
    let depth := cases[pos]!.toNat
    let mut size := 0
    for i in [:4] do size := size * 256 + cases[pos+1+i]!.toNat
    pos := pos + 5
    unless pos + size ≤ cases.size do throw (IO.userError "short input")
    let bytes := cases.extract pos (pos + size)
    pos := pos + size
    let s : LengthField.Bytes := ⟨bytes.size, fun i => (bytes.get i.val i.isLt).toFin⟩
    let report := parse depth s
    let count := trials[atTrial]!.toNat
    atTrial := atTrial + 1
    unless count > 0 do throw (IO.userError "empty trial")
    for j in [:count] do
      unless atTrial + 2 ≤ trials.size do throw (IO.userError "short packet length")
      let length := trials[atTrial]!.toNat + trials[atTrial+1]!.toNat * 256
      atTrial := atTrial + 2
      unless atTrial + length ≤ trials.size do throw (IO.userError "short packet")
      let packet := (trials.extract atTrial (atTrial + length)).data.toList.map UInt8.toFin
      atTrial := atTrial + length
      for p in checks do
        out := out.push (if check p report packet then 1 else 0)
      for slots in [:(SequenceFrames.peak depth report.fields + 1)] do
        let (decision, called) := BoundedBinding.preflight report depth slots packet
        limited := BoundedBinding.record limited depth decision
        if called then flags := flags + 2^bit
        bit := bit + 1
        if bit == 8 then
          route := route.push (UInt8.ofNat flags)
          bit := 0
          flags := 0
      if j == 0 then
        for f in report.fields do
          if h : f.offset + 2 + f.size ≤ s.size then
            let view := s.view ⟨f.offset + 2, f.size, h⟩
            out := (out.push (UInt8.ofNat f.size)).push (UInt8.ofNat (f.size / 256))
            for i in [:f.size] do
              let some b := view.read i | throw (IO.userError "invalid payload")
              out := out.push (UInt8.ofNat b.val)
          else throw (IO.userError "payload outside source")
  unless atTrial == trials.size do throw (IO.userError "trailing packets")
  if bit != 0 then route := route.push (UInt8.ofNat flags)
  unless out.size + limited.size + route.size ≤ 1048576 do throw (IO.userError "oversize receiver output")
  (← IO.getStdout).write (out ++ limited ++ route)
