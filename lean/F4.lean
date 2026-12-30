import F1

namespace F4
open M0

abbrev Reg := Fin 16
abbrev File := Reg → Byte
abbrev Answer := Option Outcome

inductive Instr where
  | imm (dst : Reg) (value : Byte)
  | mov (dst src : Reg)
  | add (dst src : Reg)
  | sub (dst src : Reg)
  | trap (fault : Fault)
  | ble (left right : Reg) (offset : Nat)
  | jump (offset : Nat)
  | ret (src : Reg)

abbrev Image := List Instr

def write (rs : File) (d : Reg) (v : Byte) : File :=
  fun i => if i = d then v else rs i

def difference (a b : Byte) : Byte :=
  ⟨a.val - b.val, Nat.lt_of_le_of_lt (Nat.sub_le _ _) a.isLt⟩

/-- The PC advances through the flat image. A taken forward branch skips
    exactly its offset in instructions. Falling off the end has no result. -/
def run : Image → Nat → File → Bool → Answer
  | [], _, _, _ => none
  | _ :: tail, skip + 1, rs, flag => run tail skip rs flag
  | .imm d v :: tail, 0, rs, flag => run tail 0 (write rs d v) flag
  | .mov d s :: tail, 0, rs, flag => run tail 0 (write rs d (rs s)) flag
  | .add d s :: tail, 0, rs, _ =>
    let sum := (rs d).val + (rs s).val
    run tail 0 (write rs d ⟨sum % 256, Nat.mod_lt _ (by decide)⟩) (decide (256 ≤ sum))
  | .sub d s :: tail, 0, rs, _ =>
    run tail 0 (write rs d (difference (rs d) (rs s)))
      (decide ((rs d).val < (rs s).val))
  | .trap fault :: tail, 0, rs, flag =>
    if flag then some (.error fault) else run tail 0 rs flag
  | .ble a b off :: tail, 0, rs, flag =>
    if (rs a).val > (rs b).val then run tail 0 rs flag else run tail off rs flag
  | .jump off :: tail, 0, rs, flag => run tail off rs flag
  | .ret s :: _, 0, rs, _ => some (.ok (rs s))

theorem skip (a b : Image) (rs : File) (flag : Bool) :
    run (a ++ b) a.length rs flag = run b 0 rs flag := by
  induction a with
  | nil => rfl
  | cons _ _ ih => exact ih

-- Assembly is total. The register capacity proof excludes aliases.
def reg (i : Nat) : Reg := ⟨i % 16, Nat.mod_lt _ (by decide)⟩

def alu (d s : Reg) : F1.Op → Image
  | .add => [.add d s, .trap .overflow]
  | .sub => [.sub d s, .trap .underflow]
  | .wrap => [.add d s]

def select (a b : Reg) (yes no : Image) : Image :=
  [.ble a b (yes.length + 1)] ++ yes ++ [.jump no.length] ++ no

def emit {n} : {i j : Nat} → F1.Code n i j → Image
  | d, _, .push v => [.imm (reg (n+d)) v]
  | d, _, .load i => [.mov (reg (n+d)) (reg i.val)]
  | _, d+1, .op k => alu (reg (n+d)) (reg (n+(d+1))) k
  | _, _, @F1.Code.branch _ d _ yes no => select (reg (n+d)) (reg (n+(d+1))) (emit yes) (emit no)
  | _, _, .seq a b => emit a ++ emit b

def need {n} : {i j : Nat} → F1.Code n i j → Nat
  | d, _, .push _ => n+d+1
  | d, _, .load _ => n+d+1
  | _, _, @F1.Code.op _ d _ => n+(d+2)
  | _, _, @F1.Code.branch _ d _ yes no => max (n+(d+2)) (max (need yes) (need no))
  | _, _, .seq a b => max (need a) (need b)

def assemble : {n : Nat} → F1.Block n → Image
  | n, .ret code => emit code ++ [.ret (reg n)]
  | _, .store code next => emit code ++ assemble next

def required : {n : Nat} → F1.Block n → Nat
  | _, .ret code => need code
  | n, .store code next => max (n+1) (max (need code) (required next))

def locals {n} (env : Env n) (rs : File) := ∀ i, rs (reg i.val) = env i

def holds (n : Nat) (rs : File) : {d : Nat} → F1.Stack d → Prop
  | 0, _ => True
  | d+1, s => rs (reg (n+d)) = s.1 ∧ holds n rs s.2

structure Rep {n d} (env : Env n) (s : F1.Stack d) (rs : File) : Prop where
  args : locals env rs
  stack : holds n rs s

theorem earlier {i j : Nat} (rs : File) (v : Byte) (lt : i < j) (fit : j < 16) :
    write rs (reg j) v (reg i) = rs (reg i) := by
  apply ite_eq_right
  intro eq
  have same := congrArg Fin.val eq
  change i % 16 = j % 16 at same
  rw [Nat.mod_eq_of_lt (Nat.lt_trans lt fit), Nat.mod_eq_of_lt fit] at same
  exact Nat.ne_of_lt lt same

theorem keep {n d j} {rs : File} {s : F1.Stack d} (v : Byte) (fit : j < 16)
    (below : n+d ≤ j) (h : holds n rs s) : holds n (write rs (reg j) v) s := by
  induction d with
  | zero => exact True.intro
  | succ d ih =>
    rw [holds] at h ⊢
    exact ⟨(earlier rs v below fit).trans h.1, ih (Nat.le_of_lt below) h.2⟩

theorem Rep.push {n d} {env : Env n} {rs : File} {s : F1.Stack d}
    (h : Rep env s rs) (v : Byte) (fit : n+d < 16) :
    Rep env (d := d+1) (v, s) (write rs (reg (n+d)) v) := by
  refine ⟨fun i => (earlier rs v (Nat.lt_of_lt_of_le i.isLt (Nat.le_add_right n d)) fit).trans
    (h.args i), ?_⟩
  exact ⟨ite_eq_left rfl, keep v fit (Nat.le_refl _) h.stack⟩

def resume {α} (v : Except Fault α) (next : α → Answer) : Answer :=
  match v with
  | .error e => some (.error e)
  | .ok x => next x

theorem alu_correct (d s : Reg) (k : F1.Op) (rs : File) (flag : Bool)
    (tail : Image) (next : Byte → Answer)
    (done : ∀ v b, run tail 0 (write rs d v) b = next v) :
    run (alu d s k ++ tail) 0 rs flag = resume (k.apply (rs d) (rs s)) next := by
  cases k with
  | wrap => exact done _ _
  | add =>
    simp only [alu, List.cons_append, List.nil_append, run, F1.Op.apply, checkedAdd]
    by_cases h : (rs d).val + (rs s).val < 256
    · rw [decide_eq_false (Nat.not_le_of_lt h), dite_eq_left h]
      have eq : F1.wrap (rs d) (rs s) = ⟨_, h⟩ := Fin.ext (Nat.mod_eq_of_lt h)
      change run tail 0 (write rs d (F1.wrap (rs d) (rs s))) false = _
      rw [eq]
      exact done _ _
    · rw [decide_eq_true (Nat.le_of_not_gt h), dite_eq_right h]
      rfl
  | sub =>
    simp only [alu, List.cons_append, List.nil_append, run, F1.Op.apply, checkedSub]
    by_cases borrow : (rs d).val < (rs s).val
    · rw [decide_eq_true borrow, ite_eq_left borrow]
      rfl
    · rw [decide_eq_false borrow, ite_eq_right borrow]
      exact done _ _

theorem select_correct (a b : Reg) (yes no tail : Image) (rs : File) (flag : Bool)
    (x y : Answer)
    (hy : run (yes ++ ([.jump no.length] ++ no ++ tail)) 0 rs flag = x)
    (hn : run (no ++ tail) 0 rs flag = y) :
    run (select a b yes no ++ tail) 0 rs flag =
      if (rs a).val > (rs b).val then x else y := by
  simp only [select, List.append_assoc, List.cons_append, List.nil_append, run]
  split
  · exact hy
  · have jump := skip (yes ++ [.jump no.length]) (no ++ tail) rs flag
    rw [List.append_assoc, List.length_append] at jump
    exact jump.trans hn

/-- For any continuation, keep the prefix of registers representing the
    environment and the complete live stack. Faults bypass the continuation. -/
theorem emit_correct {n i j} (code : F1.Code n i j) (env : Env n) (fit : need code ≤ 16) :
    ∀ (s : F1.Stack i) (rs : File) (flag : Bool) (tail : Image) (next : F1.Stack j → Answer),
      Rep env s rs →
      (∀ t r f, Rep env t r → run tail 0 r f = next t) →
      run (emit code ++ tail) 0 rs flag = resume (code.exec env s) next := by
  induction code with
  | push v =>
    intro s rs flag tail next h done
    exact done (v, s) _ flag (h.push v fit)
  | load index =>
    intro s rs flag tail next h done
    simp only [emit, List.cons_append, List.nil_append, run, h.args index]
    exact done (env index, s) _ flag (h.push _ fit)
  | @op d k =>
    intro s rs flag tail next h done
    have old : Rep env (d := d) s.2.2 rs := ⟨h.args, h.stack.2.2⟩
    have capacity : n+d < 16 := Nat.le_trans (Nat.le_succ _) fit
    rw [emit, alu_correct _ _ _ _ _ _ (fun v => next (v, s.2.2))
      (fun v b => done _ _ b (old.push v capacity)), h.stack.1, h.stack.2.1, F1.Code.exec]
    unfold F1.put
    cases k.apply s.2.1 s.1 <;> rfl
  | @branch d k yes no hy hn =>
    intro s rs flag tail next h done
    have old : Rep env (d := d) s.2.2 rs := ⟨h.args, h.stack.2.2⟩
    rw [need, Nat.max_le, Nat.max_le] at fit
    have left := hy fit.2.1 _ _ flag ([.jump (emit no).length] ++ emit no ++ tail) next old
      (fun t r f live => by
        simp only [List.cons_append, List.nil_append, run]
        exact (skip _ _ r f).trans (done t r f live))
    have right := hn fit.2.2 _ _ flag tail next old done
    rw [emit, select_correct _ _ _ _ _ _ _ _ _ left right, h.stack.1, h.stack.2.1, F1.Code.exec]
    split <;> rfl
  | seq a b ha hb =>
    intro s rs flag tail next h done
    rw [need, Nat.max_le] at fit
    rw [emit, List.append_assoc, ha fit.1 s rs flag _ (fun t => resume (b.exec env t) next) h
      (fun t r f live => hb fit.2 t r f tail next live done), F1.Code.exec]
    cases a.exec env s <;> rfl

theorem extend_locals {n} {env : Env n} {rs : File} {s : F1.Stack 1}
    (h : Rep env s rs) : locals (extend env s.1) rs := by
  intro i
  rw [extend]
  split
  · exact h.args ⟨i.val, by assumption⟩
  · rename_i hn
    have eq := Nat.le_antisymm (Nat.le_of_lt_succ i.isLt) (Nat.le_of_not_gt hn)
    rw [eq]
    exact h.stack.1

theorem finish {α} (out : Except Fault α) (k : α → Outcome) :
    resume out (fun t => some (k t)) = some (out >>= k) := by
  cases out <;> rfl

theorem assemble_correct {n} (block : F1.Block n) (fit : required block ≤ 16) :
    ∀ env rs flag, locals env rs → run (assemble block) 0 rs flag = some (block.exec env) := by
  induction block with
  | @ret n code =>
    intro env rs flag h
    rw [assemble, emit_correct code env fit () rs flag [.ret (reg n)] (fun t => some (.ok t.1))
      ⟨h, True.intro⟩ (fun t r f live => congrArg (fun x => some (Except.ok x : Outcome)) live.stack.1),
      F1.Block.exec]
    exact finish (code.exec env ()) (fun t => .ok t.1)
  | @store n code next ih =>
    intro env rs flag h
    rw [required, Nat.max_le, Nat.max_le] at fit
    rw [assemble, emit_correct code env fit.2.1 () rs flag _ (fun t => some (next.exec (extend env t.1)))
      ⟨h, True.intro⟩ (fun _ _ _ live => ih fit.2.2 _ _ _ (extend_locals live)),
      F1.Block.exec]
    exact finish (code.exec env ()) (fun t => next.exec (extend env t.1))

def start (x y : Byte) : File := fun i => if i.val = 0 then x else y

def execute (image : Image) (x y : Byte) := run image 0 (start x y) false

def Executes (image : Image) (x y : Byte) (r : Outcome) (events : List String) : Prop :=
  execute image x y = some r ∧ events = []

def Preserves (block : F1.Block 2) (image : Image) : Prop :=
  ∀ x y r t, Executes image x y r t ↔ F1.Executes block x y r t

theorem preserves (block : F1.Block 2) (fit : required block ≤ 16) :
    Preserves block (assemble block) := by
  intro x y r t
  have initial : locals (n := 2) (fun i => if i.val = 0 then x else y) (start x y) := by
    intro i
    exact congrArg (fun k : Nat => if k = 0 then x else y)
      (Nat.mod_eq_of_lt (Nat.lt_trans i.isLt (by decide : 2 < 16)))
  unfold Executes execute F1.Executes F1.run
  rw [assemble_correct block fit _ _ _ initial]
  exact and_congr (Iff.intro Option.some.inj (congrArg some)) Iff.rfl

end F4
