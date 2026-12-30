import A6Codec
import ScalarCorpus

/- Compile both reviewed encodings independently. compareGrid also evaluates
   the linked F3 blocks, preserving overflow and underflow separately. -/
def main : IO Unit := do
  let plain ← IO.ofExcept (A5.readRows (← IO.FS.readFile "plain.json"))
  let early ← IO.ofExcept (A6.readRows (← IO.FS.readFile "early.json"))
  let some a := A5.compile [] plain | throw (IO.userError "bad expression profile")
  let some b := A6.compile [] early | throw (IO.userError "bad return profile")
  let grid ← IO.FS.readFile "paired-grid.json"
  let left ← IO.ofExcept (A5.compareGrid a grid)
  let right ← IO.ofExcept (A5.compareGrid (b.map A6.link) grid)
  unless left == right do throw (IO.userError "scalar profile disagreement")
  IO.print left
