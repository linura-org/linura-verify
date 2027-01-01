import F6Use
import GatherNumerics

/- A fixed G2 source projection, composed through the existing guarded leaf
   calls. No assumption about the behavior of an unverified native program. -/
namespace F9
open M0 F6

def source : String := "fn mix(x: u8, right: u8) -> [u8; 3] {\n" ++
  "    let wrapped = x.wrapping_add(x).wrapping_add(right);\n" ++
  "    match x.checked_add(x) {\n" ++
  "        None => [1, 0, wrapped],\n" ++
  "        Some(twice) => match twice.checked_add(right) {\n" ++
  "            None => [2, 0, wrapped],\n" ++
  "            Some(result) => [0, result, wrapped],\n" ++
  "        },\n" ++
  "    }\n" ++
  "}\n"

structure Frame where
  approved : Use.Request
  request : Use.Request
  checked : Use.Observation
  current : Use.Observation
  cpu : CPU

def Frame.run (f : Frame) :=
  Use.simulate f.approved f.request f.checked f.current f.cpu

def Frame.valid (f : Frame) (image : Bytes) (x y : Byte) : Prop :=
  f.approved.image = image ∧ f.cpu.saved.dil = x ∧ f.cpu.saved.sil = y ∧
  Use.Stable f.approved f.request f.checked f.current f.cpu

/-- Each call site supplies its own prevalidated caller frame and snapshots. -/
abbrev Frames := Byte → Byte → Frame

def ready (frames : Frames) (image : Bytes) : Prop :=
  ∀ x y, (frames x y).valid image x y

def call (frames : Frames) (x y : Byte) : Option Outcome :=
  (frames x y).run.bind observe

def Contract (op : F1.Op) (image : Bytes) : Prop :=
  ∀ frames, ready frames image → ∀ x y,
    call frames x y = some (op.apply x y) ∧
    ∃ t, (frames x y).run = some t ∧ Preserved (frames x y).cpu t

theorem leaf {op : F1.Op} {parent image : Bytes} (cert : Certified op parent image) :
    Contract op image := by
  intro frames valid x y
  obtain ⟨eq, left, right, stable⟩ := valid x y
  obtain ⟨t, ran, result, kept⟩ := (Use.guarded op parent image cert _ _ _ _ _ eq).1 stable
  refine ⟨?_, t, ran, kept⟩
  rw [call, Frame.run, ran, Option.bind_some, result, left, right, transfer op cert.prior.binary]

theorem unavailable (f : Frame)
    (missing : ¬ Use.Stable f.approved f.request f.checked f.current f.cpu) :
    f.run = none := ite_eq_right missing

/-- Realizability witness for the symbolic frame premises. This supplies no
    evidence that a particular host has available memory. -/
def exampleFrames (image : Bytes) : Frames := fun x y =>
  let request : Use.Request := ⟨"example", "interpret", 16384, image⟩
  let snapshot : Use.Observation := ⟨"example", 1, 0, 0, 1, some 48⟩
  ⟨request, request, snapshot, snapshot, {sample x y with rip := 16400}⟩

theorem possible (image : Bytes) (short : image.length ≤ 32) :
    ready (exampleFrames image) image := by
  intro x y
  have room : 16 + image.length ≤ 48 := Nat.add_le_add_left short 16
  have fits : 16400 + image.length ≤ 2^64 :=
    Nat.le_trans (Nat.add_le_add_left short 16400) (by decide)
  refine ⟨rfl, rfl, rfl, rfl, rfl, Nat.le_refl _, Nat.le_refl _, ?_, ?_, rfl, (by decide : 4096 % 8 = 0), ?_, fits⟩
  · exact ⟨rfl, rfl, Nat.zero_lt_one, Nat.le_refl _, Nat.zero_lt_one, room⟩
  · exact ⟨rfl, rfl, Nat.zero_lt_one, Nat.le_refl _, Nat.zero_lt_one, room⟩
  · exact (by decide : 4096 + 8 < 2^64)

def wrapped (first second : Frames) (x y : Byte) : Option Byte :=
  (call first x x).bind fun result =>
    match result with
    | .error _ => none
    | .ok twice => (call second twice y).bind fun res => res.toOption

def checked (first second : Frames) (x y : Byte) : Option GatherNumerics.Checked :=
  (call first x x).bind fun result =>
    match result with
    | .error _ => some .doubleOverflow
    | .ok twice =>
      (call second twice y).map fun res =>
        match res with
        | .error _ => .sumOverflow
        | .ok total => .value total

def run (wa wb ca cb : Frames) (x y : Byte) : Option GatherNumerics.Reading :=
  (wrapped wa wb x y).bind fun low =>
    (checked ca cb x y).map fun high => ⟨high, low⟩

theorem wrapResult {image : Bytes} (proof : Contract .wrap image) {a b : Frames}
    (first : ready a image) (second : ready b image) (x y : Byte) :
    wrapped a b x y = some (GatherNumerics.wrap (GatherNumerics.wrap x x) y) := by
  rw [wrapped, (proof _ first x x).1, Option.bind_some]
  change (call b (F1.wrap x x) y).bind _ = _
  rw [(proof _ second _ _).1]
  rfl

theorem checkResult {image : Bytes} (proof : Contract .add image) {a b : Frames}
    (first : ready a image) (second : ready b image) (x y : Byte) :
    checked a b x y = some (GatherNumerics.checked x y) := by
  rw [checked, (proof _ first x x).1, Option.bind_some, F1.Op.apply, GatherNumerics.checked]
  cases checkedAdd x x with
  | error _ => rfl
  | ok twice =>
    change (call b twice y).map _ = _
    rw [(proof _ second _ _).1, F1.Op.apply]
    dsimp only
    cases checkedAdd twice y <;> rfl

/-- The guarded call result and the exact operand-dependent first fault are
    joint requirements. A withheld result never counts as arithmetic overflow. -/
structure Guarantee (text : String) (addParent wrapParent addImage wrapImage : Bytes) : Prop where
  spelling : text = source
  addChain : Certified .add addParent addImage
  wrapChain : Certified .wrap wrapParent wrapImage
  addABI : Contract .add addImage
  wrapABI : Contract .wrap wrapImage
  feasible : ∀ image : Bytes, image.length ≤ 32 → ready (exampleFrames image) image
  withheld : ∀ f : Frame, ¬ Use.Stable f.approved f.request f.checked f.current f.cpu → f.run = none
  computes : ∀ wa wb ca cb, ready wa wrapImage → ready wb wrapImage →
    ready ca addImage → ready cb addImage → ∀ x y,
    run wa wb ca cb x y = some (GatherNumerics.ideal x y)

theorem compose (addParent wrapParent addImage wrapImage : Bytes)
    (a : Certified .add addParent addImage) (w : Certified .wrap wrapParent wrapImage) :
    Guarantee source addParent wrapParent addImage wrapImage := by
  refine ⟨rfl, a, w, leaf a, leaf w, possible, unavailable, ?_⟩
  intro wa wb ca cb ha hb hc hd x y
  rw [run, wrapResult (leaf w) ha hb, Option.bind_some, checkResult (leaf a) hc hd,
      ← GatherNumerics.exactMix]
  rfl

end F9
