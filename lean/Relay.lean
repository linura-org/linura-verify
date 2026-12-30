import F2

namespace A3.Relay
open M0 F2

abbrev Offers (m : Nat) := Fin m → Contract

/-- At every call select a requirement refined by the actual provider.
    Every permitted return must justify the continuation in its extended
    frame. Faults bypass the continuation and preserve the preceding trace. -/
def Route {m} (offers : Offers m) :
    {n : Nat} → Body Slots m n → Env n → Observation → Prop
  | _, .tail i args, env, post =>
    ∃ need, Refines (offers i) need ∧ need.pre (env args.1) (env args.2) ∧
      ∀ r t, need.post (env args.1) (env args.2) r t → post r t
  | _, .call i args rest, env, post =>
    ∃ need, Refines (offers i) need ∧ need.pre (env args.1) (env args.2) ∧
      (∀ f t, need.post (env args.1) (env args.2) (.error f) t → post (.error f) t) ∧
      ∀ v t, need.post (env args.1) (env args.2) (.ok v) t →
        Route offers rest (extend env v) (fun r u => post r (t ++ u))

def Delivers (actual post : Observation) : Prop :=
  (∃ r t, actual r t) ∧ ∀ r t, actual r t → post r t

theorem routed {m n} {offers : Offers m} {providers : Fin m → Component}
    (locals : ∀ i, Meets (providers i) (offers i)) (body : Body Slots m n)
    (env : Env n) (post : Observation) (wiring : Route offers body env post) :
    Delivers (sourceBody providers body env) post := by
  induction body generalizing post with
  | tail i args =>
    obtain ⟨_, edge, legal, accepts⟩ := wiring
    obtain ⟨progress, valid⟩ := edge.use (locals i) _ _ legal
    exact ⟨progress, fun r t run => accepts r t (valid _ _ run)⟩
  | call i args rest ih =>
    obtain ⟨_, edge, legal, failure, next⟩ := wiring
    obtain ⟨⟨r,t,ran⟩, valid⟩ := edge.use (locals i) _ _ legal
    constructor
    · cases r with
      | error f => exact ⟨_, t, .inl ⟨f, ran, rfl⟩⟩
      | ok v =>
        obtain ⟨w, u, step⟩ := (ih _ _ (next v t (valid _ _ ran))).1
        exact ⟨w, t ++ u, .inr ⟨v, t, u, ran, step, rfl⟩⟩
    · rintro r trace (⟨f, step, rfl⟩ | ⟨v, t, u, step, tail, rfl⟩)
      · exact failure f trace (valid _ _ step)
      · exact (ih _ _ (next v t (valid _ _ step))).2 _ _ tail

/-- A new export can depend only on earlier slots, including earlier
    callers. A leaf must supply a local proof without such dependencies. -/
inductive Linked : {m : Nat} → Source m → Offers m → Prop where
  | empty : Linked .empty Fin.elim0
  | leaf {m} {prior : Source m} {offers f c} :
      Linked prior offers → Meets (R0.Executes f) c →
      Linked (.leaf prior f) (append offers c)
  | link {m} {prior : Source m} {offers body} {c : Contract} :
      Linked prior offers → (∀ x y, c.pre x y →
        Route offers body (fun i => A2.arg i x y) (c.post x y)) →
      Linked (.link prior body) (append offers c)

private theorem add {m} {offers : Offers m} {providers : Fin m → Component} {f c}
    (prev : ∀ i, Meets (providers i) (offers i)) (last : Meets f c) :
    ∀ i, Meets (append providers f i) (append offers c i) := by
  intro i
  unfold append
  split
  · exact prev _
  · exact last

theorem Linked.source {m} {graph : Source m} {offers : Offers m} (links : Linked graph offers) :
    ∀ i, Meets (interpret graph i) (offers i) := by
  induction links with
  | empty => intro i; exact Fin.elim0 i
  | leaf _ proof ih => exact add ih proof
  | link _ ready ih => exact add ih (fun x y h => routed ih _ _ _ (ready x y h))

theorem Linked.target {m} {graph : Source m} {offers : Offers m} (links : Linked graph offers) :
    ∀ i, Meets (steps (run (compile graph) i)) (offers i) := by
  intro i x y legal
  obtain ⟨⟨r,t,ran⟩, valid⟩ := links.source i x y legal
  have eq := preserves graph i x y
  exact ⟨⟨r,t,(eq _ _).mpr ran⟩, fun out trace obs => valid _ _ ((eq out trace).mp obs)⟩

theorem behavior {f spec} (h : Meets f (totalContract spec)) : R0.Behavior f spec := by
  intro x y
  obtain ⟨⟨r,t,ran⟩, valid⟩ := h x y True.intro
  obtain ⟨v, value, rfl, rfl⟩ := valid r t ran
  refine ⟨v, value, ?_⟩
  intro out trace
  constructor
  · intro step
    obtain ⟨w, result, rfl, rfl⟩ := valid out trace step
    exact ⟨congrArg Except.ok (Fin.ext (result.trans value.symm)), rfl⟩
  · rintro ⟨rfl, rfl⟩
    exact ran

theorem same (c : Contract) : Refines c c :=
  ⟨fun _ _ h => h, fun _ _ _ _ _ h => h⟩

theorem call {m n} {offers : Offers m} {i : Fin m} {args : Slots n} {rest post} {env : Env n}
    (spec : A2.Spec) (edge : Refines (offers i) (totalContract spec))
    (next : ∀ v : Byte, v.val = spec (env args.1).val (env args.2).val →
      Route offers rest (extend env v) post) :
    Route offers (.call i args rest) env post := by
  refine ⟨_, edge, True.intro, ?_, ?_⟩
  · rintro _ _ ⟨_, _, h, _⟩
    cases h
  · rintro v t ⟨w, value, eq, rfl⟩
    cases Except.ok.inj eq
    exact next _ value

theorem finish {m n} {offers : Offers m} {i : Fin m} {args : Slots n} {env : Env n} {goal}
    (spec : A2.Spec) (edge : Refines (offers i) (totalContract spec))
    (value : spec (env args.1).val (env args.2).val = goal) :
    Route offers (.tail i args) env (Yields goal) := by
  refine ⟨_, edge, True.intro, ?_⟩
  intro r t obs
  rw [← value]
  exact obs

end A3.Relay
