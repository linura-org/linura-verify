import TerminalKernel
import LinkedKernel

namespace FieldWire
open FieldSequence ResultPatterns TerminalWire

structure Layout where
  forward : Bool
  offsetLittle : Bool
  sizeLittle : Bool
  offsetChecked : Bool
  sizeChecked : Bool
  deriving Lean.FromJson, DecidableEq

def standard : Layout := ⟨true, true, true, true, true⟩

def accepts (layout : Layout) : Bool := decide (layout = standard)

/-- A field reuses the terminal codec's six-byte header with reserved tag 3. -/
def put (layout : Layout) (f : Field) : Option Packet := do
  let header ← encode ⟨true, layout.offsetLittle, layout.offsetChecked⟩ (3, f.depth, f.offset)
  if layout.sizeChecked = false ∨ f.size < 65536 then
    let size := [low f.size, low (f.size / 256)]
    some (header ++ if layout.sizeLittle then size else size.reverse)
  else none

def prepend (layout : Layout) : List Field → Packet → Option Packet
  | [], tail => some tail
  | f :: rest, tail => do
    let head ← put layout f
    let body ← prepend layout rest tail
    return head ++ body

def write (layout : Layout) (p : Program) (w : Writer) (r : Report) : Option Packet := do
  let tail ← observe p w r
  prepend layout (if layout.forward then r.fields else r.fields.reverse) tail

abbrev Decoded := List Field × (Option Fault × Nat) × Packet

/-- Consume one report, without a field count or access to the scanner.
    Preserve the exact bytes belonging to subsequent reports. -/
def read (acc : List Field) (packet : Packet) : Option Decoded :=
  match packet with
  | a :: b :: c :: d :: e :: f :: rest =>
    match decode [a,b,c,d,e,f] with
    | none => none
    | some (tag, depth, pos) =>
      if tag = 3 then
        match rest with
        | lo :: hi :: more => read (⟨pos, lo.val + hi.val * 256, depth⟩ :: acc) more
        | [] | [_] => none
      else (restore (tag, depth, pos)).map (fun terminal => (acc.reverse, terminal, rest))
  | [] | [_] | [_,_] | [_,_,_] | [_,_,_,_] | [_,_,_,_,_] => none
termination_by structural packet

abbrev Summary := List Field × (Option Fault × Nat)

/-- A batch count describes reports, never the number of fields within each report. -/
def readMany : Nat → List Summary → Packet → Option (List Summary × Packet)
  | 0, acc, tail => some (acc.reverse, tail)
  | n + 1, acc, bytes =>
    match read [] bytes with
    | none => none
    | some (fs, terminal, rest) => readMany n ((fs, terminal) :: acc) rest

theorem batch (pairs : List (Packet × Summary))
    (ok : ∀ pair ∈ pairs, ∀ tail, read [] (pair.1 ++ tail) = some (pair.2.1, pair.2.2, tail))
    (acc : List Summary) (suffix : Packet) :
    readMany pairs.length acc ((pairs.map Prod.fst).flatten ++ suffix) =
      some (acc.reverse ++ pairs.map Prod.snd, suffix) := by
  induction pairs generalizing acc with
  | nil => simp [readMany]
  | cons pair more ih =>
    rw [List.length_cons, readMany, List.map_cons, List.flatten_cons, List.append_assoc, ok pair (.head _)]
    dsimp only
    rw [ih (fun x mem => ok x (.tail _ mem)), List.reverse_cons, List.append_assoc]
    rfl

def FitsField (f : Field) : Prop :=
  Fits (3, f.depth, f.offset) ∧ f.size < 65536

theorem levels {d base s fields pos fault} (ok : Parsed d base s fields pos fault) :
    ∀ f ∈ fields, f.depth ≤ d := by
  induction ok with
  | empty | error => exact fun _ mem => nomatch mem
  | leaf _ _ ih =>
    intro f mem
    cases mem with
    | head => exact Nat.le_refl _
    | tail _ rest => exact ih f rest
  | innerError _ _ ih =>
    intro f mem
    cases mem with
    | head => exact Nat.le_refl _
    | tail _ rest => exact Nat.le_succ_of_le (ih f rest)
  | nested _ _ _ inner rest =>
    intro f mem
    cases mem with
    | head => exact Nat.le_refl _
    | tail _ children =>
      cases List.mem_append.mp children with
      | inl yes => exact Nat.le_succ_of_le (inner f yes)
      | inr no => exact rest f no

theorem fits (d : Nat) (s : LengthField.Bytes) (depth : d < 256) (small : s.size < 4294967296) :
    ∀ f ∈ (parse d s).fields, FitsField f := by
  intro f mem
  obtain ⟨within, bound, _⟩ := original d s f mem
  refine ⟨⟨(by decide : 3 < 256), Nat.lt_of_le_of_lt (levels (total d s).1 f mem) depth, ?_⟩, ?_⟩
  · exact Nat.lt_of_le_of_lt (Nat.le_trans (Nat.le_add_right _ _) within) small
  · exact Nat.lt_succ_of_le (Nat.le_trans (Nat.le_add_left _ _) bound)

private theorem header (v : Wire) (ok : Fits v) :
    ∃ a b c d e f, encode required v = some [a,b,c,d,e,f] ∧ decode [a,b,c,d,e,f] = some v := by
  have inv := reversible v ok
  obtain ⟨tag, depth, pos⟩ := v
  obtain ⟨ht, hd, hp⟩ := ok
  unfold encode at *
  dsimp only at *
  rw [ite_eq_left (And.intro ht (And.intro hd (Or.inr hp)))] at *
  exact ⟨_, _, _, _, _, _, rfl, inv⟩

theorem field (f : Field) (ok : FitsField f) :
    ∃ bytes, put standard f = some bytes ∧ bytes.length = 8 ∧
      ∀ acc rest, read acc (bytes ++ rest) = read (f :: acc) rest := by
  obtain ⟨a,b,c,d,e,g,encoded,parsed⟩ := header _ ok.1
  let bytes := [a,b,c,d,e,g,low f.size,low (f.size / 256)]
  refine ⟨bytes, ?_, rfl, ?_⟩
  · change ((encode required (3, f.depth, f.offset)).bind _) = _
    rw [encoded, Option.bind_some]
    simp only [standard, ok.2, or_true, ite_true]
    rfl
  · intro acc rest
    have high : f.size / 256 < 256 := (Nat.div_lt_iff_lt_mul (by decide : 0 < 256)).mpr ok.2
    change read acc (a :: b :: c :: d :: e :: g :: low f.size :: low (f.size / 256) :: rest) = _
    rw [read, parsed]
    change read (⟨f.offset, f.size % 256 + f.size / 256 % 256 * 256, f.depth⟩ :: acc) rest = _
    rw [Nat.mod_eq_of_lt high, Nat.mod_add_div']

theorem prefixFields (fields : List Field) (ok : ∀ f ∈ fields, FitsField f)
    (tail : Packet) (terminal : Option Fault × Nat)
    (finish : ∀ acc rest, read acc (tail ++ rest) = some (acc.reverse, terminal, rest)) :
    ∃ bytes, prepend standard fields tail = some bytes ∧
      bytes.length = 8 * fields.length + tail.length ∧
      ∀ acc rest, read acc (bytes ++ rest) = some (acc.reverse ++ fields, terminal, rest) := by
  induction fields with
  | nil =>
    refine ⟨tail, rfl, by simp, ?_⟩
    intro acc rest
    rw [List.append_nil, finish]
  | cons f fs ih =>
    obtain ⟨first, stored, width, pull⟩ := field f (ok f (.head _))
    obtain ⟨body, emitted, count, restoreBody⟩ := ih (fun x mem => ok x (.tail _ mem))
    refine ⟨first ++ body, ?_, ?_, ?_⟩
    · rw [prepend, stored]
      change ((prepend standard fs tail).bind _) = _
      rw [emitted]; rfl
    · rw [List.length_append, width, count, List.length_cons, Nat.mul_succ,
        Nat.add_comm (8 * fs.length) 8, Nat.add_assoc]
    · intro acc rest
      rw [List.append_assoc, pull, restoreBody, List.reverse_cons, List.append_assoc]
      rfl

theorem report (layout : Layout) (correct : accepts layout = true)
    (p : Program) (w : Writer) (valid : TerminalWire.accepts p w = true)
    (r : Report) (ok : ∀ f ∈ r.fields, FitsField f) (room : Fits (expected r.cursor r.fault)) :
    ∃ bytes, write layout p w r = some bytes ∧ bytes.length = 8 * r.fields.length + 6 ∧
      ∀ rest, read [] (bytes ++ rest) = some (r.fields, (r.fault, r.cursor), rest) := by
  obtain ⟨arms, shape⟩ := Bool.and_eq_true_iff.mp valid
  have lw := of_decide_eq_true shape
  have lf : layout = standard := of_decide_eq_true correct
  subst layout w
  have restored := round_trip p arms r.fault r.cursor
  rw [exact_result p arms, Option.bind_some] at restored
  obtain ⟨a,b,c,d,e,f,encoded,parsed⟩ := header _ room
  have tag : (expected r.cursor r.fault).1 ≠ 3 := by
    cases r.fault with
    | none => exact (by decide : 4 ≠ 3)
    | some x => rcases x with ⟨depth, reason⟩; cases reason <;> simp [expected]
  obtain ⟨bytes, emitted, count, all⟩ := prefixFields r.fields ok [a,b,c,d,e,f] (r.fault,r.cursor) (by
    intro acc rest
    change read acc (a :: b :: c :: d :: e :: f :: rest) = _
    rw [read, parsed]
    generalize expected r.cursor r.fault = value at *
    rcases value with ⟨kind,depth,pos⟩
    simp only [tag, ite_false, restored, Option.map_some])
  refine ⟨bytes, ?_, count, all []⟩
  rw [write, observe, exact_result p arms, Option.bind_some, encoded]
  exact emitted

theorem linked (l : LinkedScanner.Link) (approved : LinkedScanner.accepts l = true)
    (layout : Layout) (correct : accepts layout = true)
    (p : Program) (w : Writer) (valid : TerminalWire.accepts p w = true)
    (d : Nat) (s : LengthField.Bytes) (depth : d < 256) (small : s.size < 4294967296) :
    let r := LinkedScanner.run l approved d s
    ∃ bytes, write layout p w r = some bytes ∧ bytes.length = 8 * r.fields.length + 6 ∧
      (∀ rest, read [] (bytes ++ rest) = some (r.fields, (r.fault, r.cursor), rest)) ∧
      Parsed d 0 s r.fields r.cursor r.fault ∧ Position 0 s.size r.cursor r.fault ∧
      ∀ f ∈ r.fields, Genuine s f := by
  obtain ⟨eq, grammar, origin⟩ := LinkedScanner.correspondence l approved d s
  rw [eq] at grammar origin
  dsimp only
  rw [eq]
  obtain ⟨bytes, wrote, size, recovered⟩ := report layout correct p w valid (parse d s)
    (fits d s depth small) (representable grammar.1 depth small)
  exact ⟨bytes, wrote, size, recovered, grammar.1, position grammar.1, origin⟩

end FieldWire

open Lean
run_cmd do
  for root in [``FieldWire.accepts, ``FieldWire.field, ``FieldWire.levels, ``FieldWire.fits,
               ``FieldWire.prefixFields, ``FieldWire.report, ``FieldWire.linked, ``FieldWire.batch] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

namespace FieldWire
open FieldSequence ResultPatterns TerminalWire

structure Trials where
  layouts : List Layout
  probes : List (Nat × Nat × Nat)
  packets : List (List Nat)
  reports : Nat
  deriving Lean.FromJson

def rows (fs : List Field) := fs.map fun f => [f.depth, f.offset, f.size]

def restored (fields : List Field) (endState : Option Fault × Nat) :=
  let (tag, depth, pos) := expected endState.2 endState.1
  (rows fields, [tag, depth, pos])

def single (raw : Packet) := do
  let (fields, terminal, rest) ← FieldWire.read [] raw
  guard rest.isEmpty
  return restored fields terminal

end FieldWire

def main : IO Unit := do
  let data ← IO.FS.readFile "field-wire.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := FieldWire.Trials)))
  let bytes ← IO.FS.readBinFile "field-wire.bin"
  unless bytes.size ≤ 1048576 && trials.reports ≤ bytes.size / 6 do
    throw (IO.userError "bad report size")
  let some (decoded, []) := FieldWire.readMany trials.reports [] (bytes.data.toList.map UInt8.toFin)
    | throw (IO.userError "incomplete, invalid or trailing report bytes")
  let reports := decoded.map (fun entry => FieldWire.restored entry.1 entry.2)
  let mut packets := #[]
  for raw in trials.packets do
    unless raw.all (· < 256) do throw (IO.userError "bad input byte")
    packets := packets.push (FieldWire.single (raw.map TerminalWire.low))
  let probes := trials.probes.map fun (depth, offset, size) =>
    trials.layouts.map fun layout =>
      (FieldWire.put layout ⟨offset, size, depth⟩).map (List.map Fin.val)
  let decisions := trials.layouts.map FieldWire.accepts
  IO.println (Json.arr #[toJson decisions, toJson probes, toJson packets, toJson reports]).compress
