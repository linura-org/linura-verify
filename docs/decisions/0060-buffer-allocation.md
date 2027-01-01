# 0060 · Observe allocation during byte buffer operations

> **Current cross-reference.** [D5](../../ROADMAP.md#identifier-inventory) measures allocator callbacks here. Review B5 provenance and aliasing assumptions separately from the safe [B2 buffer](0041-fixed-buffer.md).

A rejected push can allocate a temporary object, release it and return the input byte unchanged. The backing array can keep its address throughout. The [existing comparison](0041-fixed-buffer.md) catches changes to visible bytes and length. To catch the temporary object too, measure calls into the Rust global allocator during each operation.

## Observation boundary

Keep the [byte buffer](../../profiles/buffer/fixed.rs) unchanged. The [separate test executable](../../profiles/allocation/trial.rs) uses a [counting allocator](../../profiles/allocation/meter.rs) that forwards to `System`. Only the allocator module may use unsafe Rust. Each method preserves its caller's pointer, layout and size arguments and returns the allocator result unchanged. The callbacks increment atomic counters without formatting, allocating, locking or unwinding.

Take a snapshot on either side of an operation in a single-threaded process. The six deltas in each record count calls to `alloc`, `alloc_zeroed`, `realloc` and `dealloc`, bytes requested, and bytes released. Count a resize at its new size on request and its old size on success. A rejected allocation request still counts. A delta outside the byte-sized record fails the run. The counters cover Rust global allocator callbacks in that process. The measurements exclude driver input and output, log growth, panic machinery and calibration.

The [driver](../../tools/buffer_allocation.py) requires a zero record for every window below in the original implementation. A second build preserves the visible results and deliberately allocates and frees temporary boxes. It must match every record independently at both optimization levels.

| Window | Injected calls per window | Requested and released bytes |
| --- | ---: | ---: |
| Construction or successful push | 0 | 0 |
| Full push, including zero capacity | 1 | 13 |
| Iterate the published slice, including an empty prefix | 1 | 7 |
| Five index probes, each using the slice accessor | 5 | 35 |
| Release the buffer | 1 | 17 |

Both builds first exercise all four callbacks outside the trials. The pinned toolchain must allocate and free a 23-byte box and grow a zeroed vector from 19 to 32 bytes before freeing it. The controls make missing observations visible even if a compiler optimizes away a temporary. Any divergence requires review. A failed control cannot support a zero result.

## Cleanup and reproduction

Run `make check` with the [pinned tools](../../CONTRIBUTING.md#local-checks). Keep the `Buffer allocation` record with the tested revision. The `allocation.buffer` and `allocation.control` phases bind the sources, driver, compilation settings, corpus and both expected transcripts. Rust uses checked arithmetic, unwind support and optimization levels 0 and 3. The [regressions](../../tests/test_buffer_allocation.py) parse the windows, check exact source inventory and reject incomplete or substituted results.

Run every fixed-buffer trial once with ordinary disposal and once with a caller unwind. Compare the returned byte or success, complete visible prefix and read probes against the existing oracle before and after updates. The index set covers the last published position (zero when empty), the first unused position, capacity, 65,535 and the maximum host index. Iterating over an unused slot or exposing one through indexing changes the transcript.

A test owner holds the buffer until exit. Its destructor consumes the buffer once and records both the measured release and whether the thread is unwinding. The caller initiates an unwind with a prebuilt payload and verifies the caught value. Empty, partially filled and full buffers reach both exits. Bytes have no destructor. The injected buffer destructor supplies an observable release control on both paths.

Per optimization level the 2,060 trials cover 9,878 pushes, 4,110 rejections, 11,938 iterations, 59,690 index probes and 1,030 unwinds. The control must deliver 77,798 additional allocations and matching frees for 589,846 bytes in each direction.

## Limits

Trust the reviewed diagnostic source, allocator delegation, toolchain, execution environment and test oracle for these observations. Compiler optimizations may remove or combine allocations. Other threads, direct system calls and alternative allocators fall outside the experiment. No bound follows for an arbitrary build, stack use, resident memory, allocator overhead or time. The experiment excludes allocation failure recovery, panics inside operations or destructors, aborts, generic element disposal and unsafe buffer storage. It adds no trusted checker, grammar rule, admission path or release evidence.
