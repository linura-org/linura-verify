import Reference

/- J5 checks complete v1 records against a typed acceptance witness.
   Rebuild field boundaries from the rows. No supplied offsets, raw JSON
   fragments or searches for matching substrings enter the layout. -/
namespace Admission.RecordBinding
open Lean Reference

structure Context where
  names : Array String
  coverage : ContentRef
  audit : ContentRef
  deriving FromJson

structure Packet where
  graph : Array Nat
  bundle : Array Nat
  decision : Array Nat
  deriving FromJson, DecidableEq

private abbrev Bytes := List Nat

-- V1 identifiers never need string escapes. Check the entire symbol table
-- and the indices used below before interpolating a single name.
private def token (s : String) : Bool :=
  let xs := ascii s
  decide (0 < xs.length ∧ xs.length ≤ 64) && xs.all fun n =>
    decide ((48 ≤ n ∧ n ≤ 57) ∨ (65 ≤ n ∧ n ≤ 90) ∨ (97 ≤ n ∧ n ≤ 122) ∨ n = 45 ∨ n = 95)

private def safeCandidate (c : Candidate) : Bool :=
  decide (allowed "checker" c.checker ∧ allowed "origin" c.origin ∧ allowed "payload" c.payload)

private def safeRow (count : Nat) (r : Row) : Bool :=
  let g := r.goal
  decide (g.key.target < count ∧ g.key.claim < count ∧
    0 < g.assumptions.length ∧ g.assumptions.length ≤ 5 ∧ g.deps.length ≤ 5 ∧
    r.candidates.length ≤ 8 ∧ allowed "statement" g.statement) &&
    g.assumptions.all (fun i => decide (i < count)) &&
    g.deps.all (fun i => decide (i < count)) && r.candidates.all safeCandidate

def safe (b : Batch) (c : Context) : Bool :=
  -- At most 16 target names, six claim labels (including B) and five assumptions.
  decide (c.names.size ≤ 27 ∧ b.targets.length ≤ 16 ∧ b.rows.length ≤ 96 ∧
    allowed "coverage" c.coverage ∧ allowed "audit" c.audit) &&
    c.names.toList.all token && decide c.names.toList.Nodup &&
    b.rows.all (safeRow c.names.size)

private def quoteName (s : String) : Bytes := 34 :: (ascii s ++ [34])

private def arrayOf {α : Type} (f : α → Bytes) (xs : List α) : Bytes :=
  91 :: (((xs.map f).intersperse [44]).flatten ++ [93])

private def symbol (c : Context) (i : Nat) : Bytes := quoteName (c.names[i]?.getD "")

private def node (c : Context) (r : Row) : Bytes :=
  let g := r.goal
  ascii "{\"assumptions\":" ++ arrayOf (symbol c) g.assumptions ++
    ascii ",\"claim\":" ++ symbol c g.key.claim ++
    ascii ",\"requires\":" ++ arrayOf (symbol c) g.deps ++
    ascii ",\"statement\":" ++ encode g.statement ++
    ascii ",\"target\":" ++ symbol c g.key.target ++ [125]

private def candidate (v : Candidate) : Bytes :=
  ascii "{\"checker\":" ++ encode v.checker ++ ascii ",\"origin\":" ++ encode v.origin ++
    ascii ",\"payload\":" ++ encode v.payload ++ [125]

private def submission (c : Context) (r : Row) : Bytes :=
  ascii "{\"candidates\":" ++ arrayOf candidate r.candidates ++
    ascii ",\"claim\":" ++ symbol c r.goal.key.claim ++
    ascii ",\"target\":" ++ symbol c r.goal.key.target ++ [125]

-- Only typed acceptance reaches comparison. It entails aligned keys,
-- one CHECKED outcome per candidate, one distinct reason and no issues.
private def finding (c : Context) (r : Row) : Bytes :=
  ascii "{\"claim\":" ++ symbol c r.goal.key.claim ++
    ascii ",\"outcomes\":" ++ arrayOf (fun _ => ascii "\"CHECKED\"") r.candidates ++
    ascii ",\"reasons\":[\"CHECKED\"],\"target\":" ++ symbol c r.goal.key.target ++ [125]

def render (b : Batch) (c : Context) (w : WireLinks) : Packet :=
  let graph := ascii "{\"coverage\":" ++ encode c.coverage ++
    ascii ",\"kind\":\"graph\",\"nodes\":" ++ arrayOf (node c) b.rows ++
    ascii ",\"request\":" ++ w.graphRequest.toList ++ ascii ",\"revision\":1}\n"
  let bundle := ascii "{\"graph\":" ++ w.bundleGraph.toList ++
    ascii ",\"kind\":\"bundle\",\"request\":" ++ w.bundleRequest.toList ++
    ascii ",\"revision\":1,\"submissions\":" ++ arrayOf (submission c) b.rows ++ ascii "}\n"
  let decision := ascii "{\"audit\":" ++ encode c.audit ++
    ascii ",\"bundle\":" ++ w.bundle.toList ++
    ascii ",\"disposition\":\"ACCEPTED\",\"findings\":" ++ arrayOf (finding c) b.rows ++
    ascii ",\"graph\":" ++ w.graph.toList ++
    ascii ",\"issues\":[],\"kind\":\"decision\",\"request\":" ++ w.request.toList ++
    ascii ",\"revision\":1}\n"
  ⟨graph.toArray, bundle.toArray, decision.toArray⟩

def bounded (b : Batch) (p : Packet) : Prop :=
  p.graph.size = b.expected.graph.bytes ∧ p.bundle.size = b.expected.bundle.bytes ∧
  p.graph.size ≤ maxRecord ∧ p.bundle.size ≤ maxRecord ∧ p.decision.size ≤ maxRecord

instance (b : Batch) (p : Packet) : Decidable (bounded b p) := by
  unfold bounded
  infer_instance

def accepts (b : Batch) (c : Context) (w : WireLinks) (p : Packet) : Bool :=
  decide (bounded b p ∧ safe b c = true ∧ evaluateWire b w = .accepted ∧ p = render b c w)

-- State the result using only the consumer's references in the layout.
def expectedWire (r : Records) : WireLinks :=
  let req := (encode r.request).toArray
  let plan := (encode r.graph).toArray
  ⟨req, req, plan, req, plan, (encode r.bundle).toArray⟩

theorem fixedLayout (b : Batch) (c : Context) (w : WireLinks)
    (h : canonicalLinks w b.expected) :
    render b c w = render b c (expectedWire b.expected) := by
  obtain ⟨a, d, e, f, g, i⟩ := h
  simp only [render, expectedWire, Array.toList_toArray, a.2, d.2, e.2, f.2, g.2, i.2]

theorem acceptanceExact (b : Batch) (c : Context) (w : WireLinks) (p : Packet) :
    accepts b c w p = true ↔
      bounded b p ∧ safe b c = true ∧ evaluate b = .accepted ∧
      canonicalLinks w b.expected ∧ p = render b c (expectedWire b.expected) := by
  unfold accepts
  constructor
  · intro ok
    obtain ⟨bound, validNames, accepted, eq⟩ := of_decide_eq_true ok
    obtain ⟨typed, links⟩ := (wireExact b w).mp accepted
    exact ⟨bound, validNames, typed, links, eq.trans (fixedLayout b c w links)⟩
  · rintro ⟨bound, validNames, typed, links, eq⟩
    exact decide_eq_true ⟨bound, validNames, (wireExact b w).mpr ⟨typed, links⟩,
      eq.trans (fixedLayout b c w links).symm⟩

theorem uniquePacket (b : Batch) (c : Context) (u v : WireLinks) (p q : Packet)
    (hp : accepts b c u p = true) (hq : accepts b c v q = true) : p = q := by
  obtain ⟨_, _, _, _, left⟩ := (acceptanceExact b c u p).mp hp
  obtain ⟨_, _, _, _, right⟩ := (acceptanceExact b c v q).mp hq
  exact left.trans right.symm

end Admission.RecordBinding
