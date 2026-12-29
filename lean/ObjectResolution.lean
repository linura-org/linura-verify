import RecordIdentity

/- J8 checks the direct external objects in a consumer's local snapshot.
   Payloads remain opaque. The inventory is scoped to one decision. -/
namespace Admission.ObjectResolution
open Reference RecordBinding RequestBinding RecordIdentity

structure Binding where
  ref : ContentRef
  raw : Array Nat

-- Keep repeated uses. A shared checker or statement needs only one binding.
def required (b : Batch) (c : Context) (r : Request) : List ContentRef :=
  [r.contract, r.model, r.policy, r.semantics, r.trust, c.coverage, c.audit] ++
    r.mapping.toList ++ r.source.toList ++ r.targets.map (fun t => t.configuration) ++
    b.rows.flatMap fun row => row.goal.statement ::
      row.candidates.flatMap fun v => [v.checker, v.origin, v.payload]

-- Exclude length from this key so conflicting declarations cannot coexist.
def identityKey (r : ContentRef) := (r.kind, r.revision, r.sha256)

def key (x : Binding) := identityKey x.ref

def fits (count metadata external : Nat) : Prop :=
  4 + count ≤ 4096 ∧ metadata + external ≤ 67108864

instance (count metadata external : Nat) : Decidable (fits count metadata external) := by
  unfold fits
  infer_instance

def recordBytes (raw : Array Nat) (p : Packet) :=
  raw.size + p.graph.size + p.bundle.size + p.decision.size

-- J5 and J6 enforce the field-specific roles. Recompute the v1 length
-- and digest from the supplied bytes, never from the claimed length.
def matchesRef (hash : Digest) (x : Binding) : Prop :=
  usableWithin maxObject x.raw ∧ x.ref.revision = 1 ∧ x.ref.bytes = x.raw.size ∧
  validDigest x.ref.sha256 ∧ x.ref.sha256 = hash (frameFor x.ref.kind x.raw)

instance (hash : Digest) (x : Binding) : Decidable (matchesRef hash x) := by
  unfold matchesRef
  infer_instance

def resolves (hash : Digest) (refs : List ContentRef) (metadata : Nat)
    (xs : List Binding) : Prop :=
  fits xs.length metadata (xs.map fun x => x.raw.size).sum ∧
  (xs.map key).Nodup ∧
  refs.all (fun ref => xs.any fun x => decide (x.ref = ref)) = true ∧
  xs.all (fun x => decide (x.ref ∈ refs ∧ matchesRef hash x)) = true

instance (hash : Digest) (refs : List ContentRef) (metadata : Nat) (xs : List Binding) :
    Decidable (resolves hash refs metadata xs) := by
  unfold resolves
  infer_instance

-- Defer the inventory check until the record identity is available.
def gate (result : Option ContentRef) (test : Unit → Bool) : Option ContentRef :=
  match result with
  | none => none
  | some d => if test () then some d else none

theorem gateExact (result : Option ContentRef) (test : Unit → Bool) (d : ContentRef) :
    gate result test = some d ↔ result = some d ∧ test () = true := by
  cases result with
  | none => exact ⟨fun e => (nomatch e), fun e => nomatch e.1⟩
  | some found =>
    change (if test () then some found else none) = some d ↔ _
    split
    · rename_i ok
      exact ⟨fun e => ⟨e, ok⟩, fun e => e.1⟩
    · rename_i bad
      exact ⟨fun e => (nomatch e), fun e => (bad e.2).elim⟩

def check (hash : Digest) (b : Batch) (c : Context) (r : Request)
    (raw : Array Nat) (w : WireLinks) (p : Packet) (xs : List Binding) : Option ContentRef :=
  gate (RecordIdentity.check hash b c r raw w p) fun _ =>
    decide (resolves hash (required b c r) (recordBytes raw p) xs)

theorem checkExact (hash : Digest) (b : Batch) (c : Context) (r : Request)
    (raw : Array Nat) (w : WireLinks) (p : Packet) (xs : List Binding) (d : ContentRef) :
    check hash b c r raw w p xs = some d ↔
      RecordIdentity.check hash b c r raw w p = some d ∧
      resolves hash (required b c r) (recordBytes raw p) xs := by
  unfold check
  rw [gateExact, decide_eq_true_iff]

theorem declared {hash : Digest} {refs : List ContentRef} {metadata : Nat} {xs : List Binding}
    (ok : resolves hash refs metadata xs) (x : Binding) (hx : x ∈ xs) :
    x.ref ∈ refs ∧ matchesRef hash x :=
  of_decide_eq_true (every ok.2.2.2 x hx)

theorem resolved {hash : Digest} {refs : List ContentRef} {metadata : Nat} {xs : List Binding}
    (ok : resolves hash refs metadata xs) (ref : ContentRef) (hr : ref ∈ refs) :
    ∃ x ∈ xs, x.ref = ref ∧ matchesRef hash x := by
  obtain ⟨x, hx, eq⟩ := someMember (every ok.2.2.1 ref hr)
  exact ⟨x, hx, of_decide_eq_true eq, (declared ok x hx).2⟩

-- Uniqueness holds within this snapshot even for a constant digest.
theorem uniqueBinding {xs : List Binding} (distinct : (xs.map key).Nodup) :
    ∀ a ∈ xs, ∀ b ∈ xs, key a = key b → a = b := by
  induction xs with
  | nil =>
    intro a ha
    cases ha
  | cons x xs ih =>
    change List.Pairwise (fun u v => u ≠ v) (key x :: xs.map key) at distinct
    cases distinct with
    | cons apart rest =>
      intro a ha b hb eq
      cases ha with
      | head =>
        cases hb with
        | head => rfl
        | tail _ h => exact (apart _ (mapIn (f := key) h) eq).elim
      | tail _ h =>
        cases hb with
        | head => exact (apart _ (mapIn (f := key) h) eq.symm).elim
        | tail _ k => exact ih rest _ h _ k eq

end Admission.ObjectResolution
