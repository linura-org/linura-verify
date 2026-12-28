/- Natural-number specifications for the build corpus. -/
namespace Fixtures

def credit (used amount : Nat) : Nat :=
  min 255 (used + amount)

def remaining (balance debit : Nat) : Nat :=
  balance - debit

end Fixtures
