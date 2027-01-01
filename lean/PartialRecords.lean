import PartialBuffer

namespace PartialRecords

def decode (tag : UInt8) : PartialBuffer.Exit :=
  match tag with
    | 0 => .normal
    | 1 => .unwind
    | 2 => .abort
    | _ => .unknown

def write {cap : Nat} (f : PartialBuffer.Frame UInt8 cap) (tag : UInt8)
    (account : Option (PartialBuffer.Account UInt8)) (out : ByteArray) : ByteArray := Id.run do
  let stop : UInt8 := match f.stop with
    | .complete => 0
    | .before => 1
    | .staged => 2
    | .full => 3
  let mut output := out.push stop
  output := (output.push (f.pending.getD 0)).push (UInt8.ofNat f.untouched.length)
  output := output.push (UInt8.ofNat f.buffer.size)
  for h : i in [:f.buffer.size] do
    output := output.push ((FixedBuffer.visible f.buffer).get ⟨i, h.upper⟩).get!
  let some r := account | return output.push 255
  output := (output.push tag).push (UInt8.ofNat r.dropped.length)
  for id in r.dropped do output := output.push id
  output := output.push (UInt8.ofNat r.outstanding.length)
  for id in r.outstanding do output := output.push id
  return output

end PartialRecords
