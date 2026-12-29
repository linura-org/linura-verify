import SourceUnits
import Arithmetic

/- Consumer-owned A1/v1 inventory. No producer declarations or packet metadata. -/
namespace A1

structure Entry where
  unit : R0.Function
  model : M0.Program
  spec : Nat → Nat → Nat
  cases : M0.BranchCases

def profile := "A1/v1"

def threshold (value limit : Nat) : Nat :=
  if value > limit then value else 0

def thresholdUnit : R0.Function := ⟨"threshold", "value", "limit",
  .tail (.branch (.use 0) (.use 1) (.use 0) (.literal 0))⟩

def thresholdEntry : Entry :=
  ⟨thresholdUnit, thresholdUnit.body.lower, threshold, ⟨⟨255, 254, 255⟩, ⟨255, 255, 0⟩⟩⟩

open Fixtures in
def creditEntry : Entry := ⟨Sources.credit, creditModel, credit, creditCases⟩

open Fixtures in
def remainingEntry : Entry := ⟨Sources.remaining, remainingModel, remaining, remainingCases⟩

def entries : List Entry := [creditEntry, remainingEntry, thresholdEntry]

/-- The kernel checks the index bound when the consumer constructs a goal. -/
def atIndex (i : Nat) (h : decide (i < entries.length) = true) : Entry :=
  entries[i]'(of_decide_eq_true h)

end A1
