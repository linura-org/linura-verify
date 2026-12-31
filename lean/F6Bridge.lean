import F6

namespace F6
open M0

def parent (k : F1.Op) := F4.assemble (leaf k)

theorem fits (k : F1.Op) : F4.required (leaf k) ≤ 16 := by cases k <;> decide

theorem leafResult (k : F1.Op) (x y : Byte) : F1.run (leaf k) x y = k.apply x y := by
  change (do let s ← F1.put (d := 0) () (k.apply x y); pure s.1) = _
  cases k.apply x y <;> rfl

theorem transfer (k : F1.Op) {source : Bytes} (linked : F5.Exact source (parent k)) (x y : Byte) :
    F5.execute source x y = some (k.apply x y) := by
  rw [linked.execution]
  exact ((F4.preserves _ (fits k) x y _ []).mpr ⟨leafResult k x y, rfl⟩).1

def Results (source image : Bytes) : Prop :=
  ∀ s, Ready s image → ∃ t, execute image s = some t ∧
    observe t = F5.execute source s.saved.dil s.saved.sil

def Correct (source image : Bytes) : Prop :=
  ∀ s, Ready s image → ∃ t, execute image s = some t ∧
    observe t = F5.execute source s.saved.dil s.saved.sil ∧ Preserved s t

structure Linked (k : F1.Op) (source : Bytes) : Prop where
  lower : F4.lower (leaf k) = some (parent k)
  stack : F4.Preserves (leaf k) (parent k)
  binary : F5.Exact source (parent k)

theorem link (k : F1.Op) (source : Bytes) (prior : F5.encode (parent k) = some source) :
    Linked k source :=
  ⟨ite_eq_left (fits k), F4.preserves _ (fits k), F5.exactImage prior⟩

structure Certified (k : F1.Op) (source image : Bytes) : Prop where
  prior : Linked k source
  decoded : decode image = some (code k .clearScratch)
  behavior : Correct source image

theorem certify (k : F1.Op) (source image : Bytes)
    (prior : F5.encode (parent k) = some source)
    (binding : encode (code k .clearScratch) = image) : Certified k source image := by
  subst image
  have linked := link k source prior
  refine ⟨linked, roundtrip _, ?_⟩
  intro s _
  refine ⟨run s (code k .clearScratch), ?_, ?_, returns s k⟩
  · rw [execute, roundtrip]; rfl
  · rw [transfer k linked.binary, arithmetic]

def sample (x y : Byte) : CPU :=
  ⟨⟨x, y, 37, fun _ => 41, fun _ => 43, 8192⟩, 251, 253, 255, true, 4096, 1024⟩

/-- A valid same-length substitution preserves even the raw result and
    status for all inputs. It changes BL for a caller with nonzero BL. -/
theorem sameReply (s : CPU) (k : F1.Op) :
    (run s (code k .clearSaved)).al = (run s (code k .clearScratch)).al ∧
    (run s (code k .clearSaved)).dl = (run s (code k .clearScratch)).dl ∧
    observe (run s (code k .clearSaved)) = some (k.apply s.saved.dil s.saved.sil) := by
  refine ⟨?_, ?_, ?_⟩
  · cases k <;> rfl
  · cases k <;> rfl
  · have eq : observe (run s (code k .clearSaved)) = observe (run s (code k .clearScratch)) := by
      cases k <;> rfl
    exact eq.trans (arithmetic s k)

structure Counterexample (k : F1.Op) (source image : Bytes) : Prop where
  prior : Linked k source
  decoded : decode image = some (code k .clearSaved)
  replies : Results source image
  clobber : ∃ t, Ready (sample 6 2) image ∧ execute image (sample 6 2) = some t ∧
    observe t = F5.execute source 6 2 ∧ t.saved.bl ≠ (sample 6 2).saved.bl
  violation : ¬ Correct source image

theorem refute (k : F1.Op) (source image : Bytes)
    (prior : F5.encode (parent k) = some source)
    (binding : encode (code k .clearSaved) = image) : Counterexample k source image := by
  subst image
  have linked := link k source prior
  have actual (s : CPU) : execute (encode (code k .clearSaved)) s =
      some (run s (code k .clearSaved)) := by rw [execute, roundtrip]; rfl
  have result (s : CPU) : observe (run s (code k .clearSaved)) =
      F5.execute source s.saved.dil s.saved.sil :=
    (sameReply s k).2.2.trans (transfer k linked.binary _ _).symm
  let s := sample 6 2
  have ready : Ready s (encode (code k .clearSaved)) := by
    unfold Ready s; cases k <;> decide
  have changed : (run s (code k .clearSaved)).saved.bl ≠ s.saved.bl := by
    unfold s; cases k <;> decide
  refine ⟨linked, roundtrip _, fun t _ => ⟨_, actual t, result t⟩,
    ⟨_, ready, actual s, result s, changed⟩, ?_⟩
  intro ok
  obtain ⟨t, ran, _, kept⟩ := ok s ready
  rw [actual] at ran
  cases ran
  exact changed (congrArg Saved.bl kept.1)

end F6
