/* Only the fixed corpus is exercised. No untrusted input or object files. */
typedef unsigned char Byte;
typedef struct { Byte len, first, second; } Frame;
typedef struct { Byte status, value; Frame frame; } Reply;

_Static_assert(__CHAR_BIT__ == 8, "eight-bit byte");
_Static_assert(sizeof(Frame) == 3 && _Alignof(Frame) == 1, "frame layout");
_Static_assert(__builtin_offsetof(Frame, len) == 0, "frame length");
_Static_assert(__builtin_offsetof(Frame, first) == 1, "first slot");
_Static_assert(__builtin_offsetof(Frame, second) == 2, "second slot");
_Static_assert(sizeof(Reply) == 5 && _Alignof(Reply) == 1, "reply layout");
_Static_assert(__builtin_offsetof(Reply, status) == 0, "reply status");
_Static_assert(__builtin_offsetof(Reply, value) == 1, "reply value");
_Static_assert(__builtin_offsetof(Reply, frame) == 2, "reply frame");

extern Reply linura_verify_buffer_v1(Frame frame, Byte tag, Byte operand);
extern int putchar(int);

static int trial(Frame frame, Byte tag, Byte operand) {
    Reply r = linura_verify_buffer_v1(frame, tag, operand);
    const Byte row[] = {frame.len, frame.first, frame.second, tag, operand,
                        r.status, r.value, r.frame.len, r.frame.first, r.frame.second};
    for (unsigned i = 0; i < sizeof(row); ++i) {
        if (putchar(row[i]) < 0) return 1;
    }
    return 0;
}

int main(void) {
    for (unsigned n = 0; n < 256; ++n) {
        Byte x = (Byte)n, y = (Byte)(n + 17);
        for (Byte len = 0; len <= 2; ++len) {
            Frame frame = {len, x, y};
            if (trial(frame, 0, 0) || trial(frame, 0, 1) || trial(frame, 0, x) ||
                trial(frame, 1, (Byte)(n ^ 165)) || trial(frame, x, 255)) return 1;
        }
        Frame invalid = {x, 201, 202};
        if (trial(invalid, 1, 0) || trial(invalid, 255, 0)) return 1;
    }
    return 0;
}
