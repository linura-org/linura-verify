import ProofReplay

/- Run after positive replay, in a separate process. The deliberately
   disallowed theorem below must never be visible during real replay. -/
namespace ReplayTests
open Lean ProofReplay ProofData Elab Command

private theorem usesChoice : True := Classical.choice (show Nonempty True from ⟨True.intro⟩)
theorem indirect : True := usesChoice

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
  rejects (← check "M0" (encode (packet.terms.set! 2 packet.terms[0]!))) "Replay.refutation: kernel"
  rejects (← check "M0" (replaceFirst #[.app 0 0])) "Replay.credit: invalid reference"
  rejects (← check "M0" (replaceFirst #[.bound 0])) "Replay.credit: open proof"
  rejects (← check "M0" (replaceFirst #[.nat 0, .nat 1])) "Replay.credit: unused proof node"
  rejects (← check "M0" (replaceFirst #[.sort 17])) "Replay.credit: universe limit"
  rejects (decode #[]) "proof size"
  rejects (decode (Array.replicate 32769 (.nat 0))) "proof size"
  rejects (decode #[.bound 512]) "binder index"
  rejects (decode #[.const ``True (List.replicate 17 0)]) "universe arguments"
  rejects (decode #[.nat 0, .proj ``Prod 32768 0]) "projection index"
  let mut chain : Array Node := #[.nat 0]
  for i in [:511] do
    chain := chain.push (.app i 0)
  let .ok _ := decode chain | throwError "depth limit should be inclusive"
  rejects (decode (chain.push (.app 511 0))) "proof depth"
  rejects (← check "M0" (text ++ " ")) "unexpected encoding"
  rejects (← check "M0" (toJson {packet with format := "unknown"}).compress) "unexpected encoding"
  let goal := goals[0]!.2
  -- A valid proof under an impossible precondition cannot prove the full goal.
  let weaker := mkLambda `h .default (mkConst ``False)
    (mkApp2 (mkConst ``False.elim [.zero]) goal (mkBVar 0))
  let conditional := mkForall `h .default (mkConst ``False) goal
  let .ok _ ← checkOne `Replay.conditional conditional weaker | throwError "invalid control"
  rejects (← checkOne `Replay.unconditional goal weaker) "kernel rejected proof"
  let placeholder := mkApp2 (mkConst ``sorryAx [.zero]) goal (mkConst ``Bool.false)
  rejects (← checkOne `Replay.hole goal placeholder) "forbidden axiom sorryAx"
  rejects (← checkOne `Replay.indirect (mkConst ``True) (mkConst ``indirect))
    "forbidden axiom Classical.choice"
  -- Append a well-typed let to a real proof. Even an unused local
  -- dependency must pass the axiom audit after transport and decoding.
  let first := packet.terms[0]!
  let n := first.size
  let hidden : Array Node := #[.const ``True [], .const ``indirect [], .letE n (n + 1) (n - 1)]
  rejects (← check "M0" (replaceFirst (first ++ hidden))) "Replay.credit: forbidden axiom Classical.choice"
  let hole : Array Node := #[.const ``True [], .const ``sorryAx [0], .app (n + 1) n,
    .const ``Bool.false [], .app (n + 2) (n + 3), .letE n (n + 4) (n - 1)]
  rejects (← check "M0" (replaceFirst (first ++ hole))) "Replay.credit: forbidden axiom sorryAx"
  let .ok _ ← check "M0" text | throwError "valid replay failed after rejected packets"
  for (name, _) in goals do
    if (← getEnv).contains name then throwError "leaked declaration {name}"
  IO.println "Replay rejection cases passed."

end ReplayTests
