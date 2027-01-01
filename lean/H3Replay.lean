import H3
import SourceBridge

open Lean ProofReplay H3

run_cmd do
  let data ← IO.FS.readFile "hint.json"
  let .ok hint := Json.parse data >>= (fromJson? (α := List Nat))
    | throwError "malformed H3 hint"
  unless (toJson hint).compress ++ "\n" == data do throwError "noncanonical H3 hint"
  let [code, 0, 255] := hint | throwError "changed H3 domain"
  let raw ← IO.FS.readBinFile "candidate.rs"
  let some source := String.fromUTF8? raw | throwError "invalid candidate"
  unless source.toUTF8 == raw do throwError "source changed on decoding"
  let goal := fun n => mkApp (mkConst n) (mkStrLit source)
  let (reason, inputs, axs) ← match code with
    | 2 | 0 => do
      let (name, witness, reason, inputs) := if code == 2 then
          (``overflow, ``upper, "overflow", [0, 0])
        else (``underflow, ``lower, "underflow", [255, 0])
      let used ← IO.ofExcept (← checkOne `Replay.guardFault (goal name) (mkConst witness))
      pure (reason, inputs, used)
    | 1 => do
      let packet ← IO.ofExcept (parsePacket (← IO.FS.readFile "proofs.json"))
      let proof ← IO.ofExcept (decode packet.terms[0]!)
      let used ← IO.ofExcept (← SourceReplay.composeProof `Replay.repair source (mkConst ``Sources.credit)
          (mkConst ``Fixtures.creditModel) (mkConst ``Fixtures.credit)
          (mkConst ``Fixtures.creditCases) proof (goal ``contract))
      -- Do not let the original witness migrate to the repaired spelling.
      let .error "kernel rejected proof" ← checkOne `Replay.stale (goal ``overflow) (mkConst ``upper)
        | throwError "stale H3 counterexample"
      pure ("checked", [], used)
    | _ => throwError "unknown guard"
  let report := Json.mkObj [("code", toJson code), ("reason", toJson reason), ("inputs", toJson inputs),
    ("axioms", toJson (axs.map Name.toString))]
  IO.FS.writeFile "inventory.json" report.compress
  IO.FS.writeFile "checked.json" data
