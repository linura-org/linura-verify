import A5Codec

namespace A5
open Lean

def frames : (ts : List Nat) → List (List Int) → Except String (List (Frame ts))
  | [], [] => .ok [()]
  | t :: ts, axis :: rest => do
    let tail ← frames ts rest
    if axis.isEmpty || axis.length * tail.length > 131072 then throw "invalid A5 grid"
    let mut out : Array (Frame (t :: ts)) := #[]
    for n in axis do
      let .ok value := checked t n | throw "case outside parameter type"
      for other in tail do out := out.push (value, other)
    return out.toList
  | _, _ => .error "wrong case arity"

def outcome {t} : Result t → String
  | .ok v => toString v.val
  | .error .overflow => "overflow"
  | .error .underflow => "underflow"

def corpus (data grids : String) : Except String (String × String) := do
  let rows ← readRows data
  let some fs := compile [] rows | throw "bad A5 code"
  let cases ← Json.parse grids >>= (fromJson? (α := List (List (List Int))))
  if fs.length != cases.length then throw "missing A5 cases"
  let mut out := ""
  for f in fs, axes in cases do
    for args in ← frames f.args axes do
      let value := outcome (f.run args)
      if outcome (F3.run f.entry.target args) != value then throw "F3 execution mismatch"
      out := out ++ value ++ "\n"
  return (out, encodeImage (fs.map F3.exportRow))

end A5

def main : IO Unit := do
  let data ← IO.FS.readFile "expected.json"
  let (values, image) ← IO.ofExcept (A5.corpus data (← IO.FS.readFile "grids.json"))
  IO.FS.writeFile "scalar.f3" image
  IO.print values
