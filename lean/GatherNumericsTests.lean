import GatherNumerics
import Lean

open Lean Workgroup GatherNumerics

namespace GatherNumericsTests

deriving instance FromJson for Launch
deriving instance FromJson for Lane
deriving instance FromJson for Event

structure Trial where
  launch : Launch Nat
  events : List Event
  deriving FromJson

def byte? (n : Nat) : Option M0.Byte :=
  if h : n < 256 then some ⟨n, h⟩ else none

def narrow (k : Launch Nat) : Option (Launch M0.Byte) := do
  let pad ← byte? k.pad
  let items ← k.input.mapM byte?
  return ⟨items, pad, k.capacity, k.groups, k.width, k.slots⟩

def encode (out : ByteArray) (r : Reading) : ByteArray :=
  let (tag, result) : UInt8 × UInt8 := match r.checked with
    | .value b => (0, b.val.toUInt8)
    | .doubleOverflow => (1, 0)
    | .sumOverflow => (2, 0)
  ((out.push tag).push result).push r.wrapped.val.toUInt8

def failure : Workgroup.Fault → UInt8
  | .launch => 1
  | .budget => 2
  | .lane => 3
  | .duplicate => 4
  | .barrier => 5
  | .incomplete => 6

def record (out : ByteArray) (t : Trial) : ByteArray :=
  match narrow t.launch with
  | none => out.push 7
  | some k =>
    match Workgroup.run k t.events with
    | .error e => out.push (failure e)
    | .ok s =>
      let header := (out.push 0).push (if allFit k s then 1 else 0)
      (List.range k.capacity).foldl (fun result i =>
        match post k s i with
        | some r => encode result r
        | none => ((result.push 3).push 0).push 0) header

theorem boundary : mix 127 1 = ⟨.value 255, 255⟩ := by decide
theorem late : mix 127 2 = ⟨.sumOverflow, 0⟩ := by decide
theorem early : mix 128 0 = ⟨.doubleOverflow, 0⟩ := by decide
theorem twice : mix 255 255 = ⟨.doubleOverflow, 253⟩ := by decide

run_cmd do
  for root in [``narrow, ``encode, ``failure, ``record, ``M0.checkedAdd, ``Workgroup.run, ``Workgroup.outputExact,
      ``fits, ``total, ``mix, ``exactMix, ``postExact, ``independent, ``laneFits, ``allFitExact,
      ``boundary, ``late, ``early, ``twice] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

end GatherNumericsTests

open GatherNumericsTests

def main : IO Unit := do
  let data ← IO.FS.readFile "stencils.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array Trial)))
  let mut out := ByteArray.empty
  let bytes := List.finRange 256
  for x in bytes do
    for y in bytes do
      out := encode out (mix x y)
  for t in trials do
    out := record out t
  (← IO.getStdout).write out
