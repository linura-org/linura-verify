import FieldWireKernel

open Lean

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
