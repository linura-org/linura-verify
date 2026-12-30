import F2
import F1Artifact
import A3Distance

namespace F2

def renderBody {m} : {n : Nat} → Body Args m n → String
  | _, .tail i args => args.render ++ "tail " ++ F1.slotText i.val ++ "\n"
  | _, .call i args rest =>
    args.render ++ "call " ++ F1.slotText i.val ++ "\nstore\n" ++ renderBody rest

def render : {m : Nat} → Target m → String
  | _, .empty => ""
  | _, .leaf prior code => render prior ++ "leaf\n" ++ code.render
  | _, .link prior body => render prior ++ "caller\n" ++ renderBody body

inductive Revision where
  | first | second

def Revision.spec : Revision → A2.Spec
  | .first => A2.v1
  | .second => A2.v2

def Revision.label : Revision → String
  | .first => "v1"
  | .second => "v2"

def direct {m} (i : Fin m) (c : A2.Call) : Body Slots m 2 := .tail i (c.left, c.right)

def routed (f : R0.Function) (finish : Fin 4) : Source 5 :=
  let base : Source 1 := .leaf .empty f
  let left : Source 2 := .link base (direct 0 A2.available)
  let right : Source 3 := .link left (direct 0 A2.shortfall)
  let ready : Source 4 := .leaf right Sources.credit
  .link ready (.call 1 (0, 1) (.call 2 (0, 1) (.tail finish (2, 3))))

def graph (f : R0.Function) := routed f 3

def compiled (f : R0.Function) := compile (graph f)

def image (f : R0.Function) (rev : Revision) (target : Target 5) : String :=
  "F2/v1\nadjust " ++ f.name ++ " " ++ rev.label ++ "\n" ++ render target

/-- All caller guarantees are for the actual target table, including the two
    intermediate exports. Agreement on distance alone can hide swapped calls. -/
structure Certified (top provider left right finish : String) (f : R0.Function)
    (rev : Revision) (bytes : String) (target : Target 5) : Prop where
  source : A3.System top provider left right finish f
  imported : R0.Guarantee provider f rev.spec
  exactCode : target = compile (graph f)
  exactImage : image f rev target = bytes
  allEntries : Matches (interpret (graph f)) (run target)
  available : R0.Behavior (steps (run target 1)) A2.availableSpec
  shortfall : R0.Behavior (steps (run target 2)) A2.shortfallSpec
  distance : R0.Behavior (steps (run target 4)) A3.distance

theorem certify (top provider left right finish : String) (f : R0.Function)
    (rev : Revision) (bytes : String)
    (system : A3.System top provider left right finish f)
    (imported : R0.Guarantee provider f rev.spec)
    (a : A2.Linked left A2.available f A2.availableSpec)
    (b : A2.Linked right A2.shortfall f A2.shortfallSpec)
    (binding : image f rev (compile (graph f)) = bytes) :
    Certified top provider left right finish f rev bytes (compile (graph f)) := by
  have agree := preserves (graph f)
  exact ⟨system, imported, rfl, binding, agree, F1.transfer a.2 (agree 1),
    F1.transfer b.2 (agree 2), F1.transfer system.2.2.2.2.2 (agree 4)⟩

end F2
