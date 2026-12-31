import MutableViews
import Lean.Elab.Command
import Lean.Util.CollectAxioms

open Lean SharedViews MutableViews

run_cmd do
  for root in [``distinct, ``compatible, ``borrowExact, ``issueSafe, ``borrowed, ``releaseSafe,
      ``commit, ``otherRead, ``initialSafe, ``preserved, ``MutableViews.invariant, ``noRevival, ``SharedViews.blocked] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

private def base : Owner Nat 4 := initial 7 ⟨4, fun i => i.val⟩
private def allBytes := issue base ⟨0,4,by decide⟩
private def inside := issue base ⟨2,0,by decide⟩

example : (borrow allBytes 2 0).isSome = true := rfl
example : (borrow inside 0 4).isSome = true := rfl
example : borrow allBytes 2 1 = none := rfl
example : update inside 0 5 = none := rfl
example : MutableViews.write inside ⟨7,0⟩ 0 5 = none := rfl
example : MutableViews.write allBytes ⟨8,0⟩ 0 5 = none := rfl
example : MutableViews.write (retire allBytes 0) ⟨7,0⟩ 0 5 = none := rfl

variable {n : Nat}
abbrev Data (n : Nat) := Owner UInt8 n

private def attempt (s : Data n) (a b : Nat) : Option Loan × Data n :=
  match borrow s a b with
  | none => (none,s)
  | some (k,t) => (some k,t)

private def probe (s : Data n) (opt : Option Loan) (i : Nat) (out : ByteArray) : IO ByteArray := do
  let some k := opt | return (out.push 0).push 0
  unless (resolve s k).isSome && (update s 0 1).isNone && (close s).isNone do
    throw (IO.userError "missing mutable exclusion")
  match SharedViews.read s k i with
  | none => return (out.push 1).push 0
  | some v => return (out.push 2).push v

private def put (s : Data n) (opt : Option Loan) (i : Nat) (v : UInt8) (out : ByteArray) :
    Data n × ByteArray :=
  match opt.bind (fun k => MutableViews.write s k i v) with
  | none => (s, out.push 0)
  | some t => (t, out.push 1)

private def finish (s : Data n) (opt : Option Loan) : IO (Data n) := do
  let some k := opt | return s
  let some t := release s k | throw (IO.userError "lost mutable lease")
  unless (release t k).isNone && (SharedViews.read t k 0).isNone &&
      (MutableViews.write t k 0 1).isNone do throw (IO.userError "stale mutable lease")
  return t

private def trial (size a b c d i order : Nat) (out : ByteArray) : IO ByteArray := do
  let start : Data size := initial 7 ⟨size, fun j => UInt8.ofNat (3 + 19*j.val)⟩
  let (first, one) := attempt start a b
  let (second, two) := attempt one c d
  let both := fun s out => do
    let out ← probe s first i out
    probe s second i out
  let out ← both two out
  let (left,out) := put two first i 201 out
  let out ← both left out
  let (right,out) := put left second i 202 out
  let out ← both right out
  let (leaving,survivor) := if order == 0 then (first,second) else (second,first)
  let after ← finish right leaving
  let out ← probe after survivor i out
  let free ← finish after survivor
  let mut result := out
  for h : j in [:size] do
    result := result.push (free.data ⟨j,h.upper⟩)
  let changed := update free i 249
  result := result.push (if changed.isSome then 1 else 0)
  let final := changed.getD free
  for h : j in [:size] do
    result := result.push (final.data ⟨j,h.upper⟩)
  let some dead := close final | throw (IO.userError "leaked lease")
  if (borrow dead 0 0).isSome then throw (IO.userError "reopened owner")
  return result

def main : IO Unit := do
  let data ← IO.FS.readBinFile "leases.bin"
  unless data.size % 7 == 0 do throw (IO.userError "partial lease case")
  let mut out := ByteArray.empty
  for i in [:data.size:7] do
    let field := fun j => data[i+j]!.toNat
    out ← trial (field 0) (field 1) (field 2) (field 3) (field 4) (field 5) (field 6) out
  (← IO.getStdout).write out
