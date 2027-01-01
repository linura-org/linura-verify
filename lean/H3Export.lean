import Lean

/- A bounded script proposes offsets in order +1, -1, 0. Each supplied
   endpoint excludes every offset that makes the limit leave the byte range.
   The worker receives only validated counterexample inputs. -/
open Lean
run_cmd do
  let .ok inputs := Json.parse (← IO.FS.readFile "hint.json") >>= (fromJson? (α := List Nat))
    | throwError "bad H3 feedback"
  let some code := [2, 0, 1].find? (fun n => inputs.all (fun used =>
      let limit := 255 - Int.ofNat used + Int.ofNat n - 1
      0 ≤ limit && limit ≤ 255))
    | throwError "no offset left"
  IO.FS.writeFile "proofs.json" ((toJson [code, 0, 255]).compress ++ "\n")
