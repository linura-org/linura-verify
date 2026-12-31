import Admission

/- A candidate implements J1 priority with a table of sixteen base-five digits.
   The checker defines the indexing, all five verdicts and the expected rule. -/
namespace DispositionTable
open Admission

def tag : Verdict → Nat
  | .invalid => 0
  | .refuted => 1
  | .unsupported => 2
  | .inconclusive => 3
  | .accepted => 4

def index (valid refuted unsupported complete : Bool) :=
  8 * valid.toNat + 4 * refuted.toNat + 2 * unsupported.toNat + complete.toNat

def lookup (table : Nat) (v r u c : Bool) := table / 5 ^ index v r u c % 5

def bit (n i : Nat) := n / 2^i % 2 == 1

def reference : Nat :=
  (List.range 16).foldr (fun i rest =>
    tag (priority (bit i 3) (bit i 2) (bit i 1) (bit i 0)) + 5 * rest) 0

def Refines (table : Nat) : Prop :=
  table < 5 ^ 16 ∧ ∀ v r u c, lookup table v r u c = tag (priority v r u c)

theorem certify (table : Nat) (evidence : reference = table) : Refines table := by
  subst table
  refine ⟨by decide, ?_⟩
  intro v r u c
  cases v <;> cases r <;> cases u <;> cases c <;> decide

-- A scope has two requested target bits and one foreign bit in each result mask.
-- Flags, from least significant to most significant, are open, unsupported, invalid.
structure Summary where
  required : Nat
  proved : Nat
  refuted : Nat
  flags : Nat

def summary (i : Nat) : Summary :=
  ⟨i / 512, i / 64 % 8, i / 8 % 8, i % 8⟩

def classify (rule : Bool → Bool → Bool → Bool → Nat) (s : Summary) : Nat :=
  let consistent := fun i =>
    let p := bit s.proved i
    let r := bit s.refuted i
    (!(p || r) || bit s.required i) && !(p && r)
  let valid := s.required != 0 && consistent 0 && consistent 1 && consistent 2 && !bit s.flags 2
  rule valid (s.refuted != 0) (bit s.flags 1) (!bit s.flags 0 && s.proved == s.required)

def specification (s : Summary) :=
  classify (fun v r u c => tag (priority v r u c)) s

theorem preserves (table : Nat) (h : Refines table) (s : Summary) :
    classify (lookup table) s = specification s :=
  h.2 _ _ _ _

def Replacement (table : Nat) : Prop :=
  Refines table ∧ ∀ s, classify (lookup table) s = specification s

theorem replacePriority (table : Nat) (evidence : reference = table) : Replacement table :=
  let certified := certify table evidence
  ⟨certified, preserves table certified⟩

def outputs (table : Nat) := (List.range 2048).map (fun i => classify (lookup table) (summary i))

end DispositionTable
