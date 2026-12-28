"""Generate Monitor Plus DIR/RUN command support for AVO-8."""
from __future__ import annotations

import re
from pathlib import Path


def _db_string(text: str) -> str:
    # The tiny assembler accepts printable ASCII strings in DB.
    if not text.isascii():
        raise ValueError("monitor strings must be ASCII")
    return '"' + text.replace('"', '') + '"'


def build_monitor_source(base_source: str, programs: list[dict]) -> str:
    if not programs:
        raise ValueError("DIR/RUN needs at least one linked program")
    if len(programs) > 4:
        raise ValueError("Monitor Plus supports at most four programs")
    for p in programs:
        if not re.fullmatch(r"[A-Z0-9_-]{1,16}", p["name"]):
            raise ValueError(f"unsupported program name for RUN: {p['name']!r}")

    src = base_source

    # Add monitor-owned state variables without changing any ROM code addresses.
    var_lines = [
        "VAR INPUT_PENDING",
        "VAR INPUT_CHAR",
        "VAR RUN_PROBE",
        "VAR RUN_CHAR",
        "VAR RUN_LEN",
        "VAR RUN_COUNT_LO",
        "VAR RUN_COUNT_HI",
    ] + [f"VAR RUN_NAME_{i:02d}" for i in range(16)]
    anchor = "VAR SAVED_A\n"
    if anchor not in src:
        raise ValueError("could not find SAVED_A variable in Monitor Plus source")
    src = src.replace(anchor, anchor + "\n".join(var_lines) + "\n", 1)

    # R is shared by READ and RUN. Peek one character and push it back for READ.
    old = "    LDA CHAR\n    LDB C_CMD_52\n    SUB\n    JZ CMD_READ\n"
    new = "    LDA CHAR\n    LDB C_CMD_52\n    SUB\n    JZ CMD_R_DISPATCH\n"
    if old not in src:
        raise ValueError("could not find READ command dispatch")
    src = src.replace(old, new, 1)

    # C is shared by COPY and CLS; inspect the next byte and push it back for COPY.
    old_c = "    LDA CHAR\n    LDB C_CMD_43\n    SUB\n    JZ CMD_COPY\n"
    new_c = "    LDA CHAR\n    LDB C_CMD_43\n    SUB\n    JZ CMD_C_DISPATCH\n"
    if old_c not in src:
        raise ValueError("could not find COPY command dispatch")
    src = src.replace(old_c, new_c, 1)

    # Add D -> DIR just before the unknown-command branch.
    old = "    LDA CHAR\n    LDB C_CMD_3F\n    SUB\n    JZ CMD_HELP\n    JMP BAD_COMMAND\n"
    new = (
        "    LDA CHAR\n    LDB C_CMD_3F\n    SUB\n    JZ CMD_HELP\n"
        "    LDA CHAR\n    LDB C_CMD_44\n    SUB\n    JZ CMD_DIR\n"
        "    JMP BAD_COMMAND\n"
    )
    if old not in src:
        raise ValueError("could not find end of command dispatch")
    src = src.replace(old, new, 1)

    # GET_NIBBLE consumes the pushed-back character first, if present.
    old_preamble = (
        "GET_NIBBLE:\nGN_WAIT:\n    LDA 9FFD\n    LDB C_ZERO\n    SUB\n    JZ GN_WAIT\n"
        "    STA CHAR\n    LDA CHAR\n    LDB C_CR\n    SUB\n    JZ BAD_COMMAND\n"
        "    LDA CHAR\n    LDB C_LF\n    SUB\n    JZ BAD_COMMAND\n"
        "    LDA CHAR\n    STA 9FFF\n    LDA CHAR\n"
    )
    new_preamble = (
        "GET_NIBBLE:\nGN_WAIT:\n"
        "    LDA INPUT_PENDING\n    LDB C_ZERO\n    SUB\n    JZ GN_HARD_WAIT\n"
        "    LDA C_ZERO\n    STA INPUT_PENDING\n"
        "    LDA INPUT_CHAR\n    JMP GN_HAVE_CHAR\n"
        "GN_HARD_WAIT:\n    LDA 9FFD\n    LDB C_ZERO\n    SUB\n    JZ GN_WAIT\n"
        "    STA CHAR\n"
        "GN_HAVE_CHAR:\n    STA CHAR\n    LDA CHAR\n    LDB C_CR\n    SUB\n    JZ BAD_COMMAND\n"
        "    LDA CHAR\n    LDB C_LF\n    SUB\n    JZ BAD_COMMAND\n"
        "    LDA CHAR\n    STA 9FFF\n    LDA CHAR\n"
    )
    if old_preamble not in src:
        raise ValueError("could not find full GET_NIBBLE input preamble")
    src = src.replace(old_preamble, new_preamble, 1)

    # Add command marker to the original data area.
    marker = "C_CMD_3F: DB 3F\n"
    if marker not in src:
        raise ValueError("could not find command constants")
    src = src.replace(marker, marker + "C_CMD_44: DB 44\n", 1)

    # Move the hexadecimal display tables to 2400/2500 to free room for the
    # extra HELP text without changing the table lookup mechanism.
    for old_value, new_value in (
        ("C_TABLE_HI: DB 22", "C_TABLE_HI: DB 2A"),
        ("C_TABLE_LO: DB 23", "C_TABLE_LO: DB 2B"),
        ("ORG 2200\n", "ORG 2A00\n"),
        ("ORG 2300\n", "ORG 2B00\n"),
    ):
        if old_value not in src:
            raise ValueError(f"could not relocate monitor hex table: {old_value}")
        src = src.replace(old_value, new_value, 1)

    help_anchor = "    LDA HELP_G_12\n    STA 9FFF\n"
    if help_anchor not in src:
        raise ValueError("could not find end of HELP output")
    help_code = "    LDA C_CR\n    STA 9FFF\n    LDA C_LF\n    STA 9FFF\n"
    help_code += "".join([f"    LDA RUN_HELP_DIR+{i:02X}\n    STA 9FFF\n" for i in range(len("DIR - list programs"))])
    help_code += "    LDA C_CR\n    STA 9FFF\n    LDA C_LF\n    STA 9FFF\n"
    help_code += "".join([f"    LDA RUN_HELP_RUN+{i:02X}\n    STA 9FFF\n" for i in range(len("RUN NAME - execute from ROM"))])
    help_code += "    LDA C_CR\n    STA 9FFF\n    LDA C_LF\n    STA 9FFF\n"
    src = src.replace(help_anchor, help_anchor + help_code, 1)
    # Append handlers in the deliberately unused 0300-0FFF ROM window.
    code: list[str] = [
        "",
        "; --- AVO Lang program catalog commands ---",
        "ORG 0300",
        "CMD_C_DISPATCH:", "CLS_C_WAIT:", "    LDA 9FFD", "    LDB C_ZERO", "    SUB", "    JZ CLS_C_WAIT", "    STA RUN_PROBE",
        "    LDA RUN_PROBE", "    LDB C_CMD_4C", "    SUB", "    JZ CLS_IS_L",
        "    LDA RUN_PROBE", "    STA INPUT_CHAR", "    LDA C_ONE", "    STA INPUT_PENDING", "    JMP CMD_COPY",
        "CLS_IS_L:", "    LDA RUN_PROBE", "    STA 9FFF", "CLS_S_WAIT:", "    LDA 9FFD", "    LDB C_ZERO", "    SUB", "    JZ CLS_S_WAIT", "    STA RUN_PROBE",
        "    LDA RUN_PROBE", "    LDB C_CMD_53_CLS", "    SUB", "    JZ CLS_TAIL_WAIT", "    JMP BAD_COMMAND",
        "CLS_TAIL_WAIT:", "    LDA RUN_PROBE", "    STA 9FFF", "CLS_DRAIN:", "    LDA 9FFD", "    LDB C_ZERO", "    SUB", "    JZ CLS_DRAIN", "    STA RUN_PROBE",
        "    LDA RUN_PROBE", "    LDB C_CR", "    SUB", "    JZ CLS_OUTPUT", "    LDA RUN_PROBE", "    LDB C_LF", "    SUB", "    JZ CLS_OUTPUT", "    JMP CLS_DRAIN",
        "CLS_OUTPUT:", "    LDA RUN_ESC", "    STA 9FFF", "    LDA RUN_BRACKET", "    STA 9FFF", "    LDA RUN_TWO", "    STA 9FFF", "    LDA RUN_J", "    STA 9FFF",
        "    LDA RUN_ESC", "    STA 9FFF", "    LDA RUN_BRACKET", "    STA 9FFF", "    LDA RUN_H", "    STA 9FFF", "    JMP MAIN", "",
        "CMD_DIR:",
        "RUN_DIR_I_WAIT:", "    LDA 9FFD", "    LDB C_ZERO", "    SUB", "    JZ RUN_DIR_I_WAIT", "    STA RUN_PROBE",
        "    LDA RUN_PROBE", "    LDB RUN_CHAR_I", "    SUB", "    JZ RUN_DIR_I_OK", "    JMP BAD_COMMAND",
        "RUN_DIR_I_OK:", "    LDA RUN_PROBE", "    STA 9FFF",
        "RUN_DIR_R_WAIT:", "    LDA 9FFD", "    LDB C_ZERO", "    SUB", "    JZ RUN_DIR_R_WAIT", "    STA RUN_PROBE",
        "    LDA RUN_PROBE", "    LDB RUN_CHAR_R", "    SUB", "    JZ RUN_DIR_R_OK", "    JMP BAD_COMMAND",
        "RUN_DIR_R_OK:", "    LDA RUN_PROBE", "    STA 9FFF",
        "RUN_DIR_DRAIN:", "    LDA 9FFD", "    LDB C_ZERO", "    SUB", "    JZ RUN_DIR_DRAIN", "    STA RUN_PROBE",
        "    LDA RUN_PROBE", "    LDB C_CR", "    SUB", "    JZ RUN_DIR_PRINT",
        "    LDA RUN_PROBE", "    LDB C_LF", "    SUB", "    JZ RUN_DIR_PRINT", "    JMP RUN_DIR_DRAIN",
        "RUN_DIR_PRINT:", "    LDA C_CR", "    STA 9FFF", "    LDA C_LF", "    STA 9FFF",
    ]
    for off in range(11):
        code += [f"    LDA RUN_DIR_HEADER+{off:02X}", "    STA 9FFF"]
    for i, p in enumerate(programs):
        row_len = len(f"{p['name']}  ROM:{p['rom']:04X} SIZE:{p['size']:04X}") + 2
        for off in range(row_len):
            code += [f"    LDA RUN_DIR_ROW_{i:02d}+{off:02X}", "    STA 9FFF"]
    code += ["    JMP MAIN", "", "CMD_R_DISPATCH:", "RUN_R_PROBE_WAIT:",
             "    LDA 9FFD", "    LDB C_ZERO", "    SUB", "    JZ RUN_R_PROBE_WAIT",
             "    STA RUN_PROBE", "    LDA RUN_PROBE", "    LDB RUN_CHAR_U", "    SUB", "    JZ RUN_R_IS_U",
             "    LDA RUN_PROBE", "    STA INPUT_CHAR", "    LDA C_ONE", "    STA INPUT_PENDING", "    JMP CMD_READ",
             "RUN_R_IS_U:", "    LDA RUN_PROBE", "    STA 9FFF", "RUN_N_PROBE_WAIT:",
             "    LDA 9FFD", "    LDB C_ZERO", "    SUB", "    JZ RUN_N_PROBE_WAIT",
             "    STA RUN_PROBE", "    LDA RUN_PROBE", "    STA 9FFF",
             "    LDA RUN_PROBE", "    LDB RUN_CHAR_N", "    SUB", "    JZ RUN_PARSE_START", "    JMP BAD_COMMAND",
             "", "RUN_PARSE_START:", "    LDA C_ZERO", "    STA RUN_LEN", "RUN_SKIP_LEADING:",
             "    LDA 9FFD", "    LDB C_ZERO", "    SUB", "    JZ RUN_SKIP_LEADING", "    STA RUN_CHAR",
             "    LDA RUN_CHAR", "    LDB C_CR", "    SUB", "    JZ RUN_NOT_FOUND",
             "    LDA RUN_CHAR", "    LDB C_LF", "    SUB", "    JZ RUN_NOT_FOUND",
             "    LDA RUN_CHAR", "    STA 9FFF", "    LDA RUN_CHAR", "    LDB C_SPACE", "    SUB", "    JZ RUN_SKIP_LEADING",
             "    JMP RUN_STORE_CURRENT", "", "RUN_READ_NEXT:",
             "    LDA 9FFD", "    LDB C_ZERO", "    SUB", "    JZ RUN_READ_NEXT", "    STA RUN_CHAR",
             "    LDA RUN_CHAR", "    LDB C_CR", "    SUB", "    JZ RUN_LOOKUP",
             "    LDA RUN_CHAR", "    LDB C_LF", "    SUB", "    JZ RUN_LOOKUP",
             "    LDA RUN_CHAR", "    LDB C_SPACE", "    SUB", "    JZ RUN_LOOKUP",
             "    LDA RUN_CHAR", "    STA 9FFF", "", "RUN_STORE_CURRENT:",
             "    LDA RUN_CHAR", "    LDB RUN_ASCII_LOWER", "    SUB", "    JN RUN_NO_CASE",
             "    LDA RUN_CHAR", "    LDB RUN_UPCASE_DELTA", "    SUB", "    STA RUN_CHAR", "RUN_NO_CASE:"]

    for i in range(16):
        code += [f"    LDA RUN_LEN", f"    LDB RUN_INDEX_{i:02d}", "    SUB", f"    JZ RUN_STORE_{i:02d}"]
    code += ["    JMP RUN_TOO_LONG", ""]
    for i in range(16):
        code += [f"RUN_STORE_{i:02d}:", "    LDA RUN_CHAR", f"    STA RUN_NAME_{i:02d}", "    JMP RUN_STORED"]
    code += ["RUN_STORED:", "    LDA RUN_LEN", "    LDB C_ONE", "    ADD", "    STA RUN_LEN", "    JMP RUN_READ_NEXT", "",
             "RUN_LOOKUP:"]

    for i, p in enumerate(programs):
        nxt = f"RUN_CHECK_{i+1:02d}" if i + 1 < len(programs) else "RUN_NOT_FOUND"
        code += [f"RUN_CHECK_{i:02d}:", "    LDA RUN_LEN", f"    LDB RUN_META_{i:02d}+4", "    SUB",
                 f"    JZ RUN_LEN_OK_{i:02d}", f"    JMP {nxt}", f"RUN_LEN_OK_{i:02d}:"]
        for j in range(len(p["name"])):
            code += [f"    LDA RUN_NAME_{j:02d}", f"    LDB RUN_DIR_ROW_{i:02d}+{j:02X}", "    SUB",
                     f"    JZ RUN_CHAR_OK_{i:02d}_{j:02d}", f"    JMP {nxt}", f"RUN_CHAR_OK_{i:02d}_{j:02d}:"]
        code += [f"    JMP RUN_SELECT_{i:02d}", ""]

    for i, p in enumerate(programs):
        code += [f"RUN_SELECT_{i:02d}:",
                 f"    LDA RUN_META_{i:02d}+0", "    STA SRC_LO",
                 f"    LDA RUN_META_{i:02d}+1", "    STA SRC_HI",
                 f"    LDA RUN_META_{i:02d}+2", "    STA RUN_COUNT_LO",
                 f"    LDA RUN_META_{i:02d}+3", "    STA RUN_COUNT_HI",
                 "    LDA C_CR", "    STA 9FFF", "    LDA C_LF", "    STA 9FFF",
                 "    LDA RUN_META_" + f"{i:02d}" + "+0", "    STA 9A21", "    LDA RUN_META_" + f"{i:02d}" + "+1", "    STA 9A22", "    JMP 9A20", ""]

    code += [
        "RUN_TOO_LONG:", "RUN_TOO_LONG_WAIT:",
        "    LDA 9FFD", "    LDB C_ZERO", "    SUB", "    JZ RUN_TOO_LONG_WAIT", "    STA RUN_CHAR",
        "    LDA RUN_CHAR", "    LDB C_CR", "    SUB", "    JZ RUN_NOT_FOUND",
        "    LDA RUN_CHAR", "    LDB C_LF", "    SUB", "    JZ RUN_NOT_FOUND", "    JMP RUN_TOO_LONG_WAIT",
        "RUN_NOT_FOUND:",
        "    LDA C_CR", "    STA 9FFF", "    LDA C_LF", "    STA 9FFF",
        "    LDA RUN_NOT_FOUND_0", "    STA 9FFF", "    LDA RUN_NOT_FOUND_1", "    STA 9FFF",
        "    LDA RUN_NOT_FOUND_2", "    STA 9FFF", "    LDA RUN_NOT_FOUND_3", "    STA 9FFF",
        "    LDA RUN_NOT_FOUND_4", "    STA 9FFF", "    LDA RUN_NOT_FOUND_5", "    STA 9FFF",
        "    LDA RUN_NOT_FOUND_6", "    STA 9FFF", "    LDA RUN_NOT_FOUND_7", "    STA 9FFF", "    LDA RUN_NOT_FOUND_8", "    STA 9FFF",
        "    LDA C_CR", "    STA 9FFF", "    LDA C_LF", "    STA 9FFF", "    JMP MAIN",
    ]

    # Build catalog/data region before the compiled program images.
    code += ["", "ORG 2F00", "RUN_DIR_HEADER: DB 50,52,4F,47,52,41,4D,53,3A,0D,0A",
             f"RUN_HELP_DIR: DB {_db_string('DIR - list programs')}",
             f"RUN_HELP_RUN: DB {_db_string('RUN NAME - execute from ROM')}",
             "RUN_ESC: DB 1B", "RUN_BRACKET: DB 5B", "RUN_TWO: DB 32", "RUN_J: DB 4A", "RUN_H: DB 48",
             "C_CMD_4C: DB 4C", "C_CMD_53_CLS: DB 53"]
    for i, p in enumerate(programs):
        row = f"{p['name']}  ROM:{p['rom']:04X} SIZE:{p['size']:04X}"
        code += [f"RUN_DIR_ROW_{i:02d}: DB {_db_string(row)}, 0D, 0A",
                 f"RUN_META_{i:02d}: DB {p['rom'] & 255:02X}, {p['rom'] >> 8:02X}, {p['size'] & 255:02X}, {p['size'] >> 8:02X}, {len(p['name']):02X}"]
    code += [
        "RUN_CHAR_U: DB 55", "RUN_CHAR_N: DB 4E", "RUN_CHAR_I: DB 49", "RUN_CHAR_R: DB 52", "RUN_ASCII_LOWER: DB 61",
        "RUN_UPCASE_DELTA: DB 20", "C_FF: DB FF",
        "RUN_READ_RET_LO: DB 00", "RUN_READ_RET_HI: DB 00",
        "RUN_WRITE_RET_LO: DB 00", "RUN_WRITE_RET_HI: DB 00",
        "RUN_NOT_FOUND_0: DB 4E", "RUN_NOT_FOUND_1: DB 4F", "RUN_NOT_FOUND_2: DB 54",
        "RUN_NOT_FOUND_3: DB 20", "RUN_NOT_FOUND_4: DB 46", "RUN_NOT_FOUND_5: DB 4F",
        "RUN_NOT_FOUND_6: DB 55", "RUN_NOT_FOUND_7: DB 4E", "RUN_NOT_FOUND_8: DB 44",
    ]
    for i in range(16):
        code.append(f"RUN_INDEX_{i:02d}: DB {i:02X}")

    # The return continuations live in the 0300 handler; patch the trampoline targets after assembly.

    # Insert generated sections before the relocated hex table section.
    insertion = "\n".join(code) + "\n\n"
    org_anchor = "ORG 2A00\n"
    if org_anchor not in src:
        raise ValueError("could not find Monitor Plus data section anchor")
    src = src.replace(org_anchor, insertion + org_anchor, 1)
    return src


def patch_monitor_relocations(memory: dict[int, int], labels: dict[str, int]) -> None:
    for lo, hi, target in (
        ("RUN_READ_RET_LO", "RUN_READ_RET_HI", "RUN_COPY_READ_CONT"),
        ("RUN_WRITE_RET_LO", "RUN_WRITE_RET_HI", "RUN_COPY_WRITE_CONT"),
    ):
        addr = labels[target]
        memory[labels[lo]] = addr & 0xFF
        memory[labels[hi]] = (addr >> 8) & 0xFF