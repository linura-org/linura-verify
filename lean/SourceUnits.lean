import R0
import ArithmeticModels

namespace Sources
open R0

def creditText : String := include_str "credit.rs"
def remainingText : String := include_str "remaining.rs"

def credit : R0.Function := ⟨"credit", "used", "amount",
  .localVar "room" (.minus (.literal 255) (.use 0))
    (.tail (.branch (.use 1) (.use 2) (.literal 255) (.plus (.use 0) (.use 1))))⟩

def remaining : R0.Function := ⟨"remaining", "balance", "debit",
  .tail (.branch (.use 1) (.use 0) (.literal 0) (.minus (.use 0) (.use 1)))⟩

end Sources
