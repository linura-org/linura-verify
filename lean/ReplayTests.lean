import ProofReplay

/- Run after positive replay, in a separate process. The deliberately
   disallowed theorem below must never be visible during real replay. -/
namespace ReplayTests
open Lean ProofReplay ProofData Elab Command

private theorem usesChoice : True := Classical.choice (show Nonempty True from ⟨True.intro⟩)
private theorem indirect : True := usesChoice

private def rejects {α : Type} (result : Except String α) (reason : String) :
    CommandElabM Unit := do
  match result with
  | .ok _ => throwError "unexpected success, expected {reason}"
  | .error msg => unless msg.startsWith reason do throwError "expected {reason}, got {msg}"

run_cmd do
  let text ← IO.FS.readFile "proofs.json"
  let packet : Packet ← IO.ofExcept (Json.parse text >>= fromJson?)
  let encode (ts : Array (Array Node)) := (toJson {packet with terms := ts}).compress
  let drop := packet.terms.pop
  rejects (← check "R0" text) "unsupported scope"
  rejects (← check "M0" "all tests passed") "malformed packet"
  rejects (← check "M0" (encode drop)) "wrong root count"
  rejects (← check "M0" (encode (packet.terms.push #[]))) "wrong root count"
  let replaceFirst (term : Array Node) := encode (packet.terms.set! 0 term)
  rejects (← check "M0" (replaceFirst packet.terms[1]!)) "Replay.credit: kernel"
  rejects (← check "M0" (replaceFirst #[.app 0 0])) "invalid proof graph"
  rejects (← check "M0" (replaceFirst #[.bound 0])) "invalid proof graph"
  let goal := goals[0]!.2
  let placeholder := mkApp2 (mkConst ``sorryAx [.zero]) goal (mkConst ``Bool.false)
  rejects (← checkOne `Replay.hole goal placeholder) "forbidden axiom sorryAx"
  rejects (← checkOne `Replay.indirect (mkConst ``True) (mkConst ``indirect))
    "forbidden axiom Classical.choice"
  IO.println "Replay rejection cases passed."

end ReplayTests
