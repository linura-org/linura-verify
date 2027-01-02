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
        let decision := BoundedBinding.inspect report depth slots packet
        limited := BoundedBinding.record limited depth decision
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
  unless out.size + limited.size ≤ 1048576 do throw (IO.userError "oversize receiver output")
  (← IO.getStdout).write (out ++ limited)
