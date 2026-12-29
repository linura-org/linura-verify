import ObjectClosure

/- J10 obtains the bytes from the consumer. The plan contains references
   and proposed imports only. The reader returns a bounded prefix or fails. -/
namespace Admission.ObjectReader
open Reference RecordBinding RequestBinding RecordIdentity ObjectResolution ObjectClosure

structure Item where
  ref : ContentRef
  deps : List ContentRef

abbrev Reader := ContentRef → Nat → Option (Array Nat)

def declaredBytes (plan : List Item) := (plan.map fun i => i.ref.bytes).sum

def inventoryFits (metadata : Nat) (plan : List Item) : Prop :=
  fits plan.length metadata (declaredBytes plan) ∧
  plan.all (fun i => decide (externalRef i.ref)) = true ∧
  (plan.map fun i => identityKey i.ref).Nodup

instance (metadata : Nat) (plan : List Item) : Decidable (inventoryFits metadata plan) := by
  unfold inventoryFits
  infer_instance

-- A total alone cannot tell whether one record exceeds its own ceiling.
-- Reuse the J7 byte checks and derive the aggregate from the same arrays.
def ready (raw : Array Nat) (p : Packet) (plan : List Item) : Prop :=
  usable raw ∧ usable p.graph ∧ usable p.bundle ∧ usable p.decision ∧
  inventoryFits (recordBytes raw p) plan

instance (raw : Array Nat) (p : Packet) (plan : List Item) : Decidable (ready raw p plan) := by
  unfold ready
  infer_instance

-- One byte of lookahead distinguishes exact length from an oversized
-- object with a matching prefix. Stop on the first missing or bad length.
private def collect (get : Reader) : List Item → Option (List Entry)
  | [] => some []
  | i :: rest =>
    match get i.ref (i.ref.bytes + 1) with
    | none => none
    | some raw =>
      if raw.size = i.ref.bytes then
        match collect get rest with
        | none => none
        | some es => some (⟨⟨i.ref, raw⟩, i.deps⟩ :: es)
      else none

def acquire (get : Reader) (raw : Array Nat) (p : Packet) (plan : List Item) : Option (List Entry) :=
  if ready raw p plan then collect get plan else none

theorem refused (get : Reader) (raw : Array Nat) (p : Packet) (plan : List Item)
    (bad : ¬ ready raw p plan) : acquire get raw p plan = none := by
  unfold acquire
  rw [ite_eq_right bad]

def supplied (get : Reader) (x : Binding) : Prop :=
  get x.ref (x.ref.bytes + 1) = some x.raw ∧ x.raw.size = x.ref.bytes

private theorem collected (get : Reader) (plan : List Item) (es : List Entry)
    (ok : collect get plan = some es) :
    es.map (fun e => Item.mk e.binding.ref e.deps) = plan ∧
    (es.map fun e => e.binding.raw.size).sum = declaredBytes plan ∧
    ∀ x ∈ es.map Entry.binding, supplied get x := by
  induction plan generalizing es with
  | nil =>
    change some [] = some es at ok
    cases Option.some.inj ok
    exact ⟨rfl, rfl, fun _ h => nomatch h⟩
  | cons i rest ih =>
    rw [collect] at ok
    split at ok
    · contradiction
    · rename_i raw answer
      split at ok
      · rename_i size
        split at ok
        · contradiction
        · rename_i tail done
          cases Option.some.inj ok
          obtain ⟨items, bytes, all⟩ := ih tail done
          refine ⟨?_, ?_, ?_⟩
          · rw [List.map_cons, items]
          · unfold declaredBytes at bytes ⊢
            rw [List.map_cons, List.map_cons, List.sum_cons, List.sum_cons, bytes]
            exact congrArg (fun n => n + (rest.map fun j => j.ref.bytes).sum) size
          · intro x hx
            cases hx with
            | head => exact ⟨answer, size⟩
            | tail _ h => exact all _ h
      · contradiction

theorem acquired (get : Reader) (raw : Array Nat) (p : Packet) (plan : List Item)
    (es : List Entry) (ok : acquire get raw p plan = some es) :
    ready raw p plan ∧ es.map (fun e => Item.mk e.binding.ref e.deps) = plan ∧
    (es.map fun e => e.binding.raw.size).sum = declaredBytes plan ∧
    ∀ x ∈ es.map Entry.binding, supplied get x := by
  unfold acquire at ok
  split at ok
  · rename_i h
    exact ⟨h, collected get plan es ok⟩
  · contradiction

-- The returned snapshot itself fits, even if J9 later rejects its graph.
theorem acquiredBudget {get : Reader} {raw : Array Nat} {p : Packet} {plan : List Item}
    {es : List Entry} (ok : acquire get raw p plan = some es) :
    fits es.length (recordBytes raw p) (es.map fun e => e.binding.raw.size).sum := by
  obtain ⟨pre, order, bytes, _⟩ := acquired get raw p plan es ok
  have budget := pre.2.2.2.2.1
  rw [← order, List.length_map] at budget
  rw [bytes, ← order]
  exact budget

-- J9 checks all actual identities before interpreting any imports.
def check (get : Reader) (hash : Digest) (read : Decoder) (level : Level)
    (b : Batch) (c : Context) (r : Request) (raw : Array Nat) (w : WireLinks)
    (p : Packet) (plan : List Item) : Option ContentRef :=
  match acquire get raw p plan with
  | none => none
  | some es => ObjectClosure.check hash read level b c r raw w p es

theorem checkExact (get : Reader) (hash : Digest) (read : Decoder) (level : Level)
    (b : Batch) (c : Context) (r : Request) (raw : Array Nat) (w : WireLinks)
    (p : Packet) (plan : List Item) (d : ContentRef) :
    check get hash read level b c r raw w p plan = some d ↔
    ∃ es, acquire get raw p plan = some es ∧
      ObjectClosure.check hash read level b c r raw w p es = some d := by
  unfold check
  cases acquire get raw p plan with
  | none =>
    constructor
    · intro h
      contradiction
    · rintro ⟨_, h, _⟩
      contradiction
  | some es =>
    constructor
    · intro h
      exact ⟨es, rfl, h⟩
    · rintro ⟨_, h, result⟩
      cases Option.some.inj h
      exact result

theorem reachableBytes {get : Reader} {raw : Array Nat} {p : Packet} {plan : List Item} {es : List Entry}
    {hash : Digest} {read : Decoder} {level : Level} {roots : List ContentRef}
    (loaded : acquire get raw p plan = some es)
    (valid : closed hash read level roots (recordBytes raw p) es)
    (r : ContentRef) (path : Reached read (es.map Entry.binding) roots r) :
    ∃ x ∈ es.map Entry.binding, x.ref = r ∧ supplied get x ∧ matchesRef hash x := by
  obtain ⟨x, hx, eq, verified⟩ := (closureExact valid r).mp path
  exact ⟨x, hx, eq, (acquired get raw p plan es loaded).2.2.2 x hx, verified⟩

end Admission.ObjectReader
