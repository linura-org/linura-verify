import Lean

/- Experimental transport for closed, monomorphic proof terms. A node can
   refer only to earlier nodes in the same term. No commands or declarations. -/
namespace ProofData
open Lean

inductive Node where
  | bound (index : Nat)
  | sort (level : Nat)
  | const (name : Name) (levels : List Nat)
  | app (fn arg : Nat)
  | lam (type body : Nat)
  | forallE (type body : Nat)
  | letE (type value body : Nat)
  | nat (value : Nat)
  | proj (name : Name) (index structureId : Nat)
  deriving ToJson, FromJson, Inhabited

structure Packet where
  format : String
  terms : Array (Array Node)
  deriving ToJson, FromJson

def version := "m0-proof-terms/1"

end ProofData
