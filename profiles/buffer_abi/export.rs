#![deny(warnings, unsafe_code, improper_ctypes_definitions)]

mod contract;
mod fixed;

use contract::{Frame, Reply};

// SAFETY: this test binary has one definition under this reserved symbol.
// The only caller is compiled separately from the reviewed C declaration.
#[expect(unsafe_code, reason = "Rust 2024 requires an unsafe export attribute")]
#[unsafe(no_mangle)]
pub extern "C" fn linura_verify_buffer_v1(frame: Frame, tag: u8, operand: u8) -> Reply {
    contract::invoke(frame, tag, operand)
}

// SAFETY: this symbol occurs once in the closed image. The reviewed caller
// passes a null or live C function of the exact type. It returns normally
// and is never retained. Only value copies cross the boundary.
#[expect(unsafe_code, reason = "Rust 2024 requires an unsafe export attribute")]
#[unsafe(no_mangle)]
pub extern "C" fn linura_verify_guarded_v1(
    frame: Frame,
    operand: u8,
    guard: Option<contract::Guard>,
) -> Reply {
    contract::guarded(frame, operand, guard)
}
