import F5

/- F6. A closed x86-64 subset for two-input arithmetic leaves. Only
   straight-line, register-only code followed by a near RET is decoded. -/
namespace F6
open M0
abbrev Bytes := List Byte

/-- The upper 56 bits of RAX, RBX, RCX, RDX, RDI and RSI, then RBP and
    R8 through R15. The return address is the immutable word at entry RSP. -/
structure Saved where
  dil : Byte
  sil : Byte
  bl : Byte
  upper : Fin 6 → Fin (2^56)
  other : Fin 9 → Fin (2^64)
  returnPC : Fin (2^64)

structure CPU where
  saved : Saved
  al : Byte
  cl : Byte
  dl : Byte
  carry : Bool
  rsp : Nat
  rip : Nat

def Ready (s : CPU) (bytes : Bytes) : Prop :=
  s.rsp % 8 = 0 ∧ s.rsp + 8 < 2^64 ∧ s.rip + bytes.length ≤ 2^64

def Preserved (s t : CPU) : Prop :=
  t.saved = s.saved ∧ t.rsp = s.rsp + 8 ∧ t.rip = s.saved.returnPC.val

inductive Instr
  | left
  | right
  | add
  | sub
  | setCarry
  | twice
  | clearStatus
  | clearScratch
  | clearSaved

def encoding : Instr → Bytes
  | .left => [0x40, 0x88, 0xf8]
  | .right => [0x40, 0x88, 0xf1]
  | .add => [0x00, 0xc8]
  | .sub => [0x28, 0xc8]
  | .setCarry => [0x0f, 0x92, 0xc2]
  | .twice => [0x00, 0xd2]
  | .clearStatus => [0xb2, 0]
  | .clearScratch => [0xb1, 0]
  | .clearSaved => [0xb3, 0]

def encode : List Instr → Bytes
  | [] => [0xc3]
  | i :: rest => encoding i ++ encode rest

def decode : Bytes → Option (List Instr)
  | [] => none
  | [last] => if last.val = 0xc3 then some [] else none
  | a :: b :: rest =>
    if a.val = 0x00 ∧ b.val = 0xc8 then (decode rest).map (.add :: ·)
    else if a.val = 0x28 ∧ b.val = 0xc8 then (decode rest).map (.sub :: ·)
    else if a.val = 0x00 ∧ b.val = 0xd2 then (decode rest).map (.twice :: ·)
    else if a.val = 0xb2 ∧ b.val = 0 then (decode rest).map (.clearStatus :: ·)
    else if a.val = 0xb1 ∧ b.val = 0 then (decode rest).map (.clearScratch :: ·)
    else if a.val = 0xb3 ∧ b.val = 0 then (decode rest).map (.clearSaved :: ·)
    else match rest with
      | [] => none
      | c :: tail =>
        if a.val = 0x40 ∧ b.val = 0x88 ∧ c.val = 0xf8 then (decode tail).map (.left :: ·)
        else if a.val = 0x40 ∧ b.val = 0x88 ∧ c.val = 0xf1 then (decode tail).map (.right :: ·)
        else if a.val = 0x0f ∧ b.val = 0x92 ∧ c.val = 0xc2 then (decode tail).map (.setCarry :: ·)
        else none

theorem roundtrip (code : List Instr) : decode (encode code) = some code := by
  induction code with
  | nil => rfl
  | cons i rest ih =>
    have step : decode (encode (i :: rest)) = (decode (encode rest)).map (i :: ·) := by
      cases i <;> rfl
    rw [step, ih]
    rfl

def low (x : Nat) : Byte := ⟨x % 256, Nat.mod_lt _ (by decide)⟩

def carryOut (x y : Byte) := decide (256 ≤ x.val + y.val)
def borrow (x y : Byte) := decide (x.val < y.val)
def status (b : Bool) : Byte := if b then 1 else 0

/-- RIP advances implicitly along the remaining bytes. Only CF is read
    from the arithmetic flags. The terminal RET consumes one word. -/
def step (s : CPU) : Instr → CPU
  | .left => { s with al := s.saved.dil }
  | .right => { s with cl := s.saved.sil }
  | .add =>
    let sum := s.al.val + s.cl.val
    { s with al := low sum, carry := carryOut s.al s.cl }
  | .sub =>
    { s with al := low (256 + s.al.val - s.cl.val), carry := borrow s.al s.cl }
  | .setCarry => { s with dl := status s.carry }
  | .twice =>
    let sum := s.dl.val + s.dl.val
    { s with dl := low sum, carry := decide (256 ≤ sum) }
  | .clearStatus => { s with dl := 0 }
  | .clearScratch => { s with cl := 0 }
  | .clearSaved => { s with saved := { s.saved with bl := 0 } }

def run (s : CPU) : List Instr → CPU
  | [] => { s with rsp := s.rsp + 8, rip := s.saved.returnPC.val }
  | i :: rest => run (step s i) rest

def execute (bytes : Bytes) (s : CPU) := (decode bytes).map (run s)

def observe (s : CPU) : Option Outcome :=
  if s.dl.val = 0 then some (.ok s.al)
  else if s.dl.val = 1 then some (.error .overflow)
  else if s.dl.val = 2 then some (.error .underflow)
  else none

def leaf (k : F1.Op) : F1.Block 2 := .ret (.seq (.load 0) (.seq (.load 1) (.op k)))

def code (k : F1.Op) (last : Instr) : List Instr :=
  match k with
  | .add => [.left, .right, .add, .setCarry, last]
  | .sub => [.left, .right, .sub, .setCarry, .twice, last]
  | .wrap => [.left, .right, .add, .clearStatus, last]

theorem arithmetic (s : CPU) (k : F1.Op) :
    observe (run s (code k .clearScratch)) = some (k.apply s.saved.dil s.saved.sil) := by
  cases k with
  | wrap => rfl
  | add =>
    by_cases h : s.saved.dil.val + s.saved.sil.val < 256
    · simp only [code, run, step, observe,
        F1.Op.apply, checkedAdd, dite_eq_left h, low, Nat.mod_eq_of_lt h]
      rw [carryOut, decide_eq_false (Nat.not_le_of_lt h)]
      rfl
    · simp only [code, run, step, observe,
        F1.Op.apply, checkedAdd, dite_eq_right h]
      rw [carryOut, decide_eq_true (Nat.le_of_not_gt h)]
      rfl
  | sub =>
    by_cases h : s.saved.dil.val < s.saved.sil.val
    · simp only [code, run, step, observe, F1.Op.apply, checkedSub, ite_eq_left h]
      rw [borrow, decide_eq_true h]
      rfl
    · have small := Nat.lt_of_le_of_lt (Nat.sub_le s.saved.dil.val s.saved.sil.val) s.saved.dil.isLt
      simp only [code, run, step, observe, F1.Op.apply, checkedSub, ite_eq_right h,
        low, Nat.add_sub_assoc (Nat.le_of_not_gt h), Nat.add_mod_left, Nat.mod_eq_of_lt small]
      rw [borrow, decide_eq_false h]
      rfl

theorem returns (s : CPU) (k : F1.Op) : Preserved s (run s (code k .clearScratch)) := by
  cases k <;> exact ⟨rfl, rfl, rfl⟩

end F6
