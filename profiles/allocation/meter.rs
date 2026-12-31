//! Test process only. Count callbacks without allocating, locking or panicking.
use std::alloc::{GlobalAlloc, Layout, System};
use std::sync::atomic::{AtomicUsize, Ordering};

struct Meter;

#[global_allocator]
static ALLOCATOR: Meter = Meter;

static ALLOC: AtomicUsize = AtomicUsize::new(0);
static ZEROED: AtomicUsize = AtomicUsize::new(0);
static REALLOC: AtomicUsize = AtomicUsize::new(0);
static FREE: AtomicUsize = AtomicUsize::new(0);
static REQUESTED: AtomicUsize = AtomicUsize::new(0);
static RELEASED: AtomicUsize = AtomicUsize::new(0);

// SAFETY: All four operations pass the caller's exact pointer, size and layout
// to the same System allocator and return its result unchanged. No pointer is
// dereferenced by the observer. The atomic increments cannot unwind.
unsafe impl GlobalAlloc for Meter {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        ALLOC.fetch_add(1, Ordering::SeqCst);
        REQUESTED.fetch_add(layout.size(), Ordering::SeqCst);
        // SAFETY: The caller supplied a valid nonempty allocation layout.
        unsafe { System.alloc(layout) }
    }

    unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 {
        ZEROED.fetch_add(1, Ordering::SeqCst);
        REQUESTED.fetch_add(layout.size(), Ordering::SeqCst);
        // SAFETY: Same layout precondition as alloc.
        unsafe { System.alloc_zeroed(layout) }
    }

    unsafe fn realloc(&self, ptr: *mut u8, layout: Layout, size: usize) -> *mut u8 {
        REALLOC.fetch_add(1, Ordering::SeqCst);
        REQUESTED.fetch_add(size, Ordering::SeqCst);
        // SAFETY: The block comes from System and the caller supplies its
        // original layout and a valid new size at the same alignment.
        let result = unsafe { System.realloc(ptr, layout, size) };
        if !result.is_null() {
            RELEASED.fetch_add(layout.size(), Ordering::SeqCst);
        }
        result
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        FREE.fetch_add(1, Ordering::SeqCst);
        RELEASED.fetch_add(layout.size(), Ordering::SeqCst);
        // SAFETY: The caller returns a live System block with its exact layout.
        unsafe { System.dealloc(ptr, layout) }
    }
}

fn snapshot() -> [usize; 6] {
    [&ALLOC, &ZEROED, &REALLOC, &FREE, &REQUESTED, &RELEASED]
        .map(|counter| counter.load(Ordering::SeqCst))
}

pub fn measure<T>(operation: impl FnOnce() -> T) -> (T, [u8; 6]) {
    let before = snapshot();
    let result = operation();
    let after = snapshot();
    let events = std::array::from_fn(|i| u8::try_from(after[i] - before[i]).unwrap());
    (result, events)
}
