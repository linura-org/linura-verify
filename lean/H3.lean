import SourceUnits
import SourceClaims

/- H3 retains the original R0 spelling, model and concrete execution
   together. An occurrence of the same inputs in a different program
   cannot refute it. -/
namespace H3

def variant (limit : R0.Term 3) : R0.Function :=
  ⟨"credit", "used", "amount", .localVar "room" (.minus (.literal 255) (.use 0))
    (.tail (.branch (.use 1) limit (.literal 255) (.plus (.use 0) (.use 1))))⟩

def high := variant (.plus (.use 2) (.literal 1))
def low := variant (.minus (.use 2) (.literal 1))
def lowModel := Fixtures.creditWithLimit (.sub (.slot 2) (.byte 1))

def overflow (text : String) : Prop :=
  R0.Corresponds text high Fixtures.badGuard ∧
  R0.Executes high 0 0 (.error .overflow) [] ∧ ¬ M0.Safe Fixtures.badGuard

def underflow (text : String) : Prop :=
  R0.Corresponds text low lowModel ∧
  R0.Executes low 255 0 (.error .underflow) [] ∧ ¬ M0.Safe lowModel

theorem upper : overflow high.render :=
  ⟨R0.bridge _ _ _ rfl rfl, ⟨rfl, rfl⟩, fun h => h 0 0 .overflow rfl⟩

theorem lower : underflow low.render :=
  ⟨R0.bridge _ _ _ rfl rfl, ⟨rfl, rfl⟩, fun h => h 255 0 .underflow rfl⟩

def contract (text : String) : Prop :=
  R0.Guarantee text Sources.credit (fun used amount => min 255 (used + amount))

end H3
