import ObjectReader

/- J11. Select statements independently of the inventory and the typed
   witness. Only the consumer supplies the exact request and ordered plan. -/
namespace Admission.StatementBinding
open Reference RecordBinding RequestBinding ObjectResolution ObjectClosure ObjectReader

structure Choice where
  target : String
  claim : String
  assumptions : List String
  premises : List String
  statement : Array Nat
  deriving Lean.FromJson

structure Selection where
  request : Array Nat
  rows : List Choice
  deriving Lean.FromJson

def describes (c : Context) (g : Goal) (v : Choice) : Prop :=
  nameOf c g.key.target = v.target ∧ nameOf c g.key.claim = v.claim ∧
  g.assumptions.map (nameOf c) = v.assumptions ∧ g.deps.map (nameOf c) = v.premises

instance (c : Context) (g : Goal) (v : Choice) : Decidable (describes c g v) := by
  unfold describes
  infer_instance

-- Compare the bytes of the binding for this row. An equal byte string
-- elsewhere in the snapshot is insufficient.
def agrees (c : Context) (xs : List Binding) : List Row → List Choice → Bool
  | [], [] => true
  | [], _ :: _ => false
  | _ :: _, [] => false
  | row :: rows, v :: vs =>
    decide (describes c row.goal v) &&
      ((xs.any fun x => decide (x.ref = row.goal.statement) &&
        same x.raw.toList v.statement.toList) && agrees c xs rows vs)

theorem boundRow {c : Context} {xs : List Binding} {rows : List Row} {vs : List Choice}
    (ok : agrees c xs rows vs = true) (row : Row) (hr : row ∈ rows) :
    ∃ v ∈ vs, describes c row.goal v ∧
      ∃ x ∈ xs, x.ref = row.goal.statement ∧ x.raw = v.statement := by
  induction rows generalizing vs with
  | nil => cases hr
  | cons head tail ih =>
    cases vs with
    | nil => contradiction
    | cons v vs =>
      rw [agrees] at ok
      obtain ⟨desc, rest⟩ := Bool.and_eq_true_iff.mp ok
      obtain ⟨found, more⟩ := Bool.and_eq_true_iff.mp rest
      cases hr with
      | head =>
        obtain ⟨x, hx, hit⟩ := someMember found
        obtain ⟨ref, bytes⟩ := Bool.and_eq_true_iff.mp hit
        exact ⟨v, .head _, of_decide_eq_true desc, x, hx, of_decide_eq_true ref,
          (arrayExact _ _).mp bytes⟩
      | tail _ mem =>
        obtain ⟨w, hw, facts⟩ := ih more mem
        exact ⟨w, .tail _ hw, facts⟩

variable (s : Selection) (get : Reader) (hash : RecordIdentity.Digest) (read : Decoder)
  (level : Level) (b : Batch) (c : Context) (r : Request) (raw : Array Nat)
  (w : WireLinks) (p : Packet) (plan : List Item)

-- J11 and J12 share this check on one acquired snapshot.
def checkSnapshot (es : List Entry) : Option ContentRef :=
  gate (ObjectClosure.check hash read level b c r raw w p es) fun _ =>
    same raw.toList s.request.toList && agrees c (es.map Entry.binding) b.rows s.rows

def check : Option ContentRef :=
  match acquire get raw p plan with
  | none => none
  | some es => checkSnapshot s hash read level b c r raw w p es

theorem checkExact (d : ContentRef) :
    check s get hash read level b c r raw w p plan = some d ↔
      ObjectReader.check get hash read level b c r raw w p plan = some d ∧
      raw = s.request ∧ ∃ es, acquire get raw p plan = some es ∧
        agrees c (es.map Entry.binding) b.rows s.rows = true := by
  unfold check checkSnapshot ObjectReader.check
  cases acquire get raw p plan with
  | none => exact ⟨fun h => (nomatch h), fun h => nomatch h.1⟩
  | some es =>
    dsimp only
    rw [gateExact, Bool.and_eq_true_iff, arrayExact]
    constructor
    · rintro ⟨ok, eq, matchesPlan⟩
      exact ⟨ok, eq, es, rfl, matchesPlan⟩
    · rintro ⟨ok, eq, _, h, matchesPlan⟩
      cases Option.some.inj h
      exact ⟨ok, eq, matchesPlan⟩

theorem namedStatement (d : ContentRef)
    (ok : check s get hash read level b c r raw w p plan = some d)
    (t k : String) (ht : t ∈ r.targets.map Target.target) (hk : k ∈ requiredClaims r) :
    ∃ row ∈ b.rows, nameOf c row.goal.key.target = t ∧ nameOf c row.goal.key.claim = k ∧
      proved row = true ∧ ∃ v ∈ s.rows, describes c row.goal v ∧
        ∃ x : Binding, x.ref = row.goal.statement ∧ x.raw = v.statement ∧ supplied get x ∧ matchesRef hash x := by
  obtain ⟨passed, _, es, loaded, selected⟩ :=
    (checkExact s get hash read level b c r raw w p plan d).mp ok
  obtain ⟨other, alsoLoaded, accepted⟩ :=
    (ObjectReader.checkExact get hash read level b c r raw w p plan d).mp passed
  cases Option.some.inj (loaded.symm.trans alsoLoaded)
  obtain ⟨identity, valid⟩ := (ObjectClosure.checkExact hash read level b c r raw w p es d).mp accepted
  have records := ((RecordIdentity.checkExact hash b c r raw w p d).mp identity).1
  obtain ⟨row, hr, target, claim, proof⟩ := namedCoverage b c r raw w p records t k ht hk
  obtain ⟨v, hv, desc, x, hx, ref, bytes⟩ := boundRow selected row hr
  exact ⟨row, hr, target, claim, proof, v, hv, desc, x, ref, bytes,
    (acquired get raw p plan es loaded).2.2.2 x hx, (declared valid.1 x hx).2⟩

end Admission.StatementBinding
