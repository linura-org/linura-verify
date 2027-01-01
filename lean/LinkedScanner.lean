import LinkedKernel

open Lean

def main : IO Unit := do
  let data ← IO.FS.readFile "links.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := LinkedScanner.Trials)))
  let matrix := trials.providers.map fun provider =>
    trials.callers.map fun caller => LinkedScanner.accepts ⟨provider, caller⟩
  IO.println (toJson matrix).compress
