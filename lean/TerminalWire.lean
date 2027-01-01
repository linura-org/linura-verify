import ResultKernel

namespace TerminalWire
open ResultPatterns FieldSequence

abbrev Byte := Fin 256
abbrev Packet := List Byte

structure Writer where
  tagFirst : Bool
  little : Bool
  checked : Bool
  deriving Lean.FromJson, DecidableEq

def required : Writer := ⟨true, true, true⟩

def accepts (p : Program) (w : Writer) : Bool :=
  ResultPatterns.accepts p && decide (w = required)

def low (x : Nat) : Byte := ⟨x % 256, Nat.mod_lt _ (by decide)⟩

def encode (w : Writer) (value : Wire) : Option Packet :=
  let (tag, depth, pos) := value
  if tag < 256 ∧ depth < 256 ∧ (w.checked = false ∨ pos < 4294967296) then
    let head := if w.tagFirst then [low tag, low depth] else [low depth, low tag]
    let tail := [low pos, low (pos / 256), low (pos / 256 / 256), low (pos / 256 / 256 / 256)]
    some (head ++ if w.little then tail else tail.reverse)
  else none

def pull : Packet → Option (Byte × Packet)
  | [] => none
  | head :: rest => some (head, rest)

/-- Only the terminal record is supplied. The receiver has no original report. -/
def decode (record : Packet) : Option Wire := do
  let (tag, rest) ← pull record
  let (depth, rest) ← pull rest
  let (a, rest) ← pull rest
  let (b, rest) ← pull rest
  let (c, rest) ← pull rest
  let (d, rest) ← pull rest
  if rest.isEmpty then
    some (tag.val, depth.val, a.val + (b.val + (c.val + d.val * 256) * 256) * 256)
  else none

def Fits (value : Wire) :=
  value.1 < 256 ∧ value.2.1 < 256 ∧ value.2.2 < 4294967296

theorem reversible (value : Wire) (fits : Fits value) :
    (encode required value).bind decode = some value := by
  obtain ⟨tag, depth, pos⟩ := value
  obtain ⟨ht, hd, hp⟩ := fits
  have one : pos / 256 < 16777216 := (Nat.div_lt_iff_lt_mul (by decide : 0 < 256)).mpr hp
  have two : pos / 256 / 256 < 65536 := (Nat.div_lt_iff_lt_mul (by decide : 0 < 256)).mpr one
  have three : pos / 256 / 256 / 256 < 256 := (Nat.div_lt_iff_lt_mul (by decide : 0 < 256)).mpr two
  unfold encode
  dsimp only
  rw [ite_eq_left (And.intro ht (And.intro hd (Or.inr hp)))]
  change some (tag % 256, depth % 256, pos % 256 +
    (pos / 256 % 256 + (pos / 256 / 256 % 256 + pos / 256 / 256 / 256 % 256 * 256) * 256) * 256)
      = some (tag, depth, pos)
  rw [Nat.mod_eq_of_lt ht, Nat.mod_eq_of_lt hd, Nat.mod_eq_of_lt three,
      Nat.mod_add_div', Nat.mod_add_div', Nat.mod_add_div']

theorem noTruncation (tag depth pos : Nat) (outside : 4294967296 ≤ pos) :
    encode required (tag, depth, pos) = none := by
  unfold encode
  dsimp only
  apply ite_eq_right
  intro valid
  cases valid.2.2 with
  | inl bad => cases bad
  | inr h => exact Nat.not_lt_of_ge outside h

def level : Option Fault → Nat
  | none => 0
  | some fault => fault.depth

theorem boundedLevel {d base s fields pos fault} (ok : Parsed d base s fields pos fault) :
    level fault ≤ d := by
  induction ok with
  | empty => exact Nat.zero_le _
  | error => exact Nat.le_refl _
  | leaf _ _ ih => exact ih
  | innerError _ _ ih => exact Nat.le_succ_of_le ih
  | nested _ _ _ _ ih => exact ih

theorem representable {d s fields pos fault} (ok : Parsed d 0 s fields pos fault)
    (byteDepth : d < 256) (small : s.size < 4294967296) :
    Fits (expected pos fault) := by
  have location := position ok
  have bound := Nat.lt_of_le_of_lt (boundedLevel ok) byteDepth
  cases fault with
  | none =>
    have equal : pos = s.size := Eq.trans location (Nat.zero_add _)
    rw [equal]
    exact ⟨(by decide : 4 < 256), (by decide : 0 < 256), small⟩
  | some f =>
    have inside : pos < s.size := Nat.lt_of_lt_of_eq location.2 (Nat.zero_add _)
    have cursor := Nat.lt_trans inside small
    cases f with
    | mk d reason =>
      cases reason <;> simp only [Fits, expected] <;> exact ⟨by decide, bound, cursor⟩

def observe (p : Program) (w : Writer) (r : Report) :=
  (ResultPatterns.run p r.fault r.cursor).bind (encode w)

theorem scanner (p : Program) (w : Writer) (ok : accepts p w = true)
    (depth : Nat) (s : LengthField.Bytes) (byteDepth : depth < 256) (small : s.size < 4294967296) :
    let r := parse depth s
    ((observe p w r).bind decode).bind restore = some (r.fault, r.cursor) ∧
    Parsed depth 0 s r.fields r.cursor r.fault ∧ Position 0 s.size r.cursor r.fault := by
  obtain ⟨arms, shape⟩ := Bool.and_eq_true_iff.mp ok
  have eq := of_decide_eq_true shape
  subst w
  have grammar := (total depth s).1
  refine ⟨?_, grammar, position grammar⟩
  have recover := round_trip p arms (parse depth s).fault (parse depth s).cursor
  rw [exact_result p arms] at recover
  rw [observe, exact_result p arms, Option.bind_some, reversible _ (representable grammar byteDepth small)]
  exact recover

structure Trials where
  programs : List Program
  writers : List Writer
  probes : List Wire
  packets : List (List Nat)
  deriving Lean.FromJson

end TerminalWire

open Lean
run_cmd do
  for root in [``TerminalWire.accepts, ``TerminalWire.reversible, ``TerminalWire.noTruncation,
      ``TerminalWire.boundedLevel, ``TerminalWire.representable, ``TerminalWire.scanner] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let text ← IO.FS.readFile "terminal-wire.json"
  let trials ← IO.ofExcept (Json.parse text >>= (fromJson? (α := TerminalWire.Trials)))
  let matrix := trials.programs.map fun p => trials.writers.map (TerminalWire.accepts p)
  let bytes := trials.probes.map fun probe =>
    trials.writers.map fun w => (TerminalWire.encode w probe).map (List.map Fin.val)
  let mut valid := #[]
  for raw in trials.packets do
    unless raw.all (· < 256) do throw (IO.userError "non-byte in terminal record")
    let restored := (TerminalWire.decode (raw.map TerminalWire.low)).bind ResultPatterns.restore
    valid := valid.push restored.isSome
  IO.println (toJson (matrix, bytes, valid)).compress
