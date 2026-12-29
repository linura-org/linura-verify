import A5

namespace F3
open A5

def Slot.index : {ctx : List Nat} → {t : Nat} → Slot ctx t → Nat
  | _, _, .here => 0
  | _, _, .next i => i.index + 1

def literalFields (t : Nat) : Int → List Nat
  | .ofNat n => [0, t, 0, n]
  | .negSucc n => [0, t, 1, n + 1]

def opcode : Op → Nat
  | .add => 2
  | .sub => 3
  | .gt => 4

/-- Structured branches carry explicit delimiters. Already linked callees
    are rendered by index, so sharing never expands the instruction stream. -/
def render : {ctx : List Nat} → {i j : Shape} → Instr ctx i j → Steps
  | _, _, _, @Instr.push _ _ t v => [literalFields t v.val]
  | _, _, _, .load i => [[1, i.index]]
  | _, _, _, .op k => [[opcode k]]
  | _, _, _, .branch yes no => [[5]] ++ render yes ++ [[8]] ++ render no ++ [[9]]
  | _, _, _, @Instr.store _ _ _ t next => [7, t] :: render next
  | _, _, _, .empty => [[10]]
  | _, _, _, @Instr.pair _ _ t _ => [[11, t]]
  | _, _, _, @Instr.invoke _ _ ts t i _ => [[6, i, t, ts.length]]
  | _, _, _, .seq a b => render a ++ render b

def exportRow (f : Function) : Row :=
  (f.name, signature f, render f.entry.target ++ [[12]])

def image (rows : Program) : Program :=
  match compile [] rows with
  | none => []
  | some fs => fs.map exportRow

def observes {t} (value result : Result t) (events : List String) : Prop :=
  value = result ∧ events = []

def Matches (f : Function) : Prop :=
  ∀ env result events, observes (run f.entry.target env) result events ↔
    observes (f.run env) result events

theorem matchesEntry (f : Function) : Matches f := by
  intro env result events
  change observes (run f.entry.target env) result events ↔ observes (f.entry.source env) result events
  rw [f.entry.agrees]

/-- Transport any proved postcondition, including one relating different
    arguments or distinguishing the two arithmetic faults. -/
theorem transfer (f : Function) (P : Frame f.args → Result f.result → Prop)
    (source : ∀ env, P env (f.run env)) : ∀ env, P env (run f.entry.target env) := by
  intro env
  rw [f.entry.agrees]
  exact source env

structure Certified (rows target : Program) : Prop where
  source : A5.Certified rows
  exactImage : image rows = target
  allEntries : ∃ fs, compile [] rows = some fs ∧ fs.map exportRow = target ∧
    fs.map A5.Function.name = rows.map Prod.fst ∧ fs.map signature = rows.map declared ∧
    ∀ f ∈ fs, Matches f ∧ ∀ P : Frame f.args → Result f.result → Prop,
      (∀ env, P env (f.run env)) → ∀ env, P env (run f.entry.target env)

theorem certify (rows target : Program) (source : A5.Certified rows)
    (binding : image rows = target) : Certified rows target := by
  obtain ⟨fs, eq, sigs, _⟩ := source.complete
  refine ⟨source, binding, fs, eq, ?_, A5.inventory (fun name _ => name) [] rows fs eq,
    sigs, fun f _ => ⟨matchesEntry f, transfer f⟩⟩
  unfold image at binding
  rw [eq] at binding
  exact binding

end F3
