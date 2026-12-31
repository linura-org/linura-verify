import A7

/- Body-level control transfers. Each scalar expression is an opaque region
   with a normal outcome and a conservative fault exit. -/
namespace FlowCoverage
open A5 A6

inductive Block where
  | finish | init | guard

inductive Edge where
  | result | fault | next | taken | fallthrough

def shape : {ctx : List Nat} → {t : Nat} → Flow ctx t → List Block
  | _, _, .done _ => [.finish]
  | _, _, .bind _ rest => .init :: shape rest
  | _, _, .early _ _ rest => .guard :: shape rest

-- Only a successful initializer or a false guard can reach the next block.
-- A true guard evaluates its own value, which can itself fault.
inductive Path : List Block → List Edge → Prop where
  | result : Path [.finish] [.result]
  | fault : Path (k :: ks) [.fault]
  | next : Path ks es → Path (.init :: ks) (.next :: es)
  | fallthrough : Path ks es → Path (.guard :: ks) (.fallthrough :: es)
  | taken : Path [.finish] es → Path (.guard :: ks) (.taken :: es)

def terminal {t} (v : Result t) : List Edge :=
  match v with
  | .ok _ => [.result]
  | .error _ => [.fault]

def trace : {ctx : List Nat} → {t : Nat} → Flow ctx t → Frame ctx → List Edge
  | _, _, .done value, env => terminal (value.run env)
  | _, _, .bind init rest, env =>
    match init.run env with
    | .error _ => [.fault]
    | .ok x => .next :: trace rest (x, env)
  | _, _, .early test value rest, env =>
    match test.run env with
    | .error _ => [.fault]
    | .ok flag => if 1 ≤ flag.val then .taken :: terminal (value.run env)
                  else .fallthrough :: trace rest env

private theorem terminalPath {t} (v : Result t) : Path [.finish] (terminal v) := by
  cases v
  · exact .fault
  · exact .result

def exit : List Edge → List Edge
  | [] => []
  | [e] => [e]
  | _ :: b :: es => exit (b :: es)

private theorem skip {ks es} (ok : Path ks es) (e : Edge) : exit (e :: es) = exit es := by
  cases ok <;> rfl

theorem covers {ctx t} (flow : Flow ctx t) (env : Frame ctx) :
    Path (shape flow) (trace flow env) ∧ exit (trace flow env) = terminal (eval flow env) := by
  induction flow with
  | done value =>
    refine ⟨terminalPath _, ?_⟩
    rw [trace, eval]
    cases value.run env <;> rfl
  | bind init rest ih =>
    rw [trace, shape, eval]
    cases init.run env with
    | error => exact ⟨.fault, rfl⟩
    | ok x =>
      obtain ⟨p, q⟩ := ih (x, env)
      exact ⟨.next p, (skip p _).trans q⟩
  | early test value rest ih =>
    rw [trace, shape, eval]
    cases test.run env with
    | error => exact ⟨.fault, rfl⟩
    | ok flag =>
      by_cases h : 1 ≤ flag.val
      · simp only [h, ↓reduceIte]
        have p := terminalPath (value.run env)
        exact ⟨.taken p, (skip p _).trans (by cases value.run env <;> rfl)⟩
      · simp only [h, ↓reduceIte]
        exact ⟨.fallthrough (ih env).1, (skip (ih env).1 _).trans (ih env).2⟩

inductive Transfer where
  | fault | leave | back
  deriving DecidableEq

def transfer {α} : A7.Tick α → Transfer
  | .fault _ => .fault
  | .stop => .leave
  | .next _ => .back

def loopEdges := [Transfer.fault, .leave, .back]

theorem loopCovers (l : A7.Loop) (x : A7.State) :
    transfer (A7.source l x) ∈ loopEdges ∧
    transfer (A7.lowered l x) = transfer (A7.source l x) := by
  rw [A7.sameStep]
  constructor
  · cases A7.source l x with
    | fault => exact (by decide : Transfer.fault ∈ loopEdges)
    | stop => exact (by decide : Transfer.leave ∈ loopEdges)
    | next => exact (by decide : Transfer.back ∈ loopEdges)
  · rfl

theorem redirectedExit (l : A7.Loop) (x : A7.State) (stops : A7.source l x = .stop) :
    transfer (A7.lowered l x) ≠ .back := by
  rw [A7.sameStep, stops]
  exact (by decide : Transfer.leave ≠ Transfer.back)

end FlowCoverage
