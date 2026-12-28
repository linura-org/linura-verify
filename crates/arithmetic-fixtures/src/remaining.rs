pub fn remaining(balance: u8, debit: u8) -> u8 {
    if debit > balance {
        0u8
    } else {
        balance - debit
    }
}
