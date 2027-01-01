import LengthField
import Lean

/- A small immutable slice language. Each guard aborts with its own tag.
   An invalid read produces no answer. Slices use original offsets and counts. -/
namespace SliceProgram
open LengthField SliceBounds

inductive Term where
  | lit (n : Nat)
  | size
  | byte (index : Term)
  | add (a b : Term)
  | sub (a b : Term)
  | mul (a b : Term)
  deriving DecidableEq, Lean.FromJson, Lean.ToJson

structure Guard where
  left : Term
  right : Term
  failure : Nat
  deriving DecidableEq, Lean.FromJson, Lean.ToJson

structure Program where
  guards : List Guard
  outputs : List Term
  deriving DecidableEq, Lean.FromJson, Lean.ToJson

def pair (op : Nat → Nat → Nat) : Option Nat → Option Nat → Option Nat
  | some a, some b => some (op a b)
  | none, _ => none
  | some _, none => none

def eval (s : Bytes) : Term → Option Nat
  | .lit n => some n
  | .size => some s.size
  | .byte i => (eval s i).bind fun offset => (s.read offset).map Fin.val
  | .add a b => pair (· + ·) (eval s a) (eval s b)
  | .sub a b => pair (· - ·) (eval s a) (eval s b)
  | .mul a b => pair (· * ·) (eval s a) (eval s b)

abbrev Answer := Option (Except Nat (List Nat))

def choose (left right : Option Nat) (failure : Nat) (passed : Answer) : Answer :=
  match left, right with
  | some a, some b => if a ≤ b then passed else some (.error failure)
  | none, _ => none
  | some _, none => none

def checkGuards (s : Bytes) (answer : Answer) : List Guard → Answer
  | [] => answer
  | g :: gs => choose (eval s g.left) (eval s g.right) g.failure (checkGuards s answer gs)

def prepend (x : Option Nat) (xs : Option (List Nat)) : Option (List Nat) :=
  x.bind fun n => xs.map fun rest => n :: rest

def values (s : Bytes) : List Term → Option (List Nat)
  | [] => some []
  | x :: xs => prepend (eval s x) (values s xs)

def run (s : Bytes) (p : Program) : Answer :=
  checkGuards s ((values s p.outputs).map Except.ok) p.guards

def plus (a b : Term) : Term :=
  if a = .lit 0 then b else if b = .lit 0 then a else .add a b

def reduce : Term → Term
  | .byte i => .byte (reduce i)
  | .add a b => plus (reduce a) (reduce b)
  | .sub a b => .sub (reduce a) (reduce b)
  | .mul a b => .mul (reduce a) (reduce b)
  | .lit n => .lit n
  | .size => .size

def simplifyGuard (g : Guard) : Guard := ⟨reduce g.left, reduce g.right, g.failure⟩

def normalize (p : Program) : Program :=
  ⟨p.guards.map simplifyGuard, p.outputs.map reduce⟩

theorem plusCorrect (s : Bytes) (a b : Term) :
    eval s (plus a b) = pair (· + ·) (eval s a) (eval s b) := by
  unfold plus
  split
  · subst a
    cases eval s b <;> simp only [eval, pair, Nat.zero_add]
  · split
    · subst b
      cases eval s a <;> rfl
    · rfl

theorem reduceCorrect (s : Bytes) (t : Term) : eval s (reduce t) = eval s t := by
  induction t with
  | lit n => rfl
  | size => rfl
  | byte i ih => simp only [reduce, eval, ih]
  | add a b ia ib => simp only [reduce, eval, plusCorrect, ia, ib]
  | sub a b ia ib => simp only [reduce, eval, ia, ib]
  | mul a b ia ib => simp only [reduce, eval, ia, ib]

theorem guardsCorrect (s : Bytes) (a : Answer) (gs : List Guard) :
    checkGuards s a (gs.map simplifyGuard) = checkGuards s a gs := by
  induction gs with
  | nil => rfl
  | cons g gs ih => simp only [List.map, checkGuards, simplifyGuard, reduceCorrect, ih]

theorem outputsCorrect (s : Bytes) (xs : List Term) :
    values s (xs.map reduce) = values s xs := by
  induction xs with
  | nil => rfl
  | cons x xs ih => simp only [List.map, values, reduceCorrect, ih]

theorem preserves (s : Bytes) (p : Program) : run s (normalize p) = run s p := by
  simp only [run, normalize, outputsCorrect, guardsCorrect]

def agrees (p q : Program) : Bool := decide (normalize p = normalize q)

theorem agreement {p q : Program} (ok : agrees p q = true) (s : Bytes) : run s p = run s q := by
  have eq : normalize p = normalize q := of_decide_eq_true ok
  rw [← preserves s p, eq, preserves]

-- Consumer requirements for the length field. Never read a specification from the source packet.
def count : Term := .add (.byte (.lit 0)) (.mul (.byte (.lit 1)) (.lit 256))

def field : Program :=
  ⟨[⟨.lit 2, .size, 0⟩, ⟨count, .sub (.lit 65535) (.lit 2), 1⟩,
    ⟨count, .sub .size (.lit 2), 2⟩],
   [.lit 2, count, .add count (.lit 2), .add (.lit 2) count, .sub (.sub .size (.lit 2)) count]⟩

def observe {size : Nat} : LengthField.Result size → Answer
  | .shortHeader => some (.error 0)
  | .overflow => some (.error 1)
  | .shortPayload => some (.error 2)
  | .field r _ => some (.ok [r.start, r.count, r.start + r.count, r.rest.start, r.rest.count])

theorem countCorrect (s : Bytes) (h : 2 ≤ s.size) : eval s count = some (declared s h) := by
  have lo : 0 < s.size := Nat.lt_of_lt_of_le (by decide : 0 < 2) h
  simp only [count, eval, Option.bind_some, readInside s 0 lo, readInside s 1 h]
  rfl

theorem fieldCorrect (s : Bytes) : run s field = observe (parse s).result := by
  unfold run field parse guardThen fetch
  by_cases h : 2 ≤ s.size
  · rw [dite_eq_left h]
    simp only [checkGuards, choose, eval, ite_eq_left h, countCorrect s h, pair, values]
    by_cases w : declared s h ≤ 65535 - 2
    · by_cases b : declared s h ≤ s.size - 2
      · rw [ite_eq_left w, ite_eq_left b]
        unfold declared at w b
        rw [dite_eq_left w, dite_eq_left b]
        change some (Except.ok [2, declared s h, declared s h + 2, 2 + declared s h,
          s.size - 2 - declared s h]) =
          some (Except.ok [2, declared s h, 2 + declared s h, 2 + declared s h, s.size - (2 + declared s h)])
        rw [Nat.add_comm (declared s h) 2, Nat.sub_sub]
      · rw [ite_eq_left w, ite_eq_right b]
        unfold declared at w b
        rw [dite_eq_left w, dite_eq_right b]
        rfl
    · rw [ite_eq_right w]
      unfold declared at w
      rw [dite_eq_right w]
      rfl
  · rw [dite_eq_right h]
    simp only [checkGuards, choose, eval, ite_eq_right h]
    rfl

theorem correspondence (p : Program) (ok : agrees p field = true) (s : Bytes) :
    run s p = observe (parse s).result ∧ Contract s (parse s).result := by
  exact ⟨(agreement ok s).trans (fieldCorrect s), (total s).1⟩

end SliceProgram

open Lean
run_cmd do
  for root in [``SliceProgram.eval, ``SliceProgram.run, ``SliceProgram.agrees, ``SliceProgram.preserves,
      ``SliceProgram.agreement, ``SliceProgram.correspondence] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let data ← IO.FS.readFile "slice.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List SliceProgram.Program)))
  IO.println (toJson (trials.map fun p => SliceProgram.agrees p SliceProgram.field)).compress
