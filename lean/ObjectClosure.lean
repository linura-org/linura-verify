import ObjectResolution

/- J9 checks a finite dependency certificate against a consumer decoder.
   The decoder sees the kind and original bytes only. A missing decoder
   answer differs from a successful decode with no dependencies. -/
namespace Admission.ObjectClosure
open Reference RecordBinding RequestBinding RecordIdentity ObjectResolution

abbrev Decoder := String → Array Nat → Option (List ContentRef)
abbrev Level := ContentRef → Nat

structure Entry where
  binding : Binding
  deps : List ContentRef

def expanded (roots : List ContentRef) (es : List Entry) :=
  roots ++ es.flatMap Entry.deps

-- V1 payloads have two possible kinds. Metadata is already accounted for
-- separately and cannot re-enter the graph as a new external object.
def externalRef (r : ContentRef) : Prop :=
  (allowed r.kind r ∨ allowed "payload" r) ∧
  r.kind ≠ "request" ∧ r.kind ≠ "graph" ∧ r.kind ≠ "bundle"

instance (r : ContentRef) : Decidable (externalRef r) := by
  unfold externalRef
  infer_instance

def valid (read : Decoder) (level : Level) (e : Entry) : Prop :=
  externalRef e.binding.ref ∧
  read e.binding.ref.kind e.binding.raw = some e.deps ∧
  e.deps.all (fun child => decide (level e.binding.ref < level child)) = true

instance (read : Decoder) (level : Level) (e : Entry) : Decidable (valid read level e) := by
  unfold valid
  infer_instance

def closed (hash : Digest) (read : Decoder) (level : Level) (roots : List ContentRef)
    (metadata : Nat) (es : List Entry) : Prop :=
  resolves hash (expanded roots es) metadata (es.map Entry.binding) ∧
  es.all (fun e => decide (valid read level e)) = true

def check (hash : Digest) (read : Decoder) (level : Level) (b : Batch) (c : Context)
    (r : Request) (raw : Array Nat) (w : WireLinks) (p : Packet) (es : List Entry) :
    Option ContentRef :=
  gate (RecordIdentity.check hash b c r raw w p) fun _ =>
    decide (resolves hash (expanded (required b c r) es) (recordBytes raw p)
      (es.map Entry.binding)) && es.all (fun e => decide (valid read level e))

theorem checkExact (hash : Digest) (read : Decoder) (level : Level) (b : Batch) (c : Context)
    (r : Request) (raw : Array Nat) (w : WireLinks) (p : Packet) (es : List Entry) (d : ContentRef) :
    check hash read level b c r raw w p es = some d ↔
      RecordIdentity.check hash b c r raw w p = some d ∧
      closed hash read level (required b c r) (recordBytes raw p) es := by
  unfold check closed
  rw [gateExact, Bool.and_eq_true_iff, decide_eq_true_iff]

-- Define edges independently of the proposed dependency lists and levels.
def Edge (read : Decoder) (xs : List Binding) (parent child : ContentRef) : Prop :=
  ∃ x ∈ xs, x.ref = parent ∧ ∃ deps, read parent.kind x.raw = some deps ∧ child ∈ deps

inductive Reached (read : Decoder) (xs : List Binding) (roots : List ContentRef) :
    ContentRef → Prop where
  | root {r} : r ∈ roots → Reached read xs roots r
  | step {r s} : Reached read xs roots r → Edge read xs r s → Reached read xs roots s

variable {hash : Digest} {read : Decoder} {level : Level} {roots : List ContentRef}
  {metadata : Nat} {es : List Entry}

theorem decoded (ok : closed hash read level roots metadata es) (e : Entry) (he : e ∈ es) :
    read e.binding.ref.kind e.binding.raw = some e.deps ∧
    e.deps.all (fun child => decide (level e.binding.ref < level child)) = true := by
  have h : valid read level e := of_decide_eq_true (every ok.2 e he)
  exact h.2

-- The library proof of mem_flatMap depends on function extensionality.
-- Decompose membership by induction within the admission axiom policy.
private theorem splitAppend {r : ContentRef} {xs ys : List ContentRef}
    (h : r ∈ xs ++ ys) : r ∈ xs ∨ r ∈ ys := by
  induction xs with
  | nil => exact .inr h
  | cons x xs ih =>
    change r ∈ x :: (xs ++ ys) at h
    cases h with
    | head => exact .inl (List.Mem.head _)
    | tail _ rest =>
      rcases ih rest with left | right
      · exact .inl (List.Mem.tail _ left)
      · exact .inr right

private theorem memberDeps {r : ContentRef} {items : List Entry} :
    r ∈ items.flatMap Entry.deps ↔ ∃ e ∈ items, r ∈ e.deps := by
  induction items with
  | nil =>
    constructor
    · intro h
      cases h
    · rintro ⟨_, h, _⟩
      cases h
  | cons e items ih =>
    change r ∈ e.deps ++ items.flatMap Entry.deps ↔ _
    constructor
    · intro h
      rcases splitAppend h with first | rest
      · exact ⟨e, List.Mem.head _, first⟩
      · obtain ⟨a, ha, child⟩ := ih.mp rest
        exact ⟨a, List.Mem.tail _ ha, child⟩
    · rintro ⟨a, ha, child⟩
      cases ha with
      | head => exact List.mem_append_left _ child
      | tail _ rest => exact List.mem_append_right _ (ih.mpr ⟨a, rest, child⟩)

theorem edgeFacts (ok : closed hash read level roots metadata es) {r s : ContentRef}
    (edge : Edge read (es.map Entry.binding) r s) :
    level r < level s ∧ s ∈ expanded roots es := by
  obtain ⟨x, hx, rfl, deps, answer, child⟩ := edge
  obtain ⟨e, he, rfl⟩ := mapOut hx
  obtain ⟨eq, lt⟩ := decoded ok e he
  have same := Option.some.inj (answer.symm.trans eq)
  rw [same] at child
  exact ⟨of_decide_eq_true (every lt s child),
    List.mem_append_right _ (memberDeps.mpr ⟨e, he, child⟩)⟩

-- Follow incoming edges to a root by induction on the level. A disconnected
-- component cannot justify itself by supplying its own list of references.
private theorem fromRoot (ok : closed hash read level roots metadata es) (n : Nat) :
    ∀ r ∈ expanded roots es, level r < n → Reached read (es.map Entry.binding) roots r := by
  induction n with
  | zero =>
    intro r _ lt
    exact (Nat.not_lt_zero _ lt).elim
  | succ n ih =>
    intro r hr lt
    rcases splitAppend (xs := roots) (ys := es.flatMap Entry.deps) hr with root | more
    · exact .root root
    · obtain ⟨e, he, child⟩ := memberDeps.mp more
      have edge : Edge read (es.map Entry.binding) e.binding.ref r :=
        ⟨e.binding, mapIn he, rfl, e.deps, (decoded ok e he).1, child⟩
      have parent := (declared ok.1 e.binding (mapIn he)).1
      have lower := Nat.lt_of_lt_of_le (edgeFacts ok edge).1 (Nat.le_of_lt_succ lt)
      exact .step (ih _ parent lower) edge

theorem closureExact (ok : closed hash read level roots metadata es) (r : ContentRef) :
    Reached read (es.map Entry.binding) roots r ↔
    ∃ x ∈ es.map Entry.binding, x.ref = r ∧ matchesRef hash x := by
  constructor
  · intro path
    apply resolved ok.1
    cases path with
    | root hr => exact List.mem_append_left _ hr
    | step _ edge => exact (edgeFacts ok edge).2
  · rintro ⟨x, hx, rfl, _⟩
    exact fromRoot ok _ _ (declared ok.1 x hx).1 (Nat.lt_succ_self _)

inductive Chain (read : Decoder) (xs : List Binding) : ContentRef → ContentRef → Prop where
  | one {r s} : Edge read xs r s → Chain read xs r s
  | next {r s t} : Edge read xs r s → Chain read xs s t → Chain read xs r t

theorem increasing (ok : closed hash read level roots metadata es) {r s : ContentRef}
    (path : Chain read (es.map Entry.binding) r s) : level r < level s := by
  induction path with
  | one edge => exact (edgeFacts ok edge).1
  | next edge _ ih => exact Nat.lt_trans (edgeFacts ok edge).1 ih

theorem acyclic (ok : closed hash read level roots metadata es) (r : ContentRef) :
    ¬ Chain read (es.map Entry.binding) r r :=
  fun loop => Nat.lt_irrefl _ (increasing ok loop)

end Admission.ObjectClosure
