import SpanReborrow
import Lean.Elab.Command
import Lean.Util.CollectAxioms

open Lean SharedViews SpanReborrow

run_cmd do
  for root in [``translate, ``contained, ``entered, ``SpanReborrow.denied, ``parentRead, ``childExact,
      ``validPush, ``validEnter, ``locked, ``early, ``validFinish, ``staysExpired, ``unresolved] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

private def base : Scope Nat 5 := ⟨initial 7 ⟨5, fun i => i.val⟩, []⟩
private def first := push base ⟨1,2,by decide⟩
private def both := push first ⟨2,1,by decide⟩

-- The third byte after the start exists in the owner but escapes the parent.
example : enter first 2 1 = none := rfl
example : (enter first 2 0).isSome = true := rfl
example : (enter first 1 1).map (fun s => SharedViews.read s.owner ⟨7,1⟩ 0) = some (some 2) := rfl
example : finish both ⟨7,0⟩ = none := rfl
example : finish both ⟨8,1⟩ = none := rfl
example : enter ⟨first.owner, [⟨8,0⟩]⟩ 0 0 = none := rfl
example : enter ⟨retire both.owner 1, both.path⟩ 0 0 = none := rfl

variable {n : Nat}
abbrev State (n : Nat) := Scope UInt8 n

private def attempt (s : State n) (allowed : Bool) (a b : Nat) : IO (Option Loan × State n) := do
  if !allowed then return (none,s)
  let some t := enter s a b | return (none,s)
  for prior in s.path do
    if (finish t prior).isSome then throw (IO.userError "early ancestor return")
  unless (update t.owner 0 249).isNone && (close t.owner).isNone do
    throw (IO.userError "owner exclusion")
  return (some (key s),t)

private def probe (out : ByteArray) (s : State n) (opt : Option Loan) (i : Nat) : IO ByteArray := do
  let some k := opt | return (out.push 0).push 0
  unless (resolve s.owner k).isSome do throw (IO.userError "lost ancestor")
  match SharedViews.read s.owner k i with
  | none => return (out.push 1).push 0
  | some x => return (out.push 2).push x

private def pop (s : State n) (opt : Option Loan) : IO (State n) := do
  let some k := opt | return s
  let some t := finish s k | throw (IO.userError "required return denied")
  if (resolve t.owner k).isSome || (finish t k).isSome then throw (IO.userError "expired loan")
  return t

private def trial (size a b c d e f i : Nat) (out : ByteArray) : IO ByteArray := do
  let start : State size := ⟨initial 7 ⟨size, fun j => UInt8.ofNat (3 + 19 * j.val)⟩, []⟩
  let (parent, one) ← attempt start true a b
  let (child, two) ← attempt one parent.isSome c d
  let (grand, three) ← attempt two child.isSome e f
  let out ← probe out three parent i
  let out ← probe out three child i
  let out ← probe out three grand i
  let back ← pop three grand
  let out ← probe out back child i
  let alone ← pop back child
  let (sibling, fresh) ← attempt alone parent.isSome c d
  for old in [child, grand] do
    if let some k := old then
      if (resolve fresh.owner k).isSome then throw (IO.userError "revived child")
  let out ← probe out fresh sibling i
  let restored ← pop fresh sibling
  let out ← probe out restored parent i
  let free ← pop restored parent
  let changed := update free.owner i 249
  let final := changed.getD free.owner
  unless (close final).isSome do throw (IO.userError "parent still live")
  let mut result := out.push (if changed.isSome then 1 else 0)
  for h : j in [:size] do
    result := result.push (final.data ⟨j,h.upper⟩)
  return result

def main : IO Unit := do
  let data ← IO.FS.readBinFile "subloans.bin"
  unless data.size % 8 == 0 do throw (IO.userError "short reborrow case")
  let mut out := ByteArray.empty
  for i in [:data.size:8] do
    let atIndex := fun j => data[i+j]!.toNat
    out ← trial (atIndex 0) (atIndex 1) (atIndex 2) (atIndex 3) (atIndex 4)
      (atIndex 5) (atIndex 6) (atIndex 7) out
  (← IO.getStdout).write out
