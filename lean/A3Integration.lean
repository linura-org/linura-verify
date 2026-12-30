import F2Artifact

namespace A3.Integration
open M0

/-- A missing implication is a system counterexample only with a reachable
    call and an actual result contradicting the external goal. -/
structure Failure (system : Component) (offered required : Contract) (goal : A2.Spec)
    (x y a b result : Byte) : Prop where
  legal : required.pre a b
  offeredResult : offered.post a b (.ok result) []
  incompatible : ¬ Refines offered required
  runs : system x y (.ok result) []
  wrong : result.val ≠ goal x.val y.val
  refutes : ¬ R0.Behavior system goal

theorem expose {l r f : Component} {left right goal : A2.Spec} {offered required : Contract}
    {x y a b result : Byte}
    (first : R0.Behavior l left) (second : R0.Behavior r right)
    (last : Meets f offered) (wiring : Connects left right required goal)
    (ha : a.val = left x.val y.val) (hb : b.val = right x.val y.val)
    (ready : offered.pre a b) (observed : f a b (.ok result) [])
    (wrong : result.val ≠ goal x.val y.val) :
    Failure (combine l r f) offered required goal x y a b result := by
  obtain ⟨u, hu, runLeft⟩ := first x y
  obtain ⟨v, hv, runRight⟩ := second x y
  have reached : combine l r f x y (.ok result) [] := by
    unfold combine
    rw [chain_ok runLeft, chain_ok runRight, show u = a from Fin.ext (hu.trans ha.symm),
      show v = b from Fin.ext (hv.trans hb.symm)]
    exact observed
  obtain ⟨legal, sufficient⟩ := wiring x y a b ha hb
  have supplied := (last a b ready).2 _ _ observed
  refine ⟨legal, supplied, ?_, reached, wrong, ?_⟩
  · intro refines
    obtain ⟨_, value, same, _⟩ := sufficient _ _ (refines.preserves a b legal _ _ supplied)
    exact wrong ((congrArg Fin.val (Except.ok.inj same)).trans value)
  · intro system
    obtain ⟨_, value, obs⟩ := system x y
    exact wrong ((congrArg Fin.val (Except.ok.inj ((obs _ _).mp reached).1)).trans value)

theorem returns {f : Component} {s : A2.Spec} (proof : R0.Behavior f s)
    (x y v : Byte) (eq : v.val = s x.val y.val) : f x y (.ok v) [] := by
  obtain ⟨w, value, obs⟩ := proof x y
  exact (obs _ _).mpr ⟨congrArg Except.ok (Fin.ext (eq.trans value.symm)), rfl⟩

/-- The F1 wrapping witness is outside the required call domain. -/
theorem wrappingRefines : Refines (totalContract F1.wrapSpec) exactSum := by
  refine ⟨fun _ _ _ => True.intro, ?_⟩
  intro a b bound r t step
  obtain ⟨v, value, same, empty⟩ := step
  exact ⟨v, value.trans (Nat.mod_eq_of_lt (Nat.lt_succ_of_le bound)), same, empty⟩

theorem fullDomainFails : ¬ Refines (totalContract F1.wrapSpec) (totalContract Fixtures.credit) := by
  intro edge
  have actual := (fromBehavior F1.wrappingCorrect 254 2 True.intro).2 _ _ F1.wrapMismatch.2.1
  obtain ⟨v, value, same, _⟩ := edge.preserves 254 2 True.intro _ _ actual
  have impossible : (0 : Nat) = 255 := (congrArg Fin.val (Except.ok.inj same)).trans value
  cases impossible

def candidate (f : R0.Function) := F2.compile (F2.routed f 0)
def exportAt (f : R0.Function) (i : Fin 5) := F2.steps (F2.run (candidate f) i)

/-- Local correctness of all four components in the candidate image.
    No compatibility or distance result is assumed. -/
structure Locals (provider left right finish : String) (f : R0.Function)
    (rev : F2.Revision) (bytes : String) : Prop where
  image : F2.image f rev (candidate f) = bytes
  supplied : R0.Guarantee provider f rev.spec
  promised : R0.Guarantee provider f A2.v1
  first : A2.Linked left A2.available f A2.availableSpec
  second : A2.Linked right A2.shortfall f A2.shortfallSpec
  credit : R0.Guarantee finish Sources.credit Fixtures.credit
  adjusted : R0.Behavior (exportAt f 0) A2.v1
  above : R0.Behavior (exportAt f 1) A2.availableSpec
  below : R0.Behavior (exportAt f 2) A2.shortfallSpec
  addition : R0.Behavior (exportAt f 3) Fixtures.credit

theorem locals (provider left right finish : String) (f : R0.Function)
    (rev : F2.Revision) (bytes : String)
    (binding : F2.image f rev (candidate f) = bytes)
    (supplied : R0.Guarantee provider f rev.spec) (promised : R0.Guarantee provider f A2.v1)
    (a : A2.Linked left A2.available f A2.availableSpec)
    (b : A2.Linked right A2.shortfall f A2.shortfallSpec)
    (credit : R0.Guarantee finish Sources.credit Fixtures.credit) :
    Locals provider left right finish f rev bytes := by
  have agree := F2.preserves (F2.routed f 0)
  exact ⟨binding, supplied, promised, a, b, credit, F1.transfer promised.2 (agree 0),
    F1.transfer a.2 (agree 1), F1.transfer b.2 (agree 2), F1.transfer credit.2 (agree 3)⟩

structure Witness where
  x : Byte
  y : Byte
  a : Byte
  b : Byte
  actual : Byte
  expected : Byte

def sample : Witness := ⟨2, 254, 0, 252, 0, 252⟩

def Witness.values (s : Witness) : List Nat :=
  [s.x.val, s.y.val, s.a.val, s.b.val, s.actual.val, s.expected.val]

structure Comparison (top provider left right finish : String) (f : R0.Function)
    (rev : F2.Revision) (changed restored : String) : Prop where
  components : Locals provider left right finish f rev changed
  routedInputs : exportAt f 1 sample.x sample.y (.ok sample.a) [] ∧
    exportAt f 2 sample.x sample.y (.ok sample.b) []
  failure : Failure (exportAt f 4) (totalContract A2.v1) exactSum distance
    sample.x sample.y sample.a sample.b sample.actual
  recovery : F2.Certified top provider left right finish f rev restored (F2.compiled f)
  restoredResult : F2.steps (F2.run (F2.compiled f) 4) sample.x sample.y (.ok sample.expected) []
  bounded : Refines (totalContract F1.wrapSpec) exactSum
  unrestricted : ¬ Refines (totalContract F1.wrapSpec) (totalContract Fixtures.credit)
  alternative : R0.Behavior (combine (exportAt f 1) (exportAt f 2) (F1.Executes F1.wrapping)) distance

theorem compare (top provider left right finish : String) (f : R0.Function)
    (rev : F2.Revision) (changed restored : String)
    (parts : Locals provider left right finish f rev changed)
    (original : F2.Certified top provider left right finish f rev restored (F2.compiled f)) :
    Comparison top provider left right finish f rev changed restored := by
  have broken : Failure (F2.interpret (F2.routed f 0) 4) (totalContract A2.v1)
      exactSum distance 2 254 0 252 0 :=
    expose parts.first.2 parts.second.2 (fromBehavior parts.promised.2) routes rfl rfl True.intro
      (returns parts.promised.2 0 252 0 rfl) (by decide)
  have link := F2.preserves (F2.routed f 0) 4
  refine ⟨parts, ⟨returns parts.above 2 254 0 rfl, returns parts.below 2 254 252 rfl⟩,
    ⟨broken.legal, broken.offeredResult, broken.incompatible,
    (link _ _ _ _).mpr broken.runs, broken.wrong, ?_⟩, original, returns original.distance 2 254 252 rfl,
    wrappingRefines, fullDomainFails,
    compose parts.above parts.below (wrappingRefines.use (fromBehavior F1.wrappingCorrect)) routes⟩
  intro conclusion
  exact broken.refutes (F1.transfer conclusion (fun x y r t => (link x y r t).symm))

end A3.Integration
