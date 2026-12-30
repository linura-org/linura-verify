import SharedViews
import Lean

open SharedViews SliceBounds

private def base : Owner Nat 3 := initial 7 ⟨3, fun i => i.val + 1⟩
private def first := issue base ⟨0, 2, by decide⟩
private def both := issue first ⟨1, 2, by decide⟩

example : acquire base 3 1 = none := rfl
example : read first ⟨7, 0⟩ 2 = none := rfl
example : read both ⟨8, 1⟩ 0 = none := rfl
example : read both ⟨7, 0⟩ 1 = some 2 := rfl
example : read both ⟨7, 1⟩ 0 = some 2 := rfl
example : update (retire both 0) 0 42 = none := rfl
example : close (retire both 1) = none := rfl
example : release (retire both 0) ⟨7, 0⟩ = none := rfl
example : read (issue (retire both 0) ⟨2, 1, by decide⟩) ⟨7, 0⟩ 0 = none := rfl
example : read (issue (retire both 0) ⟨2, 1, by decide⟩) ⟨7, 2⟩ 0 = some 3 := rfl

run_cmd do
  for root in [``exactRead, ``foreignOwner, ``acquired, ``denied, ``aliasStable, ``returned,
      ``blocked, ``outside, ``writable, ``canClose, ``closed, ``noReuse, ``cannotUseAgain] do
    for ax in (← Lean.collectAxioms root) do
      if ax != ``propext then throwError "disallowed axiom {ax} in {root}"

variable {n : Nat}
abbrev Data (n : Nat) := Owner UInt8 n

private def beginLoan (s : Data n) (start count : Nat) : Option Loan × Data n :=
  match acquire s start count with
  | none => (none, s)
  | some (k, t) => (some k, t)

private def finish (s : Data n) (k : Option Loan) : IO (Data n) := do
  let some key := k | return s
  let some t := release s key | throw (IO.userError "lost live loan")
  unless (release t key).isNone && (read t key 0).isNone do throw (IO.userError "stale loan")
  return t

private def probe (s : Data n) (k : Option Loan) (i : Nat) (out : ByteArray) : IO ByteArray := do
  let some key := k | return (out.push 0).push 0
  unless (resolve s key).isSome && (update s i 249).isNone && (close s).isNone do
    throw (IO.userError "missing shared exclusion")
  match read s key i with
  | none => return (out.push 1).push 0
  | some byte => return (out.push 2).push byte

private def trial (size a b c d i order : Nat) (out : ByteArray) : IO ByteArray := do
  let start : Data size := initial 7 ⟨size, fun j => UInt8.ofNat (3 + 19 * j.val)⟩
  let (left, one) := beginLoan start a b
  let (right, two) := beginLoan one c d
  let out ← probe two left i out
  let out ← probe two right i out
  let (leaving, survivor) := if order == 0 then (left, right) else (right, left)
  let next ← finish two leaving
  let out ← probe next survivor i out
  let free ← finish next survivor
  let updated := update free i 249
  let current := updated.getD free
  let mut output := out.push (if updated.isSome then 1 else 0)
  for h : j in [:size] do
    output := output.push (current.data ⟨j, h.upper⟩)
  let (fresh, changed) := beginLoan current a b
  for old in [left, right] do
    if let some key := old then
      if (resolve changed key).isSome then throw (IO.userError "reused loan")
  output ← probe changed fresh i output
  let last ← finish changed fresh
  let some dead := close last | throw (IO.userError "drop failed")
  if (acquire dead 0 0).isSome || (close dead).isSome then throw (IO.userError "owner revived")
  return output

def main : IO Unit := do
  let inputs ← IO.FS.readBinFile "views.bin"
  unless inputs.size % 7 == 0 do throw (IO.userError "incomplete trial")
  let mut out := ByteArray.empty
  for i in [:inputs.size:7] do
    let field := fun j => inputs[i+j]!.toNat
    out ← trial (field 0) (field 1) (field 2) (field 3) (field 4) (field 5) (field 6) out
  (← IO.getStdout).write out
