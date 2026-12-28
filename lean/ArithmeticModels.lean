import M0

/- Closed M0 terms used by the proofs. The build compares their structure
   against the decoded development fixtures before comparing any outputs. -/
namespace Fixtures
open M0

def creditWithLimit (limit : Expr 3) : Program :=
  .bind (.sub (.byte 255) (.slot 0))
    (.result (.ifGt (.slot 1) limit (.byte 255) (.add (.slot 0) (.slot 1))))

def creditModel : Program := creditWithLimit (.slot 2)

def remainingModel : Program :=
  .result (.ifGt (.slot 1) (.slot 0) (.byte 0) (.sub (.slot 0) (.slot 1)))

/-- Mutation of the guard only. Computing room + 1 can overflow. -/
def badGuard : Program := creditWithLimit (.add (.slot 2) (.byte 1))

end Fixtures
