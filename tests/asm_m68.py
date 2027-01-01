# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
# ---------------------------------------------------------------------------
# tiny two-pass assembler (6502 subset: imm/zp/abs/(zp),Y/imp + relative)
_OPS = {
    ("LDA", "imm"): 0xA9, ("LDA", "zp"): 0xA5, ("LDA", "abs"): 0xAD,
    ("LDA", "(zp),y"): 0xB1,
    ("STA", "zp"): 0x85, ("STA", "abs"): 0x8D, ("STA", "(zp),y"): 0x91,
    ("LDX", "imm"): 0xA2, ("LDY", "imm"): 0xA0,
    ("INC", "zp"): 0xE6, ("ADC", "zp"): 0x65,
    ("JSR", "abs"): 0x20, ("BNE", "rel"): 0xD0, ("BCC", "rel"): 0x90,
    ("INY", "imp"): 0xC8, ("DEX", "imp"): 0xCA, ("CLC", "imp"): 0x18,
    ("SEI", "imp"): 0x78, ("CLI", "imp"): 0x58,
    ("RTS", "imp"): 0x60,
}


def _parse_line(ln, labels):
    """(op, mode, arg, size) for one source line (labels stripped)."""
    parts = ln.split(None, 1)
    op = parts[0]
    arg = parts[1].strip() if len(parts) > 1 else ""
    if not arg:
        mode = "imp"
    elif arg.startswith("#"):
        mode = "imm"
    elif arg.startswith("("):
        mode = "(zp),y"
    elif op in ("BNE", "BCC"):
        mode = "rel"
    elif arg in labels:
        mode = "abs" if op in ("LDA", "STA", "JSR") else "zp"
    else:
        v = arg.lstrip("$")
        mode = "abs" if (op in ("LDA", "STA", "JSR")
                         and (not v[0].isdigit() or int(v, 16) > 0xFF)) \
            else "zp"
    size = 1 + {"imp": 0, "imm": 1, "zp": 1, "(zp),y": 1, "rel": 1, "abs": 2}.get(mode, 2)
    return op, mode, arg, size


def assemble(lines, base):
    """Two-pass assembly of `label:` / `OP arg` lines -> bytes."""
    labels = {}
    # pass 1: label addresses (needs no operand resolution: sizes are
    # mode-derived and modes never depend on label VALUES here — LDA/
    # STA on a label always assemble abs, JSR always abs)
    addr = base
    for ln in lines:
        ln = ln.split(";")[0].strip()
        if not ln:
            continue
        if ln.endswith(":"):
            labels[ln[:-1]] = addr
            continue
        _, _, _, size = _parse_line(ln, labels)
        addr += size
    # pass 2: emit
    out = bytearray()
    for ln in lines:
        ln = ln.split(";")[0].strip()
        if not ln or ln.endswith(":"):
            continue
        op, mode, arg, size = _parse_line(ln, labels)
        out.append(_OPS[(op, mode)])
        if mode == "imm":
            out.append(int(arg.replace("#$", "").replace("#", ""), 16) & 0xFF)
        elif mode == "(zp),y":
            out.append(int(arg.replace("$", "").strip("()y,"), 16) & 0xFF)
        elif mode == "rel":
            pc_after = base + len(out) + 1   # address after the operand
            rel = labels[arg] - pc_after
            assert -128 <= rel <= 127, (ln, rel)
            out.append(rel & 0xFF)
        elif mode == "abs":
            out.extend(labels[arg].to_bytes(2, "little")
                       if arg in labels
                       else int(arg.lstrip("$"), 16).to_bytes(2, "little"))
        elif mode == "zp":
            out.append(int(arg.lstrip("$"), 16) & 0xFF)
    return bytes(out)
