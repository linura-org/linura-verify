import D3

namespace D3.Tests
open A6

private def one : A5.Value 2 := ⟨1, by decide⟩
private def bump : Function :=
  ⟨"bump", [2], 2, .bind (F3.binary .add (F3.read .here) (F3.literal one))
    (.done (F3.read .here))⟩

private def call {ctx} (x : F3.Scalar ctx 2) : F3.Scalar ctx 2 :=
  F3.invoke 0 (link bump).entry (F3.pair x F3.empty)

-- Returning the input skips two calls, including both possible overflows.
private def guarded : Function :=
  let x : F3.Scalar [1, 2] 2 := F3.read (.next .here)
  ⟨"guarded", [1, 2], 2, .early (F3.read .here) x (.done (call (call x)))⟩

private def observed (skip : Bool) (x : Fin 256) :=
  let env : A5.Frame [1, 2] :=
    (⟨if skip then 1 else 0, by cases skip <;> decide⟩, ⟨x.val, by
      exact ⟨Int.natCast_nonneg _, Int.ofNat_le.mpr (Nat.le_of_lt_succ x.isLt)⟩⟩, ())
  let target := (link guarded).entry.target
  let work := D1.meter .work target env ()
  let frames := D1.meter .frames target env ()
  let depth := (D2.trace .operands target env ()).1.foldl max 0
  let live := (D2.trace .frames target env ()).1.foldl max 0
  (result work.2, ((work.1, frames.1), (depth, live)))

example : limits guarded = ((19, 6), (2, 6)) := rfl
example : observed true 255 = (.ok ⟨255, by decide⟩, ((3, 0), (1, 3))) := rfl
example : observed false 0 = (.ok ⟨2, by decide⟩, ((19, 6), (2, 6))) := rfl
example : observed false 255 = (.error .overflow, ((9, 2), (2, 5))) := rfl
example : observed false 254 = (.error .overflow, ((17, 5), (2, 6))) := rfl

-- A subtraction fault in the guard preempts an overflowing return.
private def failed : Flow [] 2 :=
  let zero := F3.literal (ctx := []) (t := 2) ⟨0, by decide⟩
  let under := F3.binary .sub zero (F3.literal one)
  let over := F3.binary .add (F3.literal ⟨255, by decide⟩) (F3.literal one)
  .early (F3.binary .gt under zero) over (.done (call zero))

example : D1.meter .work (code failed) () () = (3, .error .underflow) := rfl
example : (D2.trace .frames (code failed) () ()).1.foldl max 0 = 1 := rfl

-- The two source forms compile to the same image and resource table.
private def clamp : Program :=
  [("clamp", [2,2,2], [(12, [[1,0],[1,1],[4]], [[1,1]])], [[1,0]])]
private def conditional : Program :=
  [("clamp", [2,2,2], [], [[1,0],[1,1],[4],[1,1],[1,0],[5]])]
private def reversed : Program :=
  [("clamp", [2,2,2], [(12, [[1,1],[1,0],[4]], [[1,1]])], [[1,0]])]

private def expected (x y : Nat) : A5.Program × Table :=
  ([("clamp", [2,2,2], [[1,x],[1,y],[4],[5],[1,1],[8],[1,0],[9],[12]])], [((5, 0), (2, 3))])

example : artifacts clamp = expected 0 1 := rfl
example : artifacts conditional = expected 0 1 := rfl
example : artifacts reversed = expected 1 0 := rfl

end D3.Tests
