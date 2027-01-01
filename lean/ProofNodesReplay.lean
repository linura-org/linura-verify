import ProofNodes
import ProofReplay

open Lean ProofData ProofNodes ProofReplay Elab Command

private def expectGraph (t : ProofNodes.Term) (reason : Option String) : CommandElabM Unit := do
  unless ProofNodes.check t (parents t) == reason.isNone do
    throwError "unexpected proof graph coverage"
  let observed := match decode t with
    | .error msg => some msg
    | .ok _ => none
  unless observed == reason do throwError "unexpected proof decoder outcome"

run_cmd do
  let text ← IO.FS.readFile "proofs.json"
  let packet ← IO.ofExcept (parsePacket text)
  let mut report := #[]
  for (name, _) in goals, t in packet.terms do
    let links := parents t
    unless ProofNodes.check t links do throwError "incomplete proof {name}"
    -- Retain the real graph as a proper subgraph when there is room.
    let detached := if t.size < 32768 then t.push (.nat 0) else t.set! (t.size - 1) (.nat 0)
    expectGraph detached (some "unused proof node")
    let wrong := if links.isEmpty then links.push 0 else links.pop
    if ProofNodes.check t wrong then throwError "wrong witness size for {name}"
    report := report.push (Json.arr #[toJson name.toString, toJson (t.map children), toJson links])
  expectGraph #[] (some "proof size")
  expectGraph #[.nat 0] none
  expectGraph #[.app 0 0] (some "invalid reference")
  expectGraph #[.app 1 1, .nat 0] (some "invalid reference")
  expectGraph #[.app 1 1, .app 0 0, .nat 1] (some "invalid reference")
  expectGraph #[.nat 0, .nat 1, .app 0 0] (some "unused proof node")
  let shared : ProofNodes.Term := #[.nat 0, .nat 1, .letE 0 1 0, .app 2 2]
  expectGraph shared none
  -- Graph shape alone cannot establish even typing.
  let allSlots : ProofNodes.Term := #[.sort 0, .bound 0, .lam 0 1, .forallE 0 2,
    .const ``True [], .proj ``Prod 99 4, .app 3 5, .letE 0 2 6]
  expectGraph allSlots none
  unless allSlots.map children == #[[], [], [0, 1], [0, 2], [], [4], [3, 5], [0, 2, 6]] do
    throwError "changed operand order"
  -- Parent 3 exists but never uses child 0.
  if ProofNodes.check shared #[3, 2, 3] then throwError "forged parent"
  let rendered := (toJson report).compress ++ "\n"
  if rendered.utf8ByteSize > 1048576 then throwError "oversized proof graph report"
  IO.FS.writeFile "checked.json" text
  IO.FS.writeFile "inventory.json" rendered
