import TerminalKernel

open Lean

def main : IO Unit := do
  let text ← IO.FS.readFile "terminal-wire.json"
  let trials ← IO.ofExcept (Json.parse text >>= (fromJson? (α := TerminalWire.Trials)))
  let matrix := trials.programs.map fun p => trials.writers.map (TerminalWire.accepts p)
  let bytes := trials.probes.map fun probe =>
    trials.writers.map fun w => (TerminalWire.encode w probe).map (List.map Fin.val)
  let mut valid := #[]
  for raw in trials.packets do
    unless raw.all (· < 256) do throw (IO.userError "non-byte in terminal record")
    let restored := (TerminalWire.decode (raw.map TerminalWire.low)).bind ResultPatterns.restore
    valid := valid.push restored.isSome
  IO.println (toJson (matrix, bytes, valid)).compress
