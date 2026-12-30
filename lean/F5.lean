import F4Artifact

namespace F5
open M0 F4

abbrev Bytes := List Byte

def lo (n : Nat) : Byte := ⟨n % 256, Nat.mod_lt _ (by decide)⟩
def hi (n : Nat) := lo (n / 256)
def join (a b : Byte) := a.val + b.val * 256

theorem word16 {n} (fit : n < 65536) : join (lo n) (hi n) = n := by
  have high : n / 256 < 256 := (Nat.div_lt_iff_lt_mul (by decide : 0 < 256)).mpr fit
  change n % 256 + n / 256 % 256 * 256 = n
  rw [Nat.mod_eq_of_lt high, Nat.mod_add_div']

def pack (d s : Reg) : Byte :=
  ⟨d.val + s.val * 16, Nat.lt_succ_of_le (Nat.add_le_add (Nat.le_of_lt_succ d.isLt)
    (Nat.mul_le_mul_right _ (Nat.le_of_lt_succ s.isLt)))⟩
def first (p : Byte) : Reg := ⟨p.val % 16, Nat.mod_lt _ (by decide)⟩
def second (p : Byte) : Reg :=
  ⟨p.val / 16, (Nat.div_lt_iff_lt_mul (by decide : 0 < 16)).mpr p.isLt⟩

theorem first_pack (d s : Reg) : first (pack d s) = d := by
  apply Fin.ext
  exact (Nat.add_mul_mod_self_right _ _ _).trans (Nat.mod_eq_of_lt d.isLt)

theorem second_pack (d s : Reg) : second (pack d s) = s := by
  apply Fin.ext
  change (d.val + s.val * 16) / 16 = s.val
  rw [Nat.add_mul_div_right _ _ (by decide), Nat.div_eq_of_lt d.isLt, Nat.zero_add]

structure Word where
  tag : Byte
  regs : Byte
  low : Byte
  high : Byte

def writeWord : Instr → Word
  | .imm d v => ⟨0, pack d 0, v, 0⟩
  | .mov d s => ⟨1, pack d s, 0, 0⟩
  | .add d s => ⟨2, pack d s, 0, 0⟩
  | .sub d s => ⟨3, pack d s, 0, 0⟩
  | .trap .overflow => ⟨4, 0, 0, 0⟩
  | .trap .underflow => ⟨5, 0, 0, 0⟩
  | .ble a b k => ⟨6, pack a b, lo k, hi k⟩
  | .jump k => ⟨7, 0, lo k, hi k⟩
  | .ret r => ⟨8, pack r 0, 0, 0⟩

private def readWord (w : Word) : Option Instr :=
  match w.tag.val with
  | 0 => some (.imm (first w.regs) w.low)
  | 1 => some (.mov (first w.regs) (second w.regs))
  | 2 => some (.add (first w.regs) (second w.regs))
  | 3 => some (.sub (first w.regs) (second w.regs))
  | 4 => some (.trap .overflow)
  | 5 => some (.trap .underflow)
  | 6 => some (.ble (first w.regs) (second w.regs) (join w.low w.high))
  | 7 => some (.jump (join w.low w.high))
  | 8 => some (.ret (first w.regs))
  | _ + 9 => none

/-- Count remaining instructions including the current instruction. Every
    target must be in the image and the sole return must be last. -/
def legal (n : Nat) : Instr → Bool
  | .ret _ => n == 1
  | .jump k | .ble _ _ k => decide (k + 1 < n)
  | .imm .. | .mov .. | .add .. | .sub .. | .trap .. => decide (1 < n)

private theorem read_write (i : Instr) {n : Nat} (cap : n < 65536) (ok : legal n i = true) :
    readWord (writeWord i) = some i := by
  cases i with
  | trap f => cases f <;> rfl
  | imm d v =>
    change some (Instr.imm (first (pack d 0)) v) = _
    rw [first_pack]
  | mov d s =>
    change some (Instr.mov (first (pack d s)) (second (pack d s))) = _
    rw [first_pack, second_pack]
  | add d s =>
    change some (Instr.add (first (pack d s)) (second (pack d s))) = _
    rw [first_pack, second_pack]
  | sub d s =>
    change some (Instr.sub (first (pack d s)) (second (pack d s))) = _
    rw [first_pack, second_pack]
  | ret d =>
    change some (Instr.ret (first (pack d 0))) = _
    rw [first_pack]
  | ble d s k =>
    have fit : k + 1 < n := of_decide_eq_true ok
    change some (Instr.ble (first (pack d s)) (second (pack d s)) (join (lo k) (hi k))) = _
    rw [first_pack, second_pack, word16 (Nat.lt_trans (Nat.lt_of_succ_lt fit) cap)]
  | jump k =>
    have fit : k + 1 < n := of_decide_eq_true ok
    change some (Instr.jump (join (lo k) (hi k))) = _
    rw [word16 (Nat.lt_trans (Nat.lt_of_succ_lt fit) cap)]

def layout : Nat → Image → Bool
  | _, [] => true
  | n, i :: rest => legal n i && layout (n-1) rest

private def body : Image → Bytes
  | [] => []
  | i :: rest =>
    let w := writeWord i
    w.tag :: w.regs :: w.low :: w.high :: body rest

private def readBody : Nat → Bytes → Image → Option Image
  | 0, [], seen => some seen.reverse
  | n+1, tag :: regs :: low :: high :: rest, seen =>
    match readWord ⟨tag, regs, low, high⟩ with
    | none => none
    | some i => readBody n rest (i :: seen)
  | 0, _ :: _, _ => none
  | _+1, [], _ | _+1, [_], _ | _+1, [_,_], _ | _+1, [_,_,_], _ => none

private theorem read_body (code : Image) (cap : code.length < 65536)
    (ok : layout code.length code = true) (seen : Image) :
    readBody code.length (body code) seen = some (seen.reverse ++ code) := by
  induction code generalizing seen with
  | nil => rw [List.append_nil]; rfl
  | cons i rest ih =>
    rw [layout, Bool.and_eq_true] at ok
    rw [body, List.length_cons, readBody]
    simp only [read_write i cap ok.1, ih (Nat.lt_of_succ_lt cap) ok.2]
    rw [List.reverse_cons, List.append_assoc]
    rfl

def valid (code : Image) : Bool :=
  !code.isEmpty && decide (code.length < 65536) && layout code.length code

def encode (code : Image) : Option Bytes :=
  if valid code then some (70 :: 52 :: 1 :: lo code.length :: hi code.length :: body code) else none

private def parse : Bytes → Option Image
  | _ :: _ :: _ :: low :: high :: rest => readBody (join low high) rest []
  | [] | [_] | [_,_] | [_,_,_] | [_,_,_,_] => none

/-- Re-encoding checks the header, reserved fields and layout in one comparison. -/
def decode (bytes : Bytes) : Option Image :=
  match parse bytes with
  | none => none
  | some code => if encode code = some bytes then some code else none

theorem roundtrip {code : Image} {bytes : Bytes} (encoded : encode code = some bytes) :
    decode bytes = some code := by
  rw [encode] at encoded
  split at encoded
  · rename_i ok
    cases encoded
    have facts := ok
    rw [valid, Bool.and_eq_true, Bool.and_eq_true] at facts
    have cap : code.length < 65536 := of_decide_eq_true facts.1.2
    rw [decode, parse, word16 cap, read_body code cap facts.2]
    simp only [List.reverse_nil, List.nil_append, encode, ok, ite_true]
  · cases encoded

theorem canonical {code : Image} {bytes : Bytes} (accepted : decode bytes = some code) :
    encode code = some bytes := by
  rw [decode] at accepted
  cases h : parse bytes with
  | none => rw [h] at accepted; cases accepted
  | some c =>
    rw [h] at accepted
    change (if encode c = some bytes then some c else none) = some code at accepted
    by_cases exactBytes : encode c = some bytes
    · rw [ite_eq_left exactBytes] at accepted
      cases accepted
      exact exactBytes
    · rw [ite_eq_right exactBytes] at accepted
      cases accepted

def execute (bytes : Bytes) (x y : Byte) : Answer := do
  F4.execute (← decode bytes) x y

def Executes (bytes : Bytes) (x y : Byte) (r : Outcome) (events : List String) : Prop :=
  execute bytes x y = some r ∧ events = []

private theorem body_length (code : Image) : (body code).length = code.length * 4 := by
  induction code with
  | nil => rfl
  | cons i rest ih =>
    simp only [body, List.length_cons, ih, Nat.succ_mul]

/-- Branch targets are checked even in skipped words. Every in-range
    program counter has a result, including a possible arithmetic fault. -/
private theorem progress (code : Image) (ok : layout code.length code = true)
    (pc : Nat) (inside : pc < code.length) (rs : File) (flag : Bool) :
    F4.run code pc rs flag ≠ none := by
  induction code generalizing pc rs flag with
  | nil => cases inside
  | cons i rest ih =>
    rw [layout, Bool.and_eq_true] at ok
    specialize ih ok.2
    have allowed := ok.1
    cases pc with
    | succ pc => exact ih pc (Nat.lt_of_succ_lt_succ inside) rs flag
    | zero =>
      cases i with
      | ret _ => exact nofun
      | imm | mov | add | sub =>
        exact ih 0 (Nat.lt_of_succ_lt_succ (of_decide_eq_true allowed)) _ _
      | trap f =>
        rw [F4.run]
        split
        · exact nofun
        · exact ih 0 (Nat.lt_of_succ_lt_succ (of_decide_eq_true allowed)) rs flag
      | jump k => exact ih k (Nat.lt_of_succ_lt_succ (of_decide_eq_true allowed)) rs flag
      | ble a b k =>
        have target : k < rest.length := Nat.lt_of_succ_lt_succ (of_decide_eq_true allowed)
        rw [F4.run]
        split
        · exact ih 0 (Nat.lt_of_le_of_lt (Nat.zero_le k) target) rs flag
        · exact ih k target rs flag

structure Exact (bytes : Bytes) (code : Image) : Prop where
  decoded : decode bytes = some code
  admitted : valid code = true
  size : bytes.length = code.length * 4 + 5
  unique : ∀ other, decode other = some code → other = bytes
  execution : ∀ x y, execute bytes x y = F4.execute code x y

theorem exactImage {code : Image} {bytes : Bytes} (encoded : encode code = some bytes) :
    Exact bytes code := by
  have dec := roundtrip encoded
  refine ⟨dec, ?_, ?_, ?_, ?_⟩
  · rw [encode] at encoded
    split at encoded
    · assumption
    · cases encoded
  · rw [encode] at encoded
    split at encoded
    · cases encoded
      simp only [List.length_cons, body_length]
    · cases encoded
  · intro other accepted
    exact Option.some.inj ((canonical accepted).symm.trans encoded)
  · intro x y
    rw [execute, dec]
    rfl

theorem noFallthrough {code : Image} {bytes : Bytes} (accepted : decode bytes = some code)
    (x y : Byte) : execute bytes x y ≠ none := by
  have checked := exactImage (canonical accepted)
  rw [checked.execution]
  have ok := checked.admitted
  rw [valid, Bool.and_eq_true, Bool.and_eq_true] at ok
  have inside : 0 < code.length := by
    cases code with
    | nil => cases ok.1.1
    | cons => exact Nat.succ_pos _
  exact progress code ok.2 0 inside _ _

structure Certified (text stack asm : String) (f : R0.Function) (spec : Nat → Nat → Nat)
    (bytes : Bytes) : Prop where
  prior : F4.Certified text stack asm f spec
  total : ∀ x y, execute bytes x y ≠ none
  linked : ∃ code, F4.lower (F1.compile f) = some code ∧ render code = asm ∧
    Exact bytes code ∧ R0.Behavior (Executes bytes) spec

theorem certify (text stack asm : String) (f : R0.Function) (spec : Nat → Nat → Nat)
    (bytes : Bytes) (prior : F4.Certified text stack asm f spec)
    (binding : encode (assemble (F1.compile f)) = some bytes) :
    Certified text stack asm f spec bytes := by
  obtain ⟨image, lower, rendered, _, behavior⟩ := prior.linked
  have same : assemble (F1.compile f) = image := by
    rw [F4.lower] at lower
    split at lower
    · exact Option.some.inj lower
    · cases lower
  rw [same] at binding
  have checked := exactImage binding
  refine ⟨prior, noFallthrough checked.decoded, image, lower, rendered, checked, F1.transfer behavior ?_⟩
  intro x y r t
  unfold Executes F4.Executes
  rw [checked.execution]

end F5
