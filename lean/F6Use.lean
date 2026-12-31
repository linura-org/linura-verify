import F6Bridge

/- Model one atomic use of a relocated leaf. The consumer supplies the scope,
   clock and contiguous window at the load base. The window includes the
   16-byte vector and padding before the entry. No native dispatch. -/
namespace F6.Use

structure Request where
  scope : String
  action : String
  base : Nat
  image : Bytes
  deriving DecidableEq

structure Observation where
  scope : String
  epoch : Nat
  issued : Nat
  now : Nat
  expires : Nat
  available : Option Nat

def Live (r : Request) (o : Observation) : Prop :=
  r.action = "interpret" ∧ r.scope = o.scope ∧ 0 < o.epoch ∧
  o.issued ≤ o.now ∧ o.now < o.expires ∧ 16 + r.image.length ≤ o.available.getD 0

instance (r : Request) (o : Observation) : Decidable (Live r o) := by
  unfold Live
  infer_instance

def Stable (a r : Request) (b c : Observation) (s : CPU) : Prop :=
  a = r ∧ b.epoch = c.epoch ∧ b.now ≤ c.now ∧ b.issued ≤ c.issued ∧
  Live a b ∧ Live r c ∧ s.rip = r.base + 16 ∧ Ready s r.image

instance (a r : Request) (b c : Observation) (s : CPU) : Decidable (Stable a r b c s) := by
  unfold Stable Ready
  infer_instance

def simulate (a r : Request) (b c : Observation) (s : CPU) : Option CPU :=
  if Stable a r b c s then execute r.image s else none

/-- Only the reviewed leaf at its relocated PC can be used. For each
    such leaf the guard is both necessary and sufficient for a result. -/
def Guarantee (source image : Bytes) : Prop :=
  ∀ (a r : Request) (b c : Observation) (s : CPU), a.image = image →
    (Stable a r b c s → ∃ t, simulate a r b c s = some t ∧
      observe t = F5.execute source s.saved.dil s.saved.sil ∧ Preserved s t) ∧
    (¬ Stable a r b c s → simulate a r b c s = none)

theorem guarded (k : F1.Op) (source image : Bytes) (cert : Certified k source image) :
    Guarantee source image := by
  intro a r b c s exactImage
  constructor
  · intro valid
    have same : r.image = image := valid.1 ▸ exactImage
    have ready := valid.2.2.2.2.2.2.2
    rw [same] at ready
    obtain ⟨t, ran, result, kept⟩ := cert.behavior s ready
    exact ⟨t, by rw [simulate, ite_eq_left valid, same, ran], result, kept⟩
  · intro denied
    exact ite_eq_right denied

end F6.Use
