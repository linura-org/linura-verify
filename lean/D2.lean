import D1

namespace D2
open A5 F3

inductive Metric where
  | operands | frames

/-- Count a scalar as one slot. A packed argument cell holds a marker
    and all arguments that have not yet moved to the callee. -/
def slots : Shape → Nat
  | [] => 0
  | .scalar _ :: rest => slots rest + 1
  | .args ts :: rest => slots rest + 1 + ts.length

def live (m : Metric) (ctx : List Nat) (s : Shape) : Nat :=
  match m with
  | .operands => slots s
  | .frames => ctx.length + 1  -- parameters, locals and activation

abbrev Trace (α : Type) := List Nat × Eval α

/-- Sample the entry to an instruction and each successful exit. -/
def record {ctx : List Nat} {i j : Shape} (m : Metric) (_ : Instr ctx i j)
    (r : Trace (Stack j)) : Trace (Stack j) :=
  let samples := live m ctx i :: r.1
  match r.2 with
  | .error e => (samples, .error e)
  | .ok st => (samples ++ [live m ctx j], .ok st)

def chain {α β} (r : Trace α) (next : α → Trace β) : Trace β :=
  match r.2 with
  | .error e => (r.1, .error e)
  | .ok mid => let rest := next mid; (r.1 ++ rest.1, rest.2)

def trace (m : Metric) : {ctx : List Nat} → {i j : Shape} →
    Instr ctx i j → Frame ctx → Stack i → Trace (Stack j)
  | _, _, _, code@(.branch yes no), env, st =>
    record m code (if 1 ≤ st.1.val then trace m yes env st.2 else trace m no env st.2)
  | _, _, _, code@(.store body), env, st =>
    record m code (trace m body (st.1, env) st.2)
  | _, _, _, @Instr.invoke ctx s ts t index target, _, st =>
    let child := trace m target st.1 ()
    record m (@Instr.invoke ctx s ts t index target) (child.1.map (live m ctx s + ·), D1.resume st.2 child.2)
  | _, _, _, code@(.seq a b), env, st =>
    record m code (chain (trace m a env st) (trace m b env))
  | _, _, _, code@(.push _), env, st => record m code ([], exec code env st)
  | _, _, _, code@(.load _), env, st => record m code ([], exec code env st)
  | _, _, _, code@(.op _), env, st => record m code ([], exec code env st)
  | _, _, _, code@(.empty), env, st => record m code ([], exec code env st)
  | _, _, _, code@(.pair), env, st => record m code ([], exec code env st)

def bound {ctx i j} (m : Metric) (_ : Instr ctx i j) (inner : Nat) :=
  max (max (live m ctx i) (live m ctx j)) inner

def peak (m : Metric) : {ctx : List Nat} → {i j : Shape} → Instr ctx i j → Nat
  | _, _, _, code@(.branch yes no) => bound m code (max (peak m yes) (peak m no))
  | _, _, _, code@(.store body) => bound m code (peak m body)
  | _, _, _, @Instr.invoke ctx s ts t index target =>
    bound m (@Instr.invoke ctx s ts t index target) (live m ctx s + peak m target)
  | _, _, _, code@(.seq a b) => bound m code (max (peak m a) (peak m b))
  | _, _, _, code@(.push _) => bound m code 0
  | _, _, _, code@(.load _) => bound m code 0
  | _, _, _, code@(.op _) => bound m code 0
  | _, _, _, code@(.empty) => bound m code 0
  | _, _, _, code@(.pair) => bound m code 0

def Within {α} (r : Trace α) (v : Eval α) (limit : Nat) : Prop :=
  r.2 = v ∧ ∀ n ∈ r.1, n ≤ limit

theorem Within.raise {α} {r : Trace α} {v x y} (h : Within r v x) (le : x ≤ y) :
    Within r v y :=
  ⟨h.1, fun n hn => Nat.le_trans (h.2 n hn) le⟩

theorem recordWithin {ctx i j} (m : Metric) (code : Instr ctx i j)
    {r : Trace (Stack j)} {v x} (h : Within r v x) :
    Within (record m code r) v (bound m code x) := by
  have before : live m ctx i ≤ bound m code x :=
    Nat.le_trans (Nat.le_max_left _ _) (Nat.le_max_left _ _)
  have after : live m ctx j ≤ bound m code x :=
    Nat.le_trans (Nat.le_max_right _ _) (Nat.le_max_left _ _)
  have inner := (h.raise (y := bound m code x) (Nat.le_max_right _ _)).2
  rw [record, h.1]
  have entered : ∀ n ∈ live m ctx i :: r.1, n ≤ bound m code x := by
    intro n hn
    exact (List.mem_cons.mp hn).elim (fun e => e.symm ▸ before) (inner n)
  cases v with
  | error _ => exact ⟨rfl, entered⟩
  | ok _ =>
    refine ⟨rfl, fun n hn => ?_⟩
    exact (List.mem_append.mp hn).elim (entered n) (fun e => (List.mem_singleton.mp e).symm ▸ after)

theorem atomic {ctx i j} (m : Metric) (code : Instr ctx i j) (v : Eval (Stack j)) :
    Within (record m code ([], v)) v (bound m code 0) :=
  recordWithin m code ⟨rfl, fun _ h => False.elim (List.not_mem_nil h)⟩

theorem chainWithin {α β} {r : Trace α} {v : Eval α} {x y : Nat}
    {next : α → Trace β} {k : α → Eval β}
    (first : Within r v x) (rest : ∀ a, Within (next a) (k a) y) :
    Within (chain r next) (v >>= k) (max x y) := by
  rw [chain, first.1]
  cases v with
  | error _ => exact ⟨rfl, (first.raise (Nat.le_max_left x y)).2⟩
  | ok a =>
    refine ⟨(rest a).1, fun n hn => ?_⟩
    exact (List.mem_append.mp hn).elim
      ((first.raise (Nat.le_max_left x y)).2 n) (((rest a).raise (Nat.le_max_right x y)).2 n)

/-- All suspended slots remain live throughout the callee, even on a fault. -/
theorem suspended {xs : List Nat} {limit} (base : Nat) (h : ∀ n ∈ xs, n ≤ limit) :
    ∀ n ∈ xs.map (base + ·), n ≤ base + limit := by
  induction xs with
  | nil => exact fun _ e => False.elim (List.not_mem_nil e)
  | cons x xs ih =>
    intro n hn
    cases List.mem_cons.mp hn with
    | inl eq => exact eq.symm ▸ Nat.add_le_add (Nat.le_refl base) (h x List.mem_cons_self)
    | inr rest => exact ih (fun y hy => h y (List.mem_cons.mpr (.inr hy))) n rest

theorem sound (m : Metric) {ctx i j} (code : Instr ctx i j) :
    ∀ env st, Within (trace m code env st) (exec code env st) (peak m code) := by
  induction code with
  | push | load | op | empty | pair =>
    intro env st
    exact atomic m _ (exec _ env st)
  | branch yes no left right =>
    intro env st
    rw [trace, peak, exec]
    apply recordWithin
    split
    · exact (left env st.2).raise (Nat.le_max_left _ _)
    · exact (right env st.2).raise (Nat.le_max_right _ _)
  | store body ih =>
    intro env st
    rw [trace, peak, exec]
    exact recordWithin m _ (ih _ _)
  | invoke idx target ih =>
    intro env st
    rw [trace, peak, exec]
    apply recordWithin
    have h := ih st.1 ()
    exact ⟨congrArg (D1.resume st.2) h.1, suspended _ h.2⟩
  | seq a b first rest =>
    intro env st
    rw [trace, peak, exec]
    exact recordWithin m _ (chainWithin (first env st) (rest env))

def entryPeaks (f : A5.Function) : Nat × Nat :=
  (peak .operands f.entry.target, peak .frames f.entry.target)

def limits (rows : Program) : D1.Limits :=
  match compile [] rows with
  | none => []
  | some fs => fs.map entryPeaks

structure Certified (rows target : Program) (bounds : D1.Limits) : Prop where
  lowering : F3.Certified rows target
  coverage : ∃ fs, compile [] rows = some fs ∧ fs.map exportRow = target ∧
    fs.map entryPeaks = bounds ∧ ∀ f ∈ fs, ∀ m env,
      Within (trace m f.entry.target env ()) (exec f.entry.target env ()) (peak m f.entry.target)

theorem certify (rows target : Program) (bounds : D1.Limits) (base : F3.Certified rows target)
    (binding : limits rows = bounds) : Certified rows target bounds := by
  obtain ⟨fs, eq, imageEq, _⟩ := base.allEntries
  refine ⟨base, fs, eq, imageEq, ?_, fun f _ m env => sound m f.entry.target env ()⟩
  unfold limits at binding
  rw [eq] at binding
  exact binding

end D2
