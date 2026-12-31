import A6Codec
import ScalarCorpus

/- Record the actual parameter values and both observations for each linked
   call. The external comparator checks each column against the frozen grid. -/
private def inputs : (ts : List Nat) → A5.Frame ts → String
  | [], _ => ""
  | _ :: ts, (v, tail) => " " ++ toString v.val ++ inputs ts tail

private def traceGrid (label : String) (fs : List A5.Function) (grid : String) : Except String (Array String) := do
  let cases ← Lean.Json.parse grid >>= (Lean.fromJson? (α := List (List (List Int))))
  if fs.length != cases.length then throw "missing paired cases"
  let mut out := #[]
  for f in fs, axes in cases do
    for args in ← A5.frames f.args axes do
      let source := A5.outcome (f.run args)
      let target := A5.outcome (F3.run f.entry.target args)
      let row := f.name ++ inputs f.args args ++ " " ++ source ++ " " ++ target
      if source != target then throw s!"{label} F3 divergence at {out.size}: {row}"
      out := out.push row
  return out

def main : IO Unit := do
  let plain ← IO.ofExcept (A5.readRows (← IO.FS.readFile "plain.json"))
  let early ← IO.ofExcept (A6.readRows (← IO.FS.readFile "early.json"))
  let some a := A5.compile [] plain | throw (IO.userError "bad expression profile")
  let some b := A6.compile [] early | throw (IO.userError "bad return profile")
  let grid ← IO.FS.readFile "paired-grid.json"
  let left ← IO.ofExcept (traceGrid "plain" a grid)
  let right ← IO.ofExcept (traceGrid "early" (b.map A6.link) grid)
  unless left.size == right.size do throw (IO.userError "incomplete scalar trace")
  for x in left, y in right, i in [0:left.size] do
    unless x == y do throw (IO.userError s!"profile divergence at {i}: {x} vs {y}")
  for row in left do IO.println ("plain " ++ row)
  for row in right do IO.println ("early " ++ row)
