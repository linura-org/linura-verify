import HelperResources

namespace HelperLifetime.Tests

def view := SharedViews.initial 17 (⟨1, fun _ => 42⟩ : SliceBounds.Slice Nat)
def span : SliceBounds.Span 1 := ⟨0, 1, by decide⟩
def loan := Views.contract view span
def ticket := Tickets.contract 2 17

def baseline : Route := ⟨true, []⟩
def withdraw : Route := ⟨true, [⟨.helper, .release⟩]⟩
def replace : Route := ⟨true, [⟨.helper, .release⟩, ⟨.helper, .addOther⟩]⟩
def disjoint : Route := ⟨true, [⟨.helper, .addOther⟩, ⟨.outside, .releaseOther⟩]⟩
def outside : Route := ⟨true, [⟨.outside, .release⟩]⟩

theorem stillDominates : Dominates [baseline, withdraw] := (orderExact _).mp rfl

theorem badView :
    ∃ a b, loan.acquire = some a ∧ Execution loan .stable a withdraw.schedule b ∧
      SharedViews.read b ⟨17, 0⟩ 0 = none := by
  obtain ⟨a, b, _, got, steps, result, _⟩ :=
    resolved (r := withdraw) (p := .stable) (Views.laws view span (by decide)) false rfl
  refine ⟨a, b, got, steps, ?_⟩
  change (SharedViews.read b ⟨17, 0⟩ 0).isSome = false at result
  cases h : SharedViews.read b ⟨17, 0⟩ 0 <;> rw [h] at result <;> first | rfl | cases result

theorem badTicket :
    ∃ a b, ticket.acquire = some a ∧ Execution ticket .stable a withdraw.schedule b ∧
      FifoHistory.step 2 b (.pop (some 17)) = none := by
  obtain ⟨a, b, _, got, steps, result, _⟩ :=
    resolved (r := withdraw) (p := .stable) (Tickets.laws 2 17) false rfl
  refine ⟨a, b, got, steps, ?_⟩
  change (FifoHistory.step 2 b (.pop (some 17))).isSome = false at result
  cases h : FifoHistory.step 2 b (.pop (some 17)) <;> rw [h] at result <;> first | rfl | cases result

theorem freshIsDifferent :
    check loan .stable replace = .released ∧ check ticket .stable replace = .released :=
  ⟨rfl, rfl⟩

theorem differentContracts :
    allUsable loan .stable [baseline, disjoint] = true ∧ check ticket .stable disjoint = .impossible :=
  ⟨rfl, rfl⟩

theorem interference :
    check loan .stable outside = .outsideRely ∧ check loan .shared outside = .released ∧
    check ticket .exclusive outside = .outsideRely ∧ check ticket .shared outside = .released :=
  ⟨rfl, rfl, rfl, rfl⟩

example : allUsable loan .stable [] = false ∧ ordered [] = false := ⟨rfl, rfl⟩
example : allUsable loan .stable [baseline, withdraw] = false := rfl
example : allUsable ticket .stable [baseline, withdraw] = false := rfl
example : check (Tickets.contract 0 17) .shared baseline = .unavailable := rfl
example : ordered [baseline, ⟨false, []⟩] = false := rfl

run_cmd do
  for root in [``exactRun, ``compose, ``transport, ``atUse, ``stableCall, ``reached, ``resolved, ``orderExact,
      ``allSound, ``Views.laws, ``Tickets.laws, ``stillDominates, ``badView, ``badTicket, ``freshIsDifferent,
      ``differentContracts, ``interference] do
    for ax in (← Lean.collectAxioms root) do
      if ax != ``propext then throwError "disallowed axiom {ax} in {root}"

private def tag : Verdict → UInt8
  | .usable => 0
  | .released => 1
  | .bypass => 2
  | .unavailable => 3
  | .outsideRely => 4
  | .impossible => 5

private def record {σ} (c : Contract σ) (p : Rely) (route : Route) (out : ByteArray) : ByteArray :=
  let routes := [baseline, route]
  let answer := out.push (if ordered routes then 1 else 0)
  let answer := (answer.push (tag (check c p baseline))).push (tag (check c p route))
  answer.push (if allUsable c p routes then 1 else 0)

def replay (data : ByteArray) : IO ByteArray := do
  let mut out := ByteArray.empty
  let mut i := 0
  while i < data.size do
    if i + 4 > data.size || data[i+2]! > 1 then throw (IO.userError "bad route")
    let p ← match data[i+1]! with
      | 0 => pure Rely.exclusive
      | 1 => pure Rely.stable
      | 2 => pure Rely.shared
      | _ => throw (IO.userError "bad interference")
    let n := data[i+3]!.toNat
    if i + 4 + n > data.size then throw (IO.userError "truncated schedule")
    let mut es := #[]
    for j in [:n] do
      let code := data[i+4+j]!
      if code > 5 then throw (IO.userError "unknown effect")
      let op := match code % 3 with
        | 0 => Op.release
        | 1 => Op.addOther
        | _ => Op.releaseOther
      es := es.push (Event.mk (if code < 3 then .helper else .outside) op)
    let route : Route := ⟨data[i+2]! == 1, es.toList⟩
    out ← match data[i]! with
      | 0 => pure (record loan p route out)
      | 1 => pure (record ticket p route out)
      | 2 => pure (record (Tickets.contract 0 17) p route out)
      | _ => throw (IO.userError "bad contract")
    i := i + 4 + n
  return out

end HelperLifetime.Tests

def main : IO Unit := do
  let data ← IO.FS.readBinFile "routes.bin"
  (← IO.getStdout).write (← HelperLifetime.Tests.replay data)
