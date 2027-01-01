"""E1 stream comparisons. Only the reviewed build corpus reaches the Rust driver."""

from hashlib import sha256

from tools import meter, native, replay, trust
from tools.benchmark import phase
from tools.repository import require

RUST = ("profiles/meter/stream.rs", "profiles/meter/chunks.rs")
# Repeated credit, invalid reset, real reset, read and unmatched tag zero.
SAMPLE = bytes([1, 150, 1, 150, 0, 1, 0, 0, 3, 0, 0])


def cases():
    yield ()
    yield (b"", b"")
    yield (b"\x01", b"", b"\x07")
    # Exhaust every possible nonempty chunk partition of this odd stream.
    for mask in range(1 << (len(SAMPLE) - 1)):
        cuts = [0, *(i for i in range(1, len(SAMPLE)) if mask & (1 << (i - 1))), len(SAMPLE)]
        yield tuple(SAMPLE[a:b] for a, b in zip(cuts, cuts[1:]))
    for tag in range(256):
        # Never conflate an unmatched tag with a completed invalid command.
        yield (bytes([1, 9, tag]), b"")
        yield (b"", bytes([1, 9, tag]), b"", bytes([0, 3]), b"\x00")
        yield (bytes([1, tag, 2]), bytes([tag, 0]), bytes([tag, 3]), bytes([tag]))
    # Include aligned and odd-sized deliveries of the same longer trace.
    data = bytes(x for tag in range(256) for x in (1, tag, 3, 0, 2, tag, tag, 1))
    for width in (1, 2, 3, 17, 256, len(data)):
        yield tuple(data[i:i + width] for i in range(0, len(data), width))


def encode(chunks):
    def size(n):
        require(n < 1 << 16, "stream corpus field overflow")
        return n.to_bytes(2, "little")

    return size(len(chunks)) + b"".join(size(len(chunk)) + chunk for chunk in chunks)


def observations(chunks, *, discard=False):
    """Pair the concatenation once, then recover reply boundaries from prefix lengths."""
    chunks = tuple(chunk[:len(chunk) // 2 * 2] if discard else chunk for chunk in chunks)
    data = b"".join(chunks)
    replies = meter.simulate(data[:len(data) // 2 * 2])
    output = bytearray()
    position = sent = 0
    for chunk in chunks:
        position += len(chunk)
        end = position // 2 * 2
        output.extend(replies[sent:end])
        output.extend((3, data[end]) if position != end else (2, 0))
        sent = end
    output.extend((5, data[-1]) if len(data) % 2 else (4, 0))
    return bytes(output)


def exercise(root, work, run):
    inputs = meter.rust_inputs(root, (meter.DEVICE, *RUST))
    corpus = list(cases())
    data = b"".join(encode(chunks) for chunks in corpus)
    expected = b"".join(observations(chunks) for chunks in corpus)
    broken = b"".join(observations(chunks, discard=True) for chunks in corpus)
    require(0 < len(broken) < len(expected) <= native.MAX_PACKET and 0 < len(data) <= native.MAX_PACKET,
            "invalid stream corpus")
    with phase("e1.stream", cases=len(corpus), chunks=sum(map(len, corpus)), device=meter.device_id(inputs),
               program=replay.identity(inputs), input=sha256(data).hexdigest(),
               expected=sha256(expected).hexdigest(), discarded=sha256(broken).hexdigest()):
        meter.compare_rust(root, work, run, inputs, *RUST, "chunks.bin", data, expected, broken,
                           b"\n        self.pending\n", b"\n        self.pending = None;\n        self.pending\n")
        print(f"E1 compared {len(corpus)} chunked streams with and without retained tags.", flush=True)


def validate(observed):
    proof = observed.get("e1.traces")
    frames = observed.get("e1.rust")
    stream = observed.get("e1.stream")
    require(all(type(item) is dict for item in (proof, frames, stream)), "missing E1 measurements")
    cold = observed.get("m0.cold", {})
    require(proof.get("roots") == list(meter.ROOTS) and proof.get("controls") == 3
            and trust.identity(proof.get("packet")) and type(cold) is dict and proof["packet"] == cold.get("packet"),
            "incomplete E1 stream evidence")
    require(all(trust.identity(stream.get(k)) for k in ("device", "program", "input", "expected", "discarded"))
            and stream["device"] == frames.get("device") and stream["expected"] != stream["discarded"]
            and type(stream.get("cases")) is int and stream["cases"] == 1801
            and type(stream.get("chunks")) is int and stream["chunks"] == 12850, "inconsistent E1 stream comparison")
