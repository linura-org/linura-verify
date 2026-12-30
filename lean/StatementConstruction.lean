import StatementBinding

/- J12 builds the J11 selection from the R0 request and the arithmetic
   contract. No row, field, root or direction comes from the producer. -/
namespace Admission.StatementConstruction
open Reference RecordBinding RequestBinding ObjectResolution ObjectClosure ObjectReader StatementBinding

structure Formula where
  positive : List Nat
  negative : List Nat
  samples : List (List Nat)
  deriving Lean.FromJson

private def triple (xs : List Nat) : Bool :=
  decide (xs.length = 3) && xs.all (fun n => decide (n < 256))

private def ordered (prev : List Nat) : List (List Nat) → Bool
  | [] => true
  | x :: xs => triple x && decide (prev < x.take 2) && ordered (x.take 2) xs

def validFormula (f : Formula) : Bool :=
  triple f.positive && triple f.negative && decide (0 < f.samples.length ∧ f.samples.length ≤ 16) &&
    ordered [] f.samples

private def numbers := arrayOf (digitsOf 3)
private def witnesses (f : Formula) :=
  ascii "{\"else\":" ++ numbers f.negative ++ ascii ",\"then\":" ++ numbers f.positive ++ [125]

private def spec (r : Request) := quoteName ("Fixtures." ++ r.entry)

def contractBytes (f : Formula) (r : Request) : Array Nat :=
  (ascii "{\"cases\":" ++ arrayOf numbers f.samples ++
    ascii ",\"profile\":\"arithmetic/v1\",\"spec\":" ++ spec r ++
    ascii ",\"witnesses\":" ++ witnesses f ++ ascii "}\n").toArray

def assumptions (k : String) : List String :=
  let shared := ["host", "kernel", "model"]
  if k = "B" then "frontend" :: shared ++ ["resources"] else shared

def premises (k : String) : List String :=
  if k = "B" then ["D", "T"] else if k = "D" then [] else
  if k = "F" then ["S", "T"] else ["D"]

private def field (k : String) : String :=
  if k = "B" then "mapping" else if k = "D" then "model.domain" else
  if k = "E" then "model.effectFree" else if k = "F" then "model.functional" else
  if k = "S" then "model.safe" else if k = "T" then "model.total" else ""

def statement (f : Formula) (r : Request) (digest : Bytes) (t k : String) : Array Nat :=
  (ascii "{\"assumptions\":" ++ arrayOf quoteName (assumptions k) ++
    (if k = "F" then ascii ",\"cases\":" ++ arrayOf numbers f.samples else []) ++
    ascii ",\"claim\":" ++ quoteName k ++
    (if k = "B" then ascii ",\"direction\":\"source-to-model\"" else []) ++
    ascii ",\"field\":" ++ quoteName (field k) ++
    (if k = "F" then ascii ",\"profile\":\"arithmetic/v1\"" else []) ++
    ascii ",\"request\":\"" ++ digest ++ ascii "\",\"requires\":" ++ arrayOf quoteName (premises k) ++
    ascii ",\"root\":" ++ quoteName ("Replay." ++ r.entry ++ "Bridge") ++
    (if k = "F" then ascii ",\"spec\":" ++ spec r else []) ++
    ascii ",\"target\":" ++ quoteName t ++
    (if k = "F" then ascii ",\"witnesses\":" ++ witnesses f else []) ++ ascii "}\n").toArray

def requestDigest (hash : RecordIdentity.Digest) (r : Request) :=
  hash (RecordIdentity.frame .request (requestBytes r))

def select (f : Formula) (hash : RecordIdentity.Digest) (r : Request) : Selection :=
  let digest := requestDigest hash r
  let keys := r.targets.flatMap fun t => (requiredClaims r).map fun k => (t.target, k)
  ⟨requestBytes r, keys.map fun (t, k) =>
    ⟨t, k, assumptions k, premises k, statement f r digest t k⟩⟩

def supported (f : Formula) (hash : RecordIdentity.Digest) (r : Request) : Prop :=
  r.profile = "R0" ∧ validRequest r = true ∧ validFormula f = true ∧ validDigest (requestDigest hash r)

instance (f : Formula) (hash : RecordIdentity.Digest) (r : Request) :
    Decidable (supported f hash r) := by
  unfold supported
  infer_instance

variable (f : Formula) (get : Reader) (hash : RecordIdentity.Digest) (read : Decoder)
  (level : Level) (b : Batch) (c : Context) (r : Request) (raw : Array Nat)
  (w : WireLinks) (p : Packet) (plan : List Item)

-- Compare contract bytes in the same snapshot. No second read or
-- assumption about the injectivity of the digest is needed.
def bound (es : List Entry) : Bool :=
  (es.map Entry.binding).any fun x =>
    decide (x.ref = r.contract) && same x.raw.toList (contractBytes f r).toList

def check : Option ContentRef :=
  if supported f hash r then
    match acquire get raw p plan with
    | none => none
    | some es => gate (checkSnapshot (select f hash r) hash read level b c r raw w p es)
        fun _ => bound f r es
  else none

theorem checkExact (d : ContentRef) :
    check f get hash read level b c r raw w p plan = some d ↔
      supported f hash r ∧ StatementBinding.check (select f hash r) get hash read level b c r raw w p plan = some d ∧
      ∃ es, acquire get raw p plan = some es ∧ bound f r es = true := by
  unfold check StatementBinding.check
  split
  · rename_i valid
    cases acquire get raw p plan with
    | none => exact ⟨fun h => (nomatch h), fun h => nomatch h.2.1⟩
    | some es =>
      dsimp only
      rw [gateExact]
      constructor
      · rintro ⟨ok, found⟩
        exact ⟨valid, ok, es, rfl, found⟩
      · rintro ⟨_, ok, _, eq, found⟩
        cases Option.some.inj eq
        exact ⟨ok, found⟩
  · rename_i bad
    exact ⟨fun h => (nomatch h), fun h => (bad h.1).elim⟩

theorem contractSupplied (d : ContentRef)
    (ok : check f get hash read level b c r raw w p plan = some d) :
    supplied get ⟨r.contract, contractBytes f r⟩ ∧ matchesRef hash ⟨r.contract, contractBytes f r⟩ := by
  obtain ⟨_, selected, es, loaded, found⟩ := (checkExact f get hash read level b c r raw w p plan d).mp ok
  have passed := ((StatementBinding.checkExact _ get hash read level b c r raw w p plan d).mp selected).1
  obtain ⟨_, loaded', accepted⟩ := (ObjectReader.checkExact get hash read level b c r raw w p plan d).mp passed
  cases Option.some.inj (loaded.symm.trans loaded')
  have valid := ((ObjectClosure.checkExact hash read level b c r raw w p es d).mp accepted).2
  obtain ⟨x, hx, hit⟩ := someMember found
  obtain ⟨ref, bytes⟩ := Bool.and_eq_true_iff.mp hit
  have eq : x = ⟨r.contract, contractBytes f r⟩ := by
    rw [← of_decide_eq_true ref, ← (arrayExact _ _).mp bytes]
  rw [← eq]
  exact ⟨(acquired get raw p plan es loaded).2.2.2 x hx, (declared valid.1 x hx).2⟩

-- A consumer cannot accept a selection against a stale or absent
-- contract, even if J11 could accept those exact same statements.
theorem withheld (missing : ¬ supplied get ⟨r.contract, contractBytes f r⟩) :
    check f get hash read level b c r raw w p plan = none := by
  cases h : check f get hash read level b c r raw w p plan with
  | none => rfl
  | some d => exact (missing (contractSupplied f get hash read level b c r raw w p plan d h).1).elim

theorem namedProjection (d : ContentRef)
    (ok : check f get hash read level b c r raw w p plan = some d)
    (t k : String) (ht : t ∈ r.targets.map Target.target) (hk : k ∈ requiredClaims r) :
    ∃ row ∈ b.rows, nameOf c row.goal.key.target = t ∧ nameOf c row.goal.key.claim = k ∧
      proved row = true ∧ row.goal.assumptions.map (nameOf c) = assumptions k ∧
      row.goal.deps.map (nameOf c) = premises k ∧
      ∃ x : Binding, x.ref = row.goal.statement ∧ x.raw = statement f r (requestDigest hash r) t k ∧
        supplied get x ∧ matchesRef hash x := by
  have passed := ((checkExact f get hash read level b c r raw w p plan d).mp ok).2.1
  obtain ⟨row, hr, target, claim, proof, v, hv, desc, x, ref, bytes, present⟩ :=
    namedStatement _ get hash read level b c r raw w p plan d passed t k ht hk
  unfold select at hv
  obtain ⟨⟨t', k'⟩, _, rfl⟩ := mapOut hv
  have targetEq : t' = t := desc.1.symm.trans target
  have claimEq : k' = k := desc.2.1.symm.trans claim
  cases targetEq
  cases claimEq
  exact ⟨row, hr, target, claim, proof, desc.2.2.1, desc.2.2.2, x, ref, bytes, present⟩

end Admission.StatementConstruction
