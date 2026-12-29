import A2Bridge

namespace A2
open Lean Elab Command

/- The proof packet contains one model term. Only the consumer selects
    the implementation, interface revision and ordered caller roots. -/
run_cmd do
  let request ← IO.ofExcept (Json.parse (← IO.FS.readFile "selection.json"))
  let provider ← IO.ofExcept (request.getObjVal? "provider" >>= Json.getStr?)
  let revision ← IO.ofExcept (request.getObjVal? "revision" >>= Json.getStr?)
  let selected ← IO.ofExcept (request.getObjVal? "callers" >>= (fromJson? (α := Array String)))
  let data ← IO.FS.readFile "proofs.json"
  let nodes ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array ProofData.Node)))
  unless (toJson nodes).compress == data do throwError "noncanonical A2 term"
  let proof ← IO.ofExcept (ProofReplay.decode nodes)
  let checked ← checkCalls provider revision selected proof
  IO.FS.writeFile "inventory.json" checked.report.compress
  IO.FS.writeFile "checked.json" data

end A2
