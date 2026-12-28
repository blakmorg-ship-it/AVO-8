"""Compact first-fit heap runtime for AVO-8.

Block format: 16-bit little-endian total block size in bytes. Bit 15 of the
high byte marks an allocated block; the remaining 15 bits hold the size.
The two-byte header is followed by the user payload. The heap is one contiguous
per-program arena selected by the compiler after static allocations are done.
"""
from __future__ import annotations

HEAP_RUNTIME_RELOCS: list[tuple[str, str, int]] = []


def build_heap_runtime_lines(orgs: dict[str, int] | None = None) -> list[str]:
    global HEAP_RUNTIME_RELOCS
    HEAP_RUNTIME_RELOCS = []
    orgs = orgs or {"core": 0x757B, "coalesce": 0x081E, "coalesce_tail": 0x0900,
                    "coalesce_end": 0x0A00, "free": 0x1600, "free_tail": 0x1A00,
                    "free_mark_cont": 0x1B00, "free_return_tail": 0x1C00,
                    "check": 0x2D4F, "check_tail": 0x6613, "ptr_write": 0x6A00}
    out: list[str] = [f"ORG {orgs['core']:04X}"]

    def e(s: str) -> None:
        out.append("    " + s)

    def lab(s: str) -> None:
        out.append(s + ":")

    call_id = 0

    def call(target: str, prefix: str, cont_label: str | None = None,
             org_before_cont: int | None = None) -> None:
        """Call a runtime helper through 93F0; helper returns through this site."""
        nonlocal call_id
        call_id += 1
        prefix = f"{prefix}_{call_id}"
        cont = cont_label or f"AVO_HEAP_{prefix}_CONT"
        lo = f"AVO_HEAP_{prefix}_RET_LO"
        hi = f"AVO_HEAP_{prefix}_RET_HI"
        e(f"LDA {lo}"); e("STA 93F1")
        e(f"LDA {hi}"); e("STA 93F2")
        e(f"JMP {target}")
        if org_before_cont is not None:
            out.append(f"ORG {org_before_cont:04X}")
        lab(cont)
        HEAP_RUNTIME_RELOCS.extend(((lo, cont, 0), (hi, cont, 1)))

    def save_outer() -> None:
        for src, dst in (("93F0", "93E8"), ("93F1", "93E9"), ("93F2", "93EA")):
            e(f"LDA {src}"); e(f"STA {dst}")

    def restore_outer() -> None:
        for src, dst in (("93E8", "93F0"), ("93E9", "93F1"), ("93EA", "93F2")):
            e(f"LDA {src}"); e(f"STA {dst}")
        e("JMP 93F0")

    def set16(src_lo: str, src_hi: str, dst_lo: str, dst_hi: str) -> None:
        e(f"LDA {src_lo}"); e(f"STA {dst_lo}")
        e(f"LDA {src_hi}"); e(f"STA {dst_hi}")

    def io_addr_from_cursor(offset: int = 0) -> None:
        # Compute cursor + offset into HEAP_IO_ADDR (93B8/93B9).
        if offset == 0:
            set16("93BC", "93BD", "93B8", "93B9")
            return
        set16("93BC", "93BD", "93C4", "93C5")
        e(f"LDA {f'AVO_HEAP_K_{offset}'}"); e("STA 93C6")
        e("LDA AVO_HEAP_K_0"); e("STA 93C7")
        call("AVO_HEAP_ADD16", f"ADD_CURSOR_{offset}")
        set16("93C8", "93C9", "93B8", "93B9")

    def read_at_cursor(offset: int, dest: str) -> None:
        io_addr_from_cursor(offset)
        call("AVO_HEAP_READ", f"READ_{offset}_{dest}")
        e(f"LDA 93BA"); e(f"STA {dest}")

    def write_at(addr_lo: str, addr_hi: str, value: str, prefix: str) -> None:
        set16(addr_lo, addr_hi, "93B8", "93B9")
        e(f"LDA {value}"); e("STA 93BA")
        call("AVO_HEAP_WRITE", prefix)

    def write_at_cursor(offset: int, value: str, prefix: str) -> None:
        io_addr_from_cursor(offset)
        e(f"LDA {value}"); e("STA 93BA")
        call("AVO_HEAP_WRITE", prefix)

    def set_cmp(left_lo: str, left_hi: str, right_lo: str, right_hi: str) -> None:
        set16(left_lo, left_hi, "93CA", "93CB")
        set16(right_lo, right_hi, "93CC", "93CD")

    def set_add(left_lo: str, left_hi: str, right_lo: str, right_hi: str) -> None:
        set16(left_lo, left_hi, "93C4", "93C5")
        set16(right_lo, right_hi, "93C6", "93C7")

    def set_sub(left_lo: str, left_hi: str, right_lo: str, right_hi: str) -> None:
        set_add(left_lo, left_hi, right_lo, right_hi)

    # ------------------------------------------------------------------
    # Indirect byte I/O helpers. These use the program-private RAM code at
    # 9A46-9A58, initialized by the compiler before this runtime is called.
    # ------------------------------------------------------------------
    lab("AVO_HEAP_READ")
    e("LDA 93B8"); e("STA 9A47")
    e("LDA 93B9"); e("STA 9A48")
    e("LDA AVO_HEAP_READ_RAM_RET_LO"); e("STA 9A4D")
    e("LDA AVO_HEAP_READ_RAM_RET_HI"); e("STA 9A4E")
    e("JMP 9A46")
    lab("AVO_HEAP_READ_RAM_RETURN")
    e("LDA 9A58"); e("STA 93BA")
    e("JMP 93F0")

    lab("AVO_HEAP_WRITE")
    e("LDA 93BA"); e("STA 9A58")
    e("LDA 93B8"); e("STA 9A53")
    e("LDA 93B9"); e("STA 9A54")
    e("LDA AVO_HEAP_WRITE_RAM_RET_LO"); e("STA 9A56")
    e("LDA AVO_HEAP_WRITE_RAM_RET_HI"); e("STA 9A57")
    e("JMP 9A4F")
    lab("AVO_HEAP_WRITE_RAM_RETURN")
    e("JMP 93F0")

    # ------------------------------------------------------------------
    # 16-bit helpers. ADD16: C4/C5 + C6/C7 -> C8/C9.
    # SUB16: C4/C5 - C6/C7 -> C8/C9.
    # CMP16: CA/CB >= CC/CD -> D9 (1/0), unsigned.
    # ------------------------------------------------------------------
    lab("AVO_HEAP_ADD16")
    e("LDA 93C4"); e("LDB 93C6"); e("ADD"); e("STA 93C8")
    e("LDA 93C4"); e("LDB 93C6"); e("AND"); e("STA 93CE")
    e("LDA 93C4"); e("LDB 93C6"); e("OR"); e("STA 93CF")
    e("LDA 93C8"); e("LDB K_FF"); e("XOR"); e("LDB 93CF"); e("AND")
    e("LDB 93CE"); e("OR"); e("LDB K_SIGN_BIT"); e("AND"); e("JN AVO_HEAP_ADD16_CARRY")
    e("LDA 93C5"); e("LDB 93C7"); e("ADD"); e("STA 93C9")
    e("JMP 93F0")
    lab("AVO_HEAP_ADD16_CARRY")
    e("LDA 93C5"); e("LDB 93C7"); e("ADD"); e("LDB K_ONE"); e("ADD"); e("STA 93C9")
    e("JMP 93F0")

    lab("AVO_HEAP_SUB16")
    e("LDA 93C4"); e("LDB K_FF"); e("XOR"); e("LDB 93C6"); e("AND"); e("STA 93CE")
    e("LDA 93C4"); e("LDB 93C6"); e("XOR"); e("LDB K_FF"); e("XOR"); e("STA 93CF")
    e("LDA 93C4"); e("LDB 93C6"); e("SUB"); e("STA 93C8")
    e("LDA 93CF"); e("LDB 93C8"); e("AND"); e("LDB 93CE"); e("OR")
    e("LDB K_SIGN_BIT"); e("AND"); e("JN AVO_HEAP_SUB16_BORROW")
    e("LDA 93C5"); e("LDB 93C7"); e("SUB"); e("STA 93C9")
    e("JMP 93F0")
    lab("AVO_HEAP_SUB16_BORROW")
    e("LDA 93C5"); e("LDB 93C7"); e("SUB"); e("LDB K_ONE"); e("SUB"); e("STA 93C9")
    e("JMP 93F0")

    lab("AVO_HEAP_CMP16")
    e("LDA 93CB"); e("LDB 93CD"); e("XOR"); e("JZ AVO_HEAP_CMP16_LOW")
    e("LDA 93CB"); e("LDB K_FF"); e("XOR"); e("LDB 93CD"); e("AND"); e("STA 93CE")
    e("LDA 93CB"); e("LDB 93CD"); e("XOR"); e("LDB K_FF"); e("XOR"); e("STA 93CF")
    e("LDA 93CB"); e("LDB 93CD"); e("SUB"); e("STA 93D8")
    e("LDA 93CF"); e("LDB 93D8"); e("AND"); e("LDB 93CE"); e("OR")
    e("LDB K_SIGN_BIT"); e("AND"); e("JN AVO_HEAP_CMP16_LESS")
    e("JMP AVO_HEAP_CMP16_GE")
    lab("AVO_HEAP_CMP16_LOW")
    e("LDA 93CA"); e("LDB K_FF"); e("XOR"); e("LDB 93CC"); e("AND"); e("STA 93CE")
    e("LDA 93CA"); e("LDB 93CC"); e("XOR"); e("LDB K_FF"); e("XOR"); e("STA 93CF")
    e("LDA 93CA"); e("LDB 93CC"); e("SUB"); e("STA 93D8")
    e("LDA 93CF"); e("LDB 93D8"); e("AND"); e("LDB 93CE"); e("OR")
    e("LDB K_SIGN_BIT"); e("AND"); e("JN AVO_HEAP_CMP16_LESS")
    lab("AVO_HEAP_CMP16_GE")
    e("LDA K_ONE"); e("STA 93D9"); e("JMP 93F0")
    lab("AVO_HEAP_CMP16_LESS")
    e("LDA K_ZERO"); e("STA 93D9"); e("JMP 93F0")

    # ------------------------------------------------------------------
    # Initialize one free block spanning the compiler-selected arena.
    # ------------------------------------------------------------------
    lab("AVO_HEAP_INIT")
    save_outer()
    e("LDA K_ZERO"); e("STA 93EC")
    e("LDA 93B4"); e("LDB 93B5"); e("OR"); e("JZ AVO_HEAP_INIT_EMPTY")
    set16("93B0", "93B1", "93B8", "93B9")
    e("LDA 93B4"); e("STA 93BA")
    call("AVO_HEAP_WRITE", "INIT_WRITE_LO")
    # Write the high byte at start+1.
    e("LDA 93B0"); e("LDB K_ONE"); e("ADD"); e("STA 93B8")
    e("JZ AVO_HEAP_INIT_HIGH_CARRY")
    e("JMP AVO_HEAP_INIT_HIGH_READY")
    lab("AVO_HEAP_INIT_HIGH_CARRY")
    e("LDA 93B1"); e("LDB K_ONE"); e("ADD"); e("STA 93B9")
    lab("AVO_HEAP_INIT_HIGH_READY")
    e("LDA 93B5"); e("STA 93BA")
    call("AVO_HEAP_WRITE", "INIT_WRITE_HI")
    e("JMP AVO_HEAP_INIT_RETURN")
    lab("AVO_HEAP_INIT_EMPTY")
    lab("AVO_HEAP_INIT_RETURN")
    restore_outer()

    # ------------------------------------------------------------------
    # Allocation: first fit, split when the remainder can hold a header and
    # at least one payload byte. All block sizes include their 2-byte header.
    # ------------------------------------------------------------------
    lab("AVO_HEAP_ALLOC")
    save_outer()
    e("LDA K_ZERO"); e("STA 93EC"); e("STA 93C8"); e("STA 93C9")
    e("LDA 93B6"); e("LDB 93B7"); e("OR"); e("JZ AVO_HEAP_ALLOC_BAD_SIZE")
    # Reject requests whose high byte is outside the physical 8 KiB range.
    e("LDA 93B7"); e("LDB K_SIGN_BIT"); e("AND"); e("JN AVO_HEAP_ALLOC_OOM")
    e("LDA 93B7"); e("LDB AVO_HEAP_K_32"); e("SUB"); e("JN AVO_HEAP_ALLOC_SIZE_OK")
    e("JMP AVO_HEAP_ALLOC_OOM")
    lab("AVO_HEAP_ALLOC_SIZE_OK")
    # needed = requested payload + 2-byte header
    set_add("93B6", "93B7", "AVO_HEAP_K_2", "AVO_HEAP_K_0")
    call("AVO_HEAP_ADD16", "ALLOC_NEED_ADD")
    set16("93C8", "93C9", "93C0", "93C1")
    # If the whole arena cannot hold this block, fail before scanning.
    set_cmp("93B4", "93B5", "93C0", "93C1")
    call("AVO_HEAP_CMP16", "ALLOC_TOTAL_CMP")
    e("LDA 93D9"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_ALLOC_OOM")
    set16("93B0", "93B1", "93BC", "93BD")
    lab("AVO_HEAP_ALLOC_SCAN")
    e("LDA 93BC"); e("LDB 93B2"); e("XOR"); e("JZ AVO_HEAP_ALLOC_CHECK_HIGH_END")
    e("JMP AVO_HEAP_ALLOC_READ_HEADER")
    lab("AVO_HEAP_ALLOC_CHECK_HIGH_END")
    e("LDA 93BD"); e("LDB 93B3"); e("XOR"); e("JZ AVO_HEAP_ALLOC_OOM")
    e("JMP AVO_HEAP_ALLOC_READ_HEADER")
    lab("AVO_HEAP_ALLOC_READ_HEADER")
    read_at_cursor(0, "93BE")
    read_at_cursor(1, "93DA")
    # Save allocation bit; mask the size's high byte to 7 bits.
    e("LDA 93DA"); e("LDB AVO_HEAP_K_80"); e("AND"); e("STA 93DB")
    e("LDA 93DA"); e("LDB AVO_HEAP_K_7F"); e("AND"); e("STA 93BF")
    # Validate size >= 3.
    set_cmp("93BE", "93BF", "AVO_HEAP_K_3", "AVO_HEAP_K_0")
    call("AVO_HEAP_CMP16", "ALLOC_MIN_CMP")
    e("LDA 93D9"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_ALLOC_CORRUPT")
    # next = cursor + block_size; it must not exceed arena_end.
    set_add("93BC", "93BD", "93BE", "93BF")
    call("AVO_HEAP_ADD16", "ALLOC_NEXT_ADD")
    set16("93C8", "93C9", "93C2", "93C3")
    set_cmp("93B2", "93B3", "93C2", "93C3")
    call("AVO_HEAP_CMP16", "ALLOC_END_CMP")
    e("LDA 93D9"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_ALLOC_CORRUPT")
    # Skip already allocated blocks.
    e("LDA 93DB"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_ALLOC_TEST_FIT")
    e("JMP AVO_HEAP_ALLOC_ADVANCE")
    lab("AVO_HEAP_ALLOC_TEST_FIT")
    set_cmp("93BE", "93BF", "93C0", "93C1")
    call("AVO_HEAP_CMP16", "ALLOC_FIT_CMP")
    e("LDA 93D9"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_ALLOC_ADVANCE")
    # remainder = block_size - needed; split only if remainder >= 3.
    set_sub("93BE", "93BF", "93C0", "93C1")
    call("AVO_HEAP_SUB16", "ALLOC_REMAINDER_SUB")
    set_cmp("93C8", "93C9", "AVO_HEAP_K_3", "AVO_HEAP_K_0")
    call("AVO_HEAP_CMP16", "ALLOC_REMAINDER_CMP")
    e("LDA 93D9"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_ALLOC_NO_SPLIT")
    # Preserve the subtraction result before address arithmetic reuses C8/C9.
    e("LDA 93C8"); e("STA 93E2")
    e("LDA 93C9"); e("STA 93E3")
    # Allocate current header with exact needed size, then create free tail.
    e("LDA 93BC"); e("STA 93B8"); e("LDA 93BD"); e("STA 93B9")
    e("LDA 93C0"); e("STA 93BA")
    call("AVO_HEAP_WRITE", "ALLOC_SPLIT_HEAD_LO")
    io_addr_from_cursor(1)
    e("LDA 93C1"); e("LDB AVO_HEAP_K_80"); e("OR"); e("STA 93BA")
    call("AVO_HEAP_WRITE", "ALLOC_SPLIT_HEAD_HI")
    set_add("93BC", "93BD", "93C0", "93C1")
    call("AVO_HEAP_ADD16", "ALLOC_TAIL_ADDR_ADD")
    set16("93C8", "93C9", "93B8", "93B9")
    e("LDA 93E2"); e("STA 93BA")
    call("AVO_HEAP_WRITE", "ALLOC_TAIL_LO")
    # Tail high byte is at tail+1.
    e("LDA 93B8"); e("LDB K_ONE"); e("ADD"); e("STA 93B8")
    e("JZ AVO_HEAP_ALLOC_TAIL_HIGH_CARRY")
    e("JMP AVO_HEAP_ALLOC_TAIL_HIGH_READY")
    lab("AVO_HEAP_ALLOC_TAIL_HIGH_CARRY")
    e("LDA 93B9"); e("LDB K_ONE"); e("ADD"); e("STA 93B9")
    lab("AVO_HEAP_ALLOC_TAIL_HIGH_READY")
    e("LDA 93E3"); e("STA 93BA")
    call("AVO_HEAP_WRITE", "ALLOC_TAIL_HI")
    e("JMP AVO_HEAP_ALLOC_RETURN")
    lab("AVO_HEAP_ALLOC_NO_SPLIT")
    # Keep entire block, set allocated bit in existing high header.
    e("LDA 93DA"); e("LDB AVO_HEAP_K_80"); e("OR"); e("STA 93BA")
    io_addr_from_cursor(1)
    call("AVO_HEAP_WRITE", "ALLOC_MARK_USED")
    lab("AVO_HEAP_ALLOC_RETURN")
    # user payload = block header + 2
    set_add("93BC", "93BD", "AVO_HEAP_K_2", "AVO_HEAP_K_0")
    call("AVO_HEAP_ADD16", "ALLOC_RESULT_ADD")
    set16("93C8", "93C9", "93C8", "93C9")
    restore_outer()
    lab("AVO_HEAP_ALLOC_ADVANCE")
    set16("93C2", "93C3", "93BC", "93BD")
    e("JMP AVO_HEAP_ALLOC_SCAN")
    lab("AVO_HEAP_ALLOC_BAD_SIZE")
    e("LDA AVO_HEAP_K_5"); e("STA 93EC"); e("JMP AVO_HEAP_ALLOC_RETURN_NULL")
    lab("AVO_HEAP_ALLOC_OOM")
    e("LDA AVO_HEAP_K_1"); e("STA 93EC"); e("JMP AVO_HEAP_ALLOC_RETURN_NULL")
    lab("AVO_HEAP_ALLOC_CORRUPT")
    e("LDA AVO_HEAP_K_4"); e("STA 93EC")
    lab("AVO_HEAP_ALLOC_RETURN_NULL")
    e("LDA K_ZERO"); e("STA 93C8"); e("STA 93C9")
    restore_outer()

    # ------------------------------------------------------------------
    # Coalescing pass. All adjacent free blocks are merged in one forward scan.
    # ------------------------------------------------------------------
    out.append(f"ORG {orgs['coalesce']:04X}")
    lab("AVO_HEAP_COALESCE")
    # COALESCE is called from FREE and invokes leaf helpers. Preserve FREE's
    # continuation once here; child helper calls may freely reuse 93F1/93F2.
    e("LDA 93F1"); e("STA 93DE")
    e("LDA 93F2"); e("STA 93DF")
    set16("93B0", "93B1", "93BC", "93BD")
    e("LDA K_ZERO"); e("STA 93E4"); e("STA 93E2"); e("STA 93E3")
    lab("AVO_HEAP_COALESCE_SCAN")
    e("LDA 93BC"); e("LDB 93B2"); e("XOR"); e("JZ AVO_HEAP_COALESCE_END_CHECK")
    e("JMP AVO_HEAP_COALESCE_READ")
    lab("AVO_HEAP_COALESCE_END_CHECK")
    e("LDA 93BD"); e("LDB 93B3"); e("XOR"); e("JZ AVO_HEAP_COALESCE_FINISH")
    e("JMP AVO_HEAP_COALESCE_READ")
    lab("AVO_HEAP_COALESCE_READ")
    read_at_cursor(0, "93BE")
    read_at_cursor(1, "93DA")
    e("LDA 93DA"); e("LDB AVO_HEAP_K_80"); e("AND"); e("STA 93DB")
    e("LDA 93DA"); e("LDB AVO_HEAP_K_7F"); e("AND"); e("STA 93BF")
    set_cmp("93BE", "93BF", "AVO_HEAP_K_3", "AVO_HEAP_K_0")
    call("AVO_HEAP_CMP16", "COALESCE_MIN_CMP")
    e("LDA 93D9"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_COALESCE_CORRUPT")
    set_add("93BC", "93BD", "93BE", "93BF")
    call("AVO_HEAP_ADD16", "COALESCE_NEXT_ADD",
         cont_label="AVO_HEAP_COALESCE_NEXT_ADD_CONT", org_before_cont=orgs["coalesce_tail"])
    set16("93C8", "93C9", "93C2", "93C3")
    set_cmp("93B2", "93B3", "93C2", "93C3")
    call("AVO_HEAP_CMP16", "COALESCE_END_CMP")
    e("LDA 93D9"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_COALESCE_CORRUPT")
    # The allocated bit is 0x80; JN tests it. Zero means free and must
    # participate in the pending coalescing run.
    e("LDA 93DB"); e("LDB K_ZERO"); e("SUB"); e("JN AVO_HEAP_COALESCE_ALLOCATED")
    # free block: start or extend pending run
    e("LDA 93E4"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_COALESCE_START_RUN")
    set_add("93E2", "93E3", "93BE", "93BF")
    call("AVO_HEAP_ADD16", "COALESCE_RUN_ADD")
    set16("93C8", "93C9", "93E2", "93E3")
    e("JMP AVO_HEAP_COALESCE_ADVANCE")
    lab("AVO_HEAP_COALESCE_START_RUN")
    set16("93BC", "93BD", "93E0", "93E1")
    set16("93BE", "93BF", "93E2", "93E3")
    e("LDA K_ONE"); e("STA 93E4")
    e("JMP AVO_HEAP_COALESCE_ADVANCE")
    lab("AVO_HEAP_COALESCE_ALLOCATED")
    e("LDA 93E4"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_COALESCE_ADVANCE")
    # flush pending run header
    write_at("93E0", "93E1", "93E2", "COALESCE_FLUSH_LO")
    set_add("93E0", "93E1", "AVO_HEAP_K_1", "AVO_HEAP_K_0")
    call("AVO_HEAP_ADD16", "COALESCE_FLUSH_ADDR_ADD")
    set16("93C8", "93C9", "93B8", "93B9")
    e("LDA 93E3"); e("STA 93BA")
    call("AVO_HEAP_WRITE", "COALESCE_FLUSH_HI")
    e("LDA K_ZERO"); e("STA 93E4"); e("STA 93E2"); e("STA 93E3")
    lab("AVO_HEAP_COALESCE_ADVANCE")
    set16("93C2", "93C3", "93BC", "93BD")
    e("JMP AVO_HEAP_COALESCE_SCAN")
    out.append(f"ORG {orgs['coalesce_end']:04X}")
    lab("AVO_HEAP_COALESCE_FINISH")
    e("LDA 93E4"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_COALESCE_RETURN")
    write_at("93E0", "93E1", "93E2", "COALESCE_TAIL_LO")
    set_add("93E0", "93E1", "AVO_HEAP_K_1", "AVO_HEAP_K_0")
    call("AVO_HEAP_ADD16", "COALESCE_TAIL_ADDR_ADD")
    set16("93C8", "93C9", "93B8", "93B9")
    e("LDA 93E3"); e("STA 93BA")
    call("AVO_HEAP_WRITE", "COALESCE_TAIL_HI")
    e("JMP AVO_HEAP_COALESCE_RETURN")
    lab("AVO_HEAP_COALESCE_CORRUPT")
    e("LDA AVO_HEAP_K_4"); e("STA 93EC")
    lab("AVO_HEAP_COALESCE_RETURN")
    e("LDA 93DE"); e("STA 93F1")
    e("LDA 93DF"); e("STA 93F2")
    e("JMP 93F0")

    # ------------------------------------------------------------------
    # Free: only an exact payload-start pointer may be freed. A forward scan
    # validates every header before it is trusted.
    # ------------------------------------------------------------------
    out.append(f"ORG {orgs['free']:04X}")
    lab("AVO_HEAP_FREE")
    save_outer()
    # Each free call reports its own outcome; a prior OOM from alloc() must
    # not make a later successful free look like a failed coalescing pass.
    e("LDA K_ZERO"); e("STA 93EC")
    e("LDA 93DC"); e("LDB 93DD"); e("OR"); e("JZ AVO_HEAP_FREE_SUCCESS")
    set16("93B0", "93B1", "93BC", "93BD")
    lab("AVO_HEAP_FREE_SCAN")
    e("LDA 93BC"); e("LDB 93B2"); e("XOR"); e("JZ AVO_HEAP_FREE_CHECK_HIGH_END")
    e("JMP AVO_HEAP_FREE_READ")
    lab("AVO_HEAP_FREE_CHECK_HIGH_END")
    e("LDA 93BD"); e("LDB 93B3"); e("XOR"); e("JZ AVO_HEAP_FREE_INVALID")
    e("JMP AVO_HEAP_FREE_READ")
    lab("AVO_HEAP_FREE_READ")
    read_at_cursor(0, "93BE")
    read_at_cursor(1, "93DA")
    e("LDA 93DA"); e("LDB AVO_HEAP_K_80"); e("AND"); e("STA 93DB")
    e("LDA 93DA"); e("LDB AVO_HEAP_K_7F"); e("AND"); e("STA 93BF")
    set_cmp("93BE", "93BF", "AVO_HEAP_K_3", "AVO_HEAP_K_0")
    call("AVO_HEAP_CMP16", "FREE_MIN_CMP")
    e("LDA 93D9"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_FREE_CORRUPT")
    set_add("93BC", "93BD", "93BE", "93BF")
    call("AVO_HEAP_ADD16", "FREE_NEXT_ADD")
    set16("93C8", "93C9", "93C2", "93C3")
    set_cmp("93B2", "93B3", "93C2", "93C3")
    call("AVO_HEAP_CMP16", "FREE_END_CMP")
    e("LDA 93D9"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_FREE_CORRUPT")
    # exact pointer match against cursor+2
    set_add("93BC", "93BD", "AVO_HEAP_K_2", "AVO_HEAP_K_0")
    call("AVO_HEAP_ADD16", "FREE_PAYLOAD_ADD")
    e("LDA 93C8"); e("LDB 93DC"); e("XOR"); e("JZ AVO_HEAP_FREE_PAYLOAD_LOW")
    e("JMP AVO_HEAP_FREE_ADVANCE")
    lab("AVO_HEAP_FREE_PAYLOAD_LOW")
    e("LDA 93C9"); e("LDB 93DD"); e("XOR"); e("JZ AVO_HEAP_FREE_FOUND")
    lab("AVO_HEAP_FREE_ADVANCE")
    set16("93C2", "93C3", "93BC", "93BD")
    e("JMP AVO_HEAP_FREE_SCAN")
    out.append(f"ORG {orgs['free_tail']:04X}")
    lab("AVO_HEAP_FREE_FOUND")
    e("LDA 93DB"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_FREE_DOUBLE")
    # clear allocated bit in high size byte
    e("LDA 93DA"); e("LDB AVO_HEAP_K_7F"); e("AND"); e("STA 93BA")
    io_addr_from_cursor(1)
    call("AVO_HEAP_WRITE", "FREE_MARK_FREE",
         cont_label="AVO_HEAP_FREE_MARK_FREE_CONT", org_before_cont=orgs["free_mark_cont"])
    call("AVO_HEAP_COALESCE", "FREE_COALESCE")
    e("LDA 93EC"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_FREE_SUCCESS")
    e("JMP AVO_HEAP_FREE_RETURN")
    lab("AVO_HEAP_FREE_SUCCESS")
    e("LDA K_ZERO"); e("STA 93EC")
    restore_outer()
    lab("AVO_HEAP_FREE_DOUBLE")
    e("LDA AVO_HEAP_K_3"); e("STA 93EC"); e("JMP AVO_HEAP_FREE_RETURN")
    lab("AVO_HEAP_FREE_INVALID")
    e("LDA AVO_HEAP_K_2"); e("STA 93EC"); e("JMP AVO_HEAP_FREE_RETURN")
    out.append(f"ORG {orgs['free_return_tail']:04X}")
    lab("AVO_HEAP_FREE_RETURN")
    restore_outer()

    lab("AVO_HEAP_FREE_CORRUPT")
    e("LDA AVO_HEAP_K_4"); e("STA 93EC"); e("JMP AVO_HEAP_FREE_RETURN")

    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # Validate a user pointer as belonging to the payload of an allocated
    # block. The pointer may reference any byte within the payload.
    # ------------------------------------------------------------------
    out.append(f"ORG {orgs['check']:04X}")
    lab("AVO_HEAP_CHECK_PTR")
    # CHECK_PTR is called by READ_PTR/WRITE_PTR and uses leaf arithmetic/I/O
    # helpers. Preserve the wrapper's continuation across those nested calls.
    e("LDA 93F1"); e("STA 93DE")
    e("LDA 93F2"); e("STA 93DF")
    e("LDA K_ZERO"); e("STA 93E6")
    set16("93B0", "93B1", "93BC", "93BD")
    lab("AVO_HEAP_CHECK_SCAN")
    e("LDA 93BC"); e("LDB 93B2"); e("XOR"); e("JZ AVO_HEAP_CHECK_HIGH_END")
    e("JMP AVO_HEAP_CHECK_READ")
    lab("AVO_HEAP_CHECK_HIGH_END")
    e("LDA 93BD"); e("LDB 93B3"); e("XOR"); e("JZ AVO_HEAP_CHECK_RETURN")
    e("JMP AVO_HEAP_CHECK_READ")
    lab("AVO_HEAP_CHECK_READ")
    read_at_cursor(0, "93BE")
    read_at_cursor(1, "93DA")
    e("LDA 93DA"); e("LDB AVO_HEAP_K_80"); e("AND"); e("STA 93DB")
    e("LDA 93DA"); e("LDB AVO_HEAP_K_7F"); e("AND"); e("STA 93BF")
    set_cmp("93BE", "93BF", "AVO_HEAP_K_3", "AVO_HEAP_K_0")
    call("AVO_HEAP_CMP16", "CHECK_MIN_CMP")
    e("LDA 93D9"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_CHECK_CORRUPT")
    set_add("93BC", "93BD", "93BE", "93BF")
    call("AVO_HEAP_ADD16", "CHECK_NEXT_ADD")
    set16("93C8", "93C9", "93C2", "93C3")
    set_cmp("93B2", "93B3", "93C2", "93C3")
    call("AVO_HEAP_CMP16", "CHECK_END_CMP")
    e("LDA 93D9"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_CHECK_CORRUPT")
    # Only live blocks can be dereferenced.
    e("LDA 93DB"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_CHECK_ADVANCE")
    set_add("93BC", "93BD", "AVO_HEAP_K_2", "AVO_HEAP_K_0")
    call("AVO_HEAP_ADD16", "CHECK_PAYLOAD_ADD")
    set_cmp("93DC", "93DD", "93C8", "93C9")
    call("AVO_HEAP_CMP16", "CHECK_PTR_LOWER_CMP",
         cont_label="AVO_HEAP_CHECK_PTR_LOWER_PHASE", org_before_cont=orgs["check_tail"])
    e("LDA 93D9"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_CHECK_ADVANCE")
    # Require next >= pointer+1, so a pointer exactly at end is rejected.
    set_add("93DC", "93DD", "AVO_HEAP_K_1", "AVO_HEAP_K_0")
    call("AVO_HEAP_ADD16", "CHECK_PTR_PLUS_ONE")
    set_cmp("93C2", "93C3", "93C8", "93C9")
    call("AVO_HEAP_CMP16", "CHECK_PTR_UPPER_CMP")
    e("LDA 93D9"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_CHECK_ADVANCE")
    e("LDA K_ONE"); e("STA 93E6"); e("JMP AVO_HEAP_CHECK_RETURN")
    lab("AVO_HEAP_CHECK_ADVANCE")
    set16("93C2", "93C3", "93BC", "93BD")
    e("JMP AVO_HEAP_CHECK_SCAN")
    lab("AVO_HEAP_CHECK_CORRUPT")
    e("LDA AVO_HEAP_K_4"); e("STA 93EC")
    lab("AVO_HEAP_CHECK_RETURN")
    e("LDA 93DE"); e("STA 93F1")
    e("LDA 93DF"); e("STA 93F2")
    e("JMP 93F0")

    # ------------------------------------------------------------------
    # Checked heap pointer read/write wrappers for read_ptr/write_ptr.
    # Input address is 93DC/DD; write value is 93E7; read result is 93BA.
    # ------------------------------------------------------------------
    lab("AVO_HEAP_READ_PTR")
    save_outer()
    call("AVO_HEAP_CHECK_PTR", "READ_PTR_CHECK")
    e("LDA 93E6"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_READ_PTR_INVALID")
    set16("93DC", "93DD", "93B8", "93B9")
    call("AVO_HEAP_READ", "READ_PTR_BYTE")
    e("JMP AVO_HEAP_READ_PTR_RETURN")
    lab("AVO_HEAP_READ_PTR_INVALID")
    e("LDA K_ZERO"); e("STA 93BA")
    lab("AVO_HEAP_READ_PTR_RETURN")
    restore_outer()

    out.append(f"ORG {orgs['ptr_write']:04X}")
    lab("AVO_HEAP_WRITE_PTR")
    save_outer()
    call("AVO_HEAP_CHECK_PTR", "WRITE_PTR_CHECK")
    e("LDA 93E6"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_HEAP_WRITE_PTR_RETURN")
    set16("93DC", "93DD", "93B8", "93B9")
    e("LDA 93E7"); e("STA 93BA")
    call("AVO_HEAP_WRITE", "WRITE_PTR_BYTE")
    lab("AVO_HEAP_WRITE_PTR_RETURN")
    restore_outer()

    # Constants and all self-relocated return-address bytes are placed at the
    # tail of the allocator's reserved ROM window.
    lab("AVO_HEAP_K_0"); out.append("    DB 00")
    lab("AVO_HEAP_K_1"); out.append("    DB 01")
    lab("AVO_HEAP_K_2"); out.append("    DB 02")
    lab("AVO_HEAP_K_3"); out.append("    DB 03")
    lab("AVO_HEAP_K_4"); out.append("    DB 04")
    lab("AVO_HEAP_K_5"); out.append("    DB 05")
    lab("AVO_HEAP_K_20"); out.append("    DB 20")
    lab("AVO_HEAP_K_32"); out.append("    DB 20")
    lab("AVO_HEAP_K_7F"); out.append("    DB 7F")
    lab("AVO_HEAP_K_80"); out.append("    DB 80")

    # Relocation bytes for all calls generated above.
    # These are data operands loaded into 93F1/93F2 or RAM trampoline JMPs.
    # The assembler's labels table is patched by comp.py after assembly.
    for suffix in (
        "READ_RAM_RET", "WRITE_RAM_RET"
    ):
        lab(f"AVO_HEAP_{suffix}_LO"); out.append("    DB 00")
        lab(f"AVO_HEAP_{suffix}_HI"); out.append("    DB 00")
    # Add relocation entries for the RAM trampoline's fixed return targets.
    HEAP_RUNTIME_RELOCS.extend((
        ("AVO_HEAP_READ_RAM_RET_LO", "AVO_HEAP_READ_RAM_RETURN", 0),
        ("AVO_HEAP_READ_RAM_RET_HI", "AVO_HEAP_READ_RAM_RETURN", 1),
        ("AVO_HEAP_WRITE_RAM_RET_LO", "AVO_HEAP_WRITE_RAM_RETURN", 0),
        ("AVO_HEAP_WRITE_RAM_RET_HI", "AVO_HEAP_WRITE_RAM_RETURN", 1),
    ))

    # Emit unique relocation data for every helper callsite.
    for name, target, high in HEAP_RUNTIME_RELOCS[:]:
        if name.endswith("_RET_LO") and name.startswith("AVO_HEAP_") and "RAM" not in name:
            lab(name); out.append("    DB 00")
        elif name.endswith("_RET_HI") and name.startswith("AVO_HEAP_") and "RAM" not in name:
            lab(name); out.append("    DB 00")

    return out