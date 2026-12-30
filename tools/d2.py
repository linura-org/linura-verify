"""Propose live storage bounds from the rendered F3 image for independent Lean replay."""

from tools.repository import require


def propose(entries):
    """Scan both arms from the same depth and reuse earlier callee peaks.

    F3 renders argument packing as empty, zero or more pairs, then invoke.
    Only a top-level A5 binding extends the frame through the rest of a block.
    Type and program identity are checked separately in the kernel.
    """
    bounds = []
    for _, signature, ops in entries:
        require(signature and ops and ops[-1] == [12], "incomplete F3 block")
        frame = max_frame = len(signature)  # activation plus parameters
        depth = max_depth = 0
        packed = None
        arms = []
        for op in ops[:-1]:
            tag = op[0]
            if packed is not None:
                require(tag in (11, 6), "unfinished F3 argument frame")
            if tag in (0, 1, 10):
                depth += 1
                if tag == 10:
                    packed = 0
            elif tag in (2, 3, 4):
                require(depth >= 2, "missing F3 binary operands")
                depth -= 1
            elif tag == 5:
                require(depth > 0, "missing F3 condition")
                depth -= 1
                arms.append((depth, False))
            elif tag in (8, 9):
                require(arms and arms[-1][1] == (tag == 9), "unexpected F3 branch delimiter")
                base, _ = arms.pop()
                require(depth == base + 1, "unbalanced F3 arm")
                if tag == 8:
                    depth = base
                    arms.append((base, True))
            elif tag == 7:
                require(not arms and depth == 1, "unexpected F3 store")
                depth = 0
                frame += 1
            elif tag == 11:
                require(packed is not None and depth >= packed + 2, "missing F3 argument")
                packed += 1  # move a scalar into the pack without changing its storage
            elif tag == 6:
                require(len(op) == 4 and 0 <= op[1] < len(bounds) and packed is not None
                        and packed == op[3]
                        and len(entries[op[1]][1]) == packed + 1, "invalid F3 call")
                child_depth, child_frame = bounds[op[1]]
                depth -= packed + 1
                max_depth = max(max_depth, depth + child_depth)
                max_frame = max(max_frame, frame + child_frame)
                packed = None
                depth += 1
            else:
                raise ValueError("unknown F3 instruction")
            max_depth = max(max_depth, depth)
            max_frame = max(max_frame, frame)
        require(not arms and packed is None and depth == 1, "unfinished F3 block")
        bounds.append([max_depth, max_frame])
    return bounds


def substitute(entries):
    """Change arithmetic without changing the types, widths or slot counts."""
    for _, _, ops in entries:
        for op in ops:
            if op in ([2], [3]):
                op[0] = 5 - op[0]
                return
    entries[0][0] += "_other"
