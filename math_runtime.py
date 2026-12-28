#!/usr/bin/env python3
"""Build the AVO Q8.8 and int32 arithmetic, sqrt, and trigonometry runtime."""
from __future__ import annotations
from pathlib import Path



def build_trig_lines() -> list[str]:
    """Table-free Q8.8 sine/cosine using angle reduction and Bhaskara's rational approximation."""
    out = ["ORG 7000"]
    def e(text): out.append("    " + text)
    def lab(text): out.append(text + ":")

    lab("AVO_SIN")
    e("LDA K_ZERO"); e("STA 934A"); e("JMP AVO_TRIG_ENTRY")
    lab("AVO_COS")
    e("LDA K_ONE"); e("STA 934A"); e("JMP AVO_TRIG_ENTRY")

    lab("AVO_TRIG_ENTRY")
    # Preserve the caller's common return trampoline across internal Q8.8 calls.
    for src, dst in (("93F0", "9346"), ("93F1", "9347"), ("93F2", "9348")):
        e(f"LDA {src}"); e(f"STA {dst}")
    e("LDA K_ZERO"); e("STA 9349"); e("STA 934B")  # cosine-shifted, result sign
    e("LDA 9301"); e("LDB K_SIGN_BIT"); e("AND"); e("JN AVO_TRIG_INPUT_NEG")
    e("JMP AVO_TRIG_INPUT_ABS_DONE")
    lab("AVO_TRIG_INPUT_NEG")
    e("LDA K_ONE"); e("STA 934B")
    e("LDA 9300"); e("LDB K_FF"); e("XOR"); e("STA 9300")
    e("LDA 9301"); e("LDB K_FF"); e("XOR"); e("STA 9301")
    e("LDA 9300"); e("LDB K_ONE"); e("ADD"); e("STA 9300")
    e("JZ AVO_TRIG_INPUT_NEG_CARRY"); e("JMP AVO_TRIG_INPUT_ABS_DONE")
    lab("AVO_TRIG_INPUT_NEG_CARRY")
    e("LDA 9301"); e("LDB K_ONE"); e("ADD"); e("STA 9301")
    lab("AVO_TRIG_INPUT_ABS_DONE")
    # cos(x) = sin(|x| + pi/2), so its original input sign is irrelevant.
    e("LDA 934A"); e("LDB K_ONE"); e("SUB"); e("JZ AVO_TRIG_COS_INPUT")
    e("JMP AVO_TRIG_MOD_LOOP")
    lab("AVO_TRIG_COS_INPUT")
    e("LDA K_ZERO"); e("STA 934B")

    # Reduce the unsigned magnitude modulo 2*pi (1608 raw Q8.8 units).
    lab("AVO_TRIG_MOD_LOOP")
    e("LDA 9301"); e("LDB K_PERIOD_HI"); e("SUB"); e("JN AVO_TRIG_MOD_DONE")
    e("JZ AVO_TRIG_MOD_CHECK_LOW"); e("JMP AVO_TRIG_MOD_SUB")
    lab("AVO_TRIG_MOD_CHECK_LOW")
    e("LDA 9300"); e("LDB K_PERIOD_LO"); e("SUB"); e("JN AVO_TRIG_MOD_DONE")
    lab("AVO_TRIG_MOD_SUB")
    e("LDA 9300"); e("LDB K_SIGN_BIT"); e("AND"); e("JN AVO_TRIG_MOD_NO_BORROW")
    e("LDA 9300"); e("LDB K_PERIOD_LO"); e("SUB"); e("JN AVO_TRIG_MOD_HAS_BORROW")
    lab("AVO_TRIG_MOD_NO_BORROW")
    e("LDA K_ZERO"); e("STA 9305"); e("JMP AVO_TRIG_MOD_DO_SUB")
    lab("AVO_TRIG_MOD_HAS_BORROW")
    e("LDA K_ONE"); e("STA 9305")
    lab("AVO_TRIG_MOD_DO_SUB")
    e("LDA 9300"); e("LDB K_PERIOD_LO"); e("SUB"); e("STA 9300")
    e("LDA 9301"); e("LDB K_PERIOD_HI"); e("SUB"); e("STA 9301")
    e("LDA 9305"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_TRIG_MOD_LOOP")
    e("LDA 9301"); e("LDB K_ONE"); e("SUB"); e("STA 9301")
    e("JMP AVO_TRIG_MOD_LOOP")
    lab("AVO_TRIG_MOD_DONE")
    # For cosine, add one quarter-turn exactly once, then reduce again.
    e("LDA 934A"); e("LDB K_ONE"); e("SUB"); e("JZ AVO_TRIG_CHECK_COS_SHIFT")
    e("JMP AVO_TRIG_FOLD")
    lab("AVO_TRIG_CHECK_COS_SHIFT")
    e("LDA 9349"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_TRIG_DO_COS_SHIFT")
    e("JMP AVO_TRIG_FOLD")
    lab("AVO_TRIG_DO_COS_SHIFT")
    e("LDA K_ONE"); e("STA 9349")
    # low-byte carry for angle += 0x0192
    e("LDA 9300"); e("STA 934C")
    e("LDA 9300"); e("LDB K_QUARTER_LO"); e("ADD"); e("STA 9300")
    e("LDA 934C"); e("LDB K_QUARTER_LO"); e("AND"); e("STA 934D")
    e("LDA 934C"); e("LDB K_QUARTER_LO"); e("OR"); e("STA 934E")
    e("LDA 9300"); e("LDB K_FF"); e("XOR"); e("STA 934F")
    e("LDA 934E"); e("LDB 934F"); e("AND"); e("LDB 934D"); e("OR"); e("LDB K_SIGN_BIT"); e("AND"); e("JN AVO_TRIG_COS_LOW_CARRY")
    e("JMP AVO_TRIG_COS_HIGH")
    lab("AVO_TRIG_COS_LOW_CARRY")
    e("LDA 9301"); e("LDB K_ONE"); e("ADD"); e("STA 9301")
    lab("AVO_TRIG_COS_HIGH")
    e("LDA 9301"); e("LDB K_QUARTER_HI"); e("ADD"); e("STA 9301")
    e("JMP AVO_TRIG_MOD_LOOP")

    # Fold [pi,2*pi) into [0,pi] and toggle the output sign.
    lab("AVO_TRIG_FOLD")
    e("LDA 9301"); e("LDB K_PI_HI"); e("SUB"); e("JN AVO_TRIG_FOLD_DONE")
    e("JZ AVO_TRIG_FOLD_CHECK_LOW"); e("JMP AVO_TRIG_DO_FOLD")
    lab("AVO_TRIG_FOLD_CHECK_LOW")
    e("LDA 9300"); e("LDB K_PI_LO"); e("SUB"); e("JN AVO_TRIG_FOLD_DONE")
    e("JZ AVO_TRIG_FOLD_DONE"); e("JMP AVO_TRIG_DO_FOLD")
    lab("AVO_TRIG_DO_FOLD")
    e("LDA 9300"); e("STA 934C")
    e("LDA 9301"); e("STA 934D")
    e("LDA K_PERIOD_LO"); e("LDB 934C"); e("SUB"); e("STA 9300")
    e("LDA 934C"); e("LDB K_SIGN_BIT"); e("AND"); e("JN AVO_TRIG_FOLD_BORROW")
    e("LDA K_PERIOD_LO"); e("LDB 934C"); e("SUB"); e("JN AVO_TRIG_FOLD_BORROW")
    e("LDA K_PERIOD_HI"); e("LDB 934D"); e("SUB"); e("STA 9301"); e("JMP AVO_TRIG_FOLD_SIGN")
    lab("AVO_TRIG_FOLD_BORROW")
    e("LDA K_PERIOD_HI"); e("LDB 934D"); e("SUB"); e("LDB K_ONE"); e("SUB"); e("STA 9301")
    lab("AVO_TRIG_FOLD_SIGN")
    e("LDA 934B"); e("LDB K_ONE"); e("XOR"); e("STA 934B")
    lab("AVO_TRIG_FOLD_DONE")

    # Exact Q8.8 endpoints avoid rational-approximation rounding at 0, pi/2, pi.
    e("LDA 9301"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_TRIG_ZERO_CHECK")
    e("JMP AVO_TRIG_HALF_CHECK")
    lab("AVO_TRIG_ZERO_CHECK")
    e("LDA 9300"); e("LDB K_ZERO"); e("SUB"); e("JZ AVO_TRIG_ZERO")
    e("JMP AVO_TRIG_HALF_CHECK")
    lab("AVO_TRIG_HALF_CHECK")
    e("LDA 9301"); e("LDB K_PI_HALF_HI"); e("SUB"); e("JZ AVO_TRIG_HALF_LOW")
    e("JMP AVO_TRIG_PI_CHECK")
    lab("AVO_TRIG_HALF_LOW")
    e("LDA 9300"); e("LDB K_PI_HALF_LO"); e("SUB"); e("JZ AVO_TRIG_ONE")
    lab("AVO_TRIG_PI_CHECK")
    e("LDA 9301"); e("LDB K_PI_HI"); e("SUB"); e("JZ AVO_TRIG_PI_LOW")
    e("JMP AVO_TRIG_CALCULATE")
    lab("AVO_TRIG_PI_LOW")
    e("LDA 9300"); e("LDB K_PI_LO"); e("SUB"); e("JZ AVO_TRIG_ZERO")
    e("JMP AVO_TRIG_CALCULATE")

    lab("AVO_TRIG_ZERO")
    e("LDA K_ZERO"); e("STA 9304"); e("STA 9305"); e("JMP AVO_TRIG_RETURN")
    lab("AVO_TRIG_ONE")
    e("LDA K_ZERO"); e("STA 9304"); e("LDA K_ONE"); e("STA 9305"); e("JMP AVO_TRIG_APPLY_SIGN")

    lab("AVO_TRIG_CALCULATE")
    # Complement = pi - angle, retaining a positive Q8.8 value.
    e("LDA 9300"); e("STA 934C")
    e("LDA 9301"); e("STA 934D")
    e("LDA K_PI_LO"); e("LDB 934C"); e("SUB"); e("STA 934E")
    e("LDA 934C"); e("LDB K_SIGN_BIT"); e("AND"); e("JN AVO_TRIG_COMP_BORROW")
    e("LDA K_PI_LO"); e("LDB 934C"); e("SUB"); e("JN AVO_TRIG_COMP_BORROW")
    e("LDA K_PI_HI"); e("LDB 934D"); e("SUB"); e("STA 934F"); e("JMP AVO_TRIG_COMP_DONE")
    lab("AVO_TRIG_COMP_BORROW")
    e("LDA K_PI_HI"); e("LDB 934D"); e("SUB"); e("LDB K_ONE"); e("SUB"); e("STA 934F")
    lab("AVO_TRIG_COMP_DONE")
    e("LDA 934C"); e("STA 9300")
    e("LDA 934D"); e("STA 9301")
    e("LDA 934E"); e("STA 9302")
    e("LDA 934F"); e("STA 9303")
    # qmul(angle, pi-angle); nested call returns to the local continuation.
    e("LDA K_JMP_OPCODE"); e("STA 93F0")
    e("LDA AVO_TRIG_MUL_RET_LO"); e("STA 93F1")
    e("LDA AVO_TRIG_MUL_RET_HI"); e("STA 93F2")
    e("JMP AVO_QMUL")
    lab("AVO_TRIG_MUL_CONT")
    e("LDA 9304"); e("STA 9350")
    e("LDA 9305"); e("STA 9351")
    # numerator = 16*p (four unrolled 16-bit shifts)
    e("LDA 9350"); e("STA 9300")
    e("LDA 9351"); e("STA 9301")
    for i in range(4):
        carry=f"AVO_TRIG_NUM_CARRY_{i}"; done=f"AVO_TRIG_NUM_DONE_{i}"
        e("LDA 9300"); e("LDB K_SIGN_BIT"); e("AND"); e(f"JN {carry}")
        e("LDA 9300"); e("LDB 9300"); e("ADD"); e("STA 9300")
        e("LDA 9301"); e("LDB 9301"); e("ADD"); e("STA 9301"); e(f"JMP {done}")
        lab(carry)
        e("LDA 9300"); e("LDB 9300"); e("ADD"); e("STA 9300")
        e("LDA 9301"); e("LDB 9301"); e("ADD"); e("LDB K_ONE"); e("ADD"); e("STA 9301")
        lab(done)
    e("LDA 9300"); e("STA 9352")
    e("LDA 9301"); e("STA 9353")
    # four_p = 4*p (two shifts)
    e("LDA 9350"); e("STA 934C")
    e("LDA 9351"); e("STA 934D")
    for i in range(2):
        carry=f"AVO_TRIG_DEN_CARRY_{i}"; done=f"AVO_TRIG_DEN_DONE_{i}"
        e("LDA 934C"); e("LDB K_SIGN_BIT"); e("AND"); e(f"JN {carry}")
        e("LDA 934C"); e("LDB 934C"); e("ADD"); e("STA 934C")
        e("LDA 934D"); e("LDB 934D"); e("ADD"); e("STA 934D"); e(f"JMP {done}")
        lab(carry)
        e("LDA 934C"); e("LDB 934C"); e("ADD"); e("STA 934C")
        e("LDA 934D"); e("LDB 934D"); e("ADD"); e("LDB K_ONE"); e("ADD"); e("STA 934D")
        lab(done)
    # denominator = 5*pi*pi - 4*p; Q8.8 division returns the ratio.
    e("LDA K_BHASKARA_LO"); e("LDB 934C"); e("SUB"); e("STA 9302")
    e("LDA 934C"); e("LDB K_SIGN_BIT"); e("AND"); e("JN AVO_TRIG_DEN_BORROW")
    e("LDA K_BHASKARA_LO"); e("LDB 934C"); e("SUB"); e("JN AVO_TRIG_DEN_BORROW")
    e("LDA K_BHASKARA_HI"); e("LDB 934D"); e("SUB"); e("STA 9303"); e("JMP AVO_TRIG_DEN_READY")
    lab("AVO_TRIG_DEN_BORROW")
    e("LDA K_BHASKARA_HI"); e("LDB 934D"); e("SUB"); e("LDB K_ONE"); e("SUB"); e("STA 9303")
    lab("AVO_TRIG_DEN_READY")
    e("LDA 9352"); e("STA 9300")
    e("LDA 9353"); e("STA 9301")
    e("LDA K_JMP_OPCODE"); e("STA 93F0")
    e("LDA AVO_TRIG_DIV_RET_LO"); e("STA 93F1")
    e("LDA AVO_TRIG_DIV_RET_HI"); e("STA 93F2")
    e("JMP AVO_QDIV")
    lab("AVO_TRIG_DIV_CONT")
    lab("AVO_TRIG_APPLY_SIGN")
    e("LDA 934B"); e("LDB K_ONE"); e("SUB"); e("JZ AVO_TRIG_NEGATE")
    e("JMP AVO_TRIG_RETURN")
    lab("AVO_TRIG_NEGATE")
    e("LDA 9304"); e("LDB K_FF"); e("XOR"); e("STA 9304")
    e("LDA 9305"); e("LDB K_FF"); e("XOR"); e("STA 9305")
    e("LDA 9304"); e("LDB K_ONE"); e("ADD"); e("STA 9304")
    e("JZ AVO_TRIG_NEGATE_HIGH"); e("JMP AVO_TRIG_RETURN")
    lab("AVO_TRIG_NEGATE_HIGH")
    e("LDA 9305"); e("LDB K_ONE"); e("ADD"); e("STA 9305")
    lab("AVO_TRIG_RETURN")
    # Public trig ABI returns the Q8.8 value in 9302/9303.
    e("LDA 9304"); e("STA 9302")
    e("LDA 9305"); e("STA 9303")
    for src, dst in (("9346", "93F0"), ("9347", "93F1"), ("9348", "93F2")):
        e(f"LDA {src}"); e(f"STA {dst}")
    e("JMP 93F0")
    lab("AVO_TRIG_MUL_RET_LO"); out.append("    DB 00")
    lab("AVO_TRIG_MUL_RET_HI"); out.append("    DB 00")
    lab("AVO_TRIG_DIV_RET_LO"); out.append("    DB 00")
    lab("AVO_TRIG_DIV_RET_HI"); out.append("    DB 00")
    return out



def build_inverse_trig_lines() -> list[str]:
    """Q8.8 atan/atan2 runtime using compact range reduction and Q8.8 primitives."""
    return [
        # The monitor and baseline runtime leave this ROM interval unused.
        # The compiler's final ROM merge verifies that this remains true.
        "AVO_ATAN:",
        "    LDA 93F1", "    STA 9346", "    LDA 93F2", "    STA 9347",
        "    LDA AT_ZERO", "    STA 93EF",
        # Convert the input to an unsigned magnitude and remember its sign.
        "    LDA 9301", "    LDB AT_SIGN", "    AND", "    JN AVO_ATAN_NEG",
        "    LDA AT_ZERO", "    STA 9352", "    LDA 9300", "    STA 9348",
        "    LDA 9301", "    STA 9349", "    JMP AVO_ATAN_ABS_DONE",
        "AVO_ATAN_NEG:",
        "    LDA AT_ONE", "    STA 9352",
        "    LDA 9300", "    LDB AT_FF", "    XOR", "    STA 9348",
        "    LDA 9301", "    LDB AT_FF", "    XOR", "    STA 9349",
        "    LDA 9348", "    LDB AT_ONE", "    ADD", "    STA 9348",
        "    JZ AVO_ATAN_NEG_HIGH", "    JMP AVO_ATAN_ABS_DONE",
        "AVO_ATAN_NEG_HIGH:", "    LDA 9349", "    LDB AT_ONE", "    ADD", "    STA 9349",
        "AVO_ATAN_ABS_DONE:",
        # For |x|>1 use atan(x)=sign(x)*(pi/2-atan(1/|x|)).
        "    LDA 9349", "    LDB AT_ONE", "    SUB", "    JN AVO_ATAN_NO_RECIP",
        "    JZ AVO_ATAN_EXACT_ONE", "    JMP AVO_ATAN_RECIP",
        "AVO_ATAN_EXACT_ONE:",
        "    LDA 9348", "    LDB AT_ZERO", "    SUB", "    JZ AVO_ATAN_NO_RECIP",
        "AVO_ATAN_RECIP:",
        "    LDA 9349", "    LDB AT_SIGN", "    AND", "    JN AVO_ATAN_RECIP_MAX",
        "    LDA AT_Q1_LO", "    STA 9300", "    LDA AT_Q1_HI", "    STA 9301",
        "    LDA 9348", "    STA 9302", "    LDA 9349", "    STA 9303",
        "    LDA AT_JMP", "    STA 93F0", "    LDA AVO_ATAN_QDIV_RET_LO", "    STA 93F1",
        "    LDA AVO_ATAN_QDIV_RET_HI", "    STA 93F2", "AVO_ATAN_JUMP_QDIV: JMP 0000",
        "AVO_ATAN_QDIV_CONT:",
        "    LDA 9304", "    STA 934A", "    LDA 9305", "    STA 934B",
        "    LDA AT_ONE", "    STA 934C", "    JMP AVO_ATAN_RATIO_READY",
        "AVO_ATAN_RECIP_MAX:",
        "    LDA AT_TWO", "    STA 934A", "    LDA AT_ZERO", "    STA 934B",
        "    LDA AT_ONE", "    STA 934C", "    JMP AVO_ATAN_RATIO_READY",
        "AVO_ATAN_NO_RECIP:",
        "    LDA 9348", "    STA 934A", "    LDA 9349", "    STA 934B",
        "    LDA AT_ZERO", "    STA 934C", "    JMP AVO_ATAN_RATIO_READY",
        "AVO_ATAN_RATIO_READY:",
        # diff = 1-ratio; ratio is in [0,1], so its high byte is 0 or 1.
        "    LDA AT_ZERO", "    LDB 934A", "    SUB", "    STA 934D",
        "    LDA 934A", "    LDB AT_ZERO", "    SUB", "    JZ AVO_ATAN_DIFF_LOW_ZERO",
        "    LDA AT_ZERO", "    STA 934E", "    JMP AVO_ATAN_DIFF_READY",
        "AVO_ATAN_DIFF_LOW_ZERO:",
        "    LDA AT_Q1_HI", "    LDB 934B", "    SUB", "    STA 934E",
        "AVO_ATAN_DIFF_READY:",
        # correction = 0.2734375*(1-ratio), using existing Q8.8 multiply.
        "    LDA AT_COEFF_LO", "    STA 9300", "    LDA AT_ZERO", "    STA 9301",
        "    LDA 934D", "    STA 9302", "    LDA 934E", "    STA 9303",
        "    LDA AT_JMP", "    STA 93F0", "    LDA AVO_ATAN_MUL1_RET_LO", "    STA 93F1",
        "    LDA AVO_ATAN_MUL1_RET_HI", "    STA 93F2", "AVO_ATAN_JUMP_QMUL1: JMP 0000",
        "AVO_ATAN_MUL1_CONT:",
        # term = pi/4 + correction. The sum is in [0x00C9,0x010F].
        "    LDA AT_PI4_LO", "    LDB 9304", "    ADD", "    STA 934F",
        "    LDA 934F", "    LDB AT_SIGN", "    AND", "    JN AVO_ATAN_TERM_NO_CARRY",
        "    LDA AT_ONE", "    STA 9350", "    JMP AVO_ATAN_TERM_READY",
        "AVO_ATAN_TERM_NO_CARRY:", "    LDA AT_ZERO", "    STA 9350",
        "AVO_ATAN_TERM_READY:",
        # result = ratio*term.
        "    LDA 934A", "    STA 9300", "    LDA 934B", "    STA 9301",
        "    LDA 934F", "    STA 9302", "    LDA 9350", "    STA 9303",
        "    LDA AT_JMP", "    STA 93F0", "    LDA AVO_ATAN_MUL2_RET_LO", "    STA 93F1",
        "    LDA AVO_ATAN_MUL2_RET_HI", "    STA 93F2", "AVO_ATAN_JUMP_QMUL2: JMP 0000",
        "AVO_ATAN_MUL2_CONT:",
        # Apply the reciprocal complement if needed. atan(1) stays on the
        # direct branch, avoiding an unnecessary reciprocal round trip.
        "    LDA 934C", "    LDB AT_ZERO", "    SUB", "    JZ AVO_ATAN_SIGN",
        # For result<=pi/4, pi/2-result has at most a low-byte borrow.
        "    LDA 9304", "    LDB AT_SIGN", "    AND", "    JZ AVO_ATAN_PI2_NO_BORROW",
        "    LDA 9304", "    LDB AT_PI2_LO", "    SUB", "    JN AVO_ATAN_PI2_NO_BORROW",
        "    JZ AVO_ATAN_PI2_NO_BORROW", "    JMP AVO_ATAN_PI2_BORROW",
        "AVO_ATAN_PI2_NO_BORROW:",
        "    LDA AT_PI2_LO", "    LDB 9304", "    SUB", "    STA 9304",
        "    LDA AT_PI2_HI", "    LDB 9305", "    SUB", "    STA 9305", "    JMP AVO_ATAN_SIGN",
        "AVO_ATAN_PI2_BORROW:",
        "    LDA AT_PI2_LO", "    LDB 9304", "    SUB", "    STA 9304",
        "    LDA AT_ZERO", "    STA 9305", "    JMP AVO_ATAN_SIGN",
        "AVO_ATAN_SIGN:",
        "    LDA 9352", "    LDB AT_ZERO", "    SUB", "    JZ AVO_ATAN_RETURN",
        "    LDA 9304", "    LDB AT_FF", "    XOR", "    STA 9304",
        "    LDA 9305", "    LDB AT_FF", "    XOR", "    STA 9305",
        "    LDA 9304", "    LDB AT_ONE", "    ADD", "    STA 9304",
        "    JZ AVO_ATAN_NEGATE_HIGH", "    JMP AVO_ATAN_RETURN",
        "AVO_ATAN_NEGATE_HIGH:", "    LDA 9305", "    LDB AT_ONE", "    ADD", "    STA 9305",
        "AVO_ATAN_RETURN:",
        "    LDA 9346", "    STA 93F1", "    LDA 9347", "    STA 93F2", "    JMP 93F0",
        "AVO_ATAN_QDIV_RET_LO: DB 00", "AVO_ATAN_QDIV_RET_HI: DB 00",
        "AVO_ATAN_MUL1_RET_LO: DB 00", "AVO_ATAN_MUL1_RET_HI: DB 00",
        "AVO_ATAN_MUL2_RET_LO: DB 00", "AVO_ATAN_MUL2_RET_HI: DB 00",

        # atan2(y,x): use the smaller/larger magnitude ratio, then reconstruct
        # the quadrant. Inputs y=9300/01, x=9302/03; output=9304/05.
        "AVO_ATAN2:",
        "    LDA 93F1", "    STA 9355", "    LDA 93F2", "    STA 9356",
        "    LDA AT_ZERO", "    STA 93EF", "    STA 9357",
        # y magnitude and sign bit 1 in flags.
        "    LDA 9301", "    LDB AT_SIGN", "    AND", "    JN AVO_ATAN2_Y_NEG",
        "    LDA 9300", "    STA 935A", "    LDA 9301", "    STA 935B", "    JMP AVO_ATAN2_Y_ABS_READY",
        "AVO_ATAN2_Y_NEG:",
        "    LDA AT_TWO", "    STA 9357",
        "    LDA 9300", "    LDB AT_FF", "    XOR", "    STA 935A",
        "    LDA 9301", "    LDB AT_FF", "    XOR", "    STA 935B",
        "    LDA 935A", "    LDB AT_ONE", "    ADD", "    STA 935A",
        "    JZ AVO_ATAN2_Y_NEG_HIGH", "    JMP AVO_ATAN2_Y_ABS_READY",
        "AVO_ATAN2_Y_NEG_HIGH:", "    LDA 935B", "    LDB AT_ONE", "    ADD", "    STA 935B",
        "AVO_ATAN2_Y_ABS_READY:",
        "    LDA 935B", "    LDB AT_SIGN", "    AND", "    JZ AVO_ATAN2_X_SIGN",
        "    LDA AT_FF", "    STA 935A", "    LDA AT_7F", "    STA 935B",
        "AVO_ATAN2_X_SIGN:",
        # x magnitude and sign bit 0.
        "    LDA 9303", "    LDB AT_SIGN", "    AND", "    JN AVO_ATAN2_X_NEG",
        "    LDA 9302", "    STA 9358", "    LDA 9303", "    STA 9359", "    JMP AVO_ATAN2_X_ABS_READY",
        "AVO_ATAN2_X_NEG:",
        "    LDA 9357", "    LDB AT_ONE", "    OR", "    STA 9357",
        "    LDA 9302", "    LDB AT_FF", "    XOR", "    STA 9358",
        "    LDA 9303", "    LDB AT_FF", "    XOR", "    STA 9359",
        "    LDA 9358", "    LDB AT_ONE", "    ADD", "    STA 9358",
        "    JZ AVO_ATAN2_X_NEG_HIGH", "    JMP AVO_ATAN2_X_ABS_READY",
        "AVO_ATAN2_X_NEG_HIGH:", "    LDA 9359", "    LDB AT_ONE", "    ADD", "    STA 9359",
        "AVO_ATAN2_X_ABS_READY:",
        "    LDA 9359", "    LDB AT_SIGN", "    AND", "    JZ AVO_ATAN2_ZERO_CHECK",
        "    LDA AT_FF", "    STA 9358", "    LDA AT_7F", "    STA 9359",
        "AVO_ATAN2_ZERO_CHECK:",
        "    LDA 9358", "    LDB 9359", "    OR", "    LDB 935A", "    OR", "    LDB 935B", "    OR",
        "    JZ AVO_ATAN2_ORIGIN",
        # Compare unsigned magnitudes xabs and yabs (each <=0x8000).
        "    LDA 9359", "    LDB AT_SIGN", "    AND", "    JN AVO_ATAN2_X_HI_80",
        "    LDA 935B", "    LDB AT_SIGN", "    AND", "    JN AVO_ATAN2_Y_GREATER",
        "    LDA 9359", "    LDB 935B", "    SUB", "    JN AVO_ATAN2_Y_GREATER",
        "    JZ AVO_ATAN2_COMPARE_LOW", "    JMP AVO_ATAN2_X_GREATER",
        "AVO_ATAN2_X_HI_80:",
        "    LDA 935B", "    LDB AT_SIGN", "    AND", "    JZ AVO_ATAN2_X_GREATER",
        "    JMP AVO_ATAN2_COMPARE_LOW",
        "AVO_ATAN2_COMPARE_LOW:",
        "    LDA 9358", "    LDB AT_SIGN", "    AND", "    JN AVO_ATAN2_X_LOW_MSB",
        "    LDA 935A", "    LDB AT_SIGN", "    AND", "    JN AVO_ATAN2_Y_GREATER",
        "    JMP AVO_ATAN2_LOW_SIGNED",
        "AVO_ATAN2_X_LOW_MSB:",
        "    LDA 935A", "    LDB AT_SIGN", "    AND", "    JZ AVO_ATAN2_X_GREATER",
        "AVO_ATAN2_LOW_SIGNED:",
        "    LDA 9358", "    LDB 935A", "    SUB", "    JN AVO_ATAN2_Y_GREATER",
        "    JMP AVO_ATAN2_X_GREATER",
        # |y|<=|x|: atan(|y|/|x|), then pi-angle when x<0.
        "AVO_ATAN2_X_GREATER:",
        "    LDA 935A", "    STA 9300", "    LDA 935B", "    STA 9301",
        "    LDA 9358", "    STA 9302", "    LDA 9359", "    STA 9303",
        "    LDA AT_JMP", "    STA 93F0", "    LDA AVO_ATAN2_QDIV_RET_LO", "    STA 93F1",
        "    LDA AVO_ATAN2_QDIV_RET_HI", "    STA 93F2", "AVO_ATAN2_JUMP_QDIV: JMP 0000",
        "AVO_ATAN2_QDIV_CONT:",
        "    LDA 9304", "    STA 9300", "    LDA 9305", "    STA 9301",
        "    LDA AT_JMP", "    STA 93F0", "    LDA AVO_ATAN2_ATAN_RET_LO", "    STA 93F1",
        "    LDA AVO_ATAN2_ATAN_RET_HI", "    STA 93F2", "AVO_ATAN2_JUMP_ATAN: JMP 0000",
        "AVO_ATAN2_ATAN_CONT:",
        "    LDA 9304", "    STA 935C", "    LDA 9305", "    STA 935D",
        "    LDA 9357", "    LDB AT_ONE", "    AND", "    JZ AVO_ATAN2_X_GREATER_READY",
        # pi-base; base is in [0,pi/4].
        "    LDA 935C", "    LDB AT_SIGN", "    AND", "    JN AVO_ATAN2_PI_BORROW",
        "    LDA 935C", "    LDB AT_PI_LO", "    SUB", "    JN AVO_ATAN2_PI_NO_BORROW",
        "    JZ AVO_ATAN2_PI_NO_BORROW", "    JMP AVO_ATAN2_PI_BORROW",
        "AVO_ATAN2_PI_NO_BORROW:",
        "    LDA AT_PI_LO", "    LDB 935C", "    SUB", "    STA 935C",
        "    LDA AT_PI_HI", "    STA 935D", "    JMP AVO_ATAN2_X_GREATER_READY",
        "AVO_ATAN2_PI_BORROW:",
        "    LDA AT_PI_LO", "    LDB 935C", "    SUB", "    STA 935C",
        "    LDA AT_PI_HI", "    LDB AT_ONE", "    SUB", "    STA 935D", "    JMP AVO_ATAN2_X_GREATER_READY",
        "AVO_ATAN2_X_GREATER_READY:",
        "    LDA 935C", "    STA 9304", "    LDA 935D", "    STA 9305", "    JMP AVO_ATAN2_SIGN_Y",
        # |y|>|x|: pi/2-atan(|x|/|y|); when x<0 use pi/2+base.
        "AVO_ATAN2_Y_GREATER:",
        "    LDA 9358", "    STA 9300", "    LDA 9359", "    STA 9301",
        "    LDA 935A", "    STA 9302", "    LDA 935B", "    STA 9303",
        "    LDA AT_JMP", "    STA 93F0", "    LDA AVO_ATAN2_YDIV_RET_LO", "    STA 93F1",
        "    LDA AVO_ATAN2_YDIV_RET_HI", "    STA 93F2", "AVO_ATAN2_JUMP_YDIV: JMP 0000",
        "AVO_ATAN2_YDIV_CONT:",
        "    LDA 9304", "    STA 9300", "    LDA 9305", "    STA 9301",
        "    LDA AT_JMP", "    STA 93F0", "    LDA AVO_ATAN2_YATAN_RET_LO", "    STA 93F1",
        "    LDA AVO_ATAN2_YATAN_RET_HI", "    STA 93F2", "AVO_ATAN2_JUMP_YATAN: JMP 0000",
        "AVO_ATAN2_YATAN_CONT:",
        "    LDA 9304", "    STA 935C", "    LDA 9305", "    STA 935D",
        "    LDA 9357", "    LDB AT_ONE", "    AND", "    JZ AVO_ATAN2_HALF_MINUS",
        "    JMP AVO_ATAN2_HALF_PLUS",
        # pi/2-base; test the unsigned borrow for low-byte constant 0x92.
        "AVO_ATAN2_HALF_MINUS:",
        "    LDA 935C", "    LDB AT_SIGN", "    AND", "    JZ AVO_ATAN2_HALF_NO_BORROW",
        "    LDA 935C", "    LDB AT_PI2_LO", "    SUB", "    JN AVO_ATAN2_HALF_NO_BORROW",
        "    JZ AVO_ATAN2_HALF_NO_BORROW", "    JMP AVO_ATAN2_HALF_BORROW",
        "AVO_ATAN2_HALF_NO_BORROW:",
        "    LDA AT_PI2_LO", "    LDB 935C", "    SUB", "    STA 935C",
        "    LDA AT_PI2_HI", "    STA 935D", "    JMP AVO_ATAN2_HALF_READY",
        "AVO_ATAN2_HALF_BORROW:",
        "    LDA AT_PI2_LO", "    LDB 935C", "    SUB", "    STA 935C",
        "    LDA AT_ZERO", "    STA 935D", "    JMP AVO_ATAN2_HALF_READY",
        "AVO_ATAN2_HALF_PLUS:",
        "    LDA AT_PI2_LO", "    LDB 935C", "    ADD", "    STA 935C",
        "    LDA 935C", "    LDB AT_SIGN", "    AND", "    JN AVO_ATAN2_HALF_PLUS_NO_CARRY",
        "    LDA AT_TWO", "    STA 935D", "    JMP AVO_ATAN2_HALF_READY",
        "AVO_ATAN2_HALF_PLUS_NO_CARRY:",
        "    LDA AT_ONE", "    STA 935D",
        "AVO_ATAN2_HALF_READY:",
        "    LDA 935C", "    STA 9304", "    LDA 935D", "    STA 9305",
        "AVO_ATAN2_SIGN_Y:",
        "    LDA 9357", "    LDB AT_TWO", "    AND", "    JZ AVO_ATAN2_RETURN",
        "    LDA 9304", "    LDB AT_FF", "    XOR", "    STA 9304",
        "    LDA 9305", "    LDB AT_FF", "    XOR", "    STA 9305",
        "    LDA 9304", "    LDB AT_ONE", "    ADD", "    STA 9304",
        "    JZ AVO_ATAN2_NEG_HIGH", "    JMP AVO_ATAN2_RETURN",
        "AVO_ATAN2_NEG_HIGH:", "    LDA 9305", "    LDB AT_ONE", "    ADD", "    STA 9305",
        "    JMP AVO_ATAN2_RETURN",
        "AVO_ATAN2_ORIGIN:",
        "    LDA AT_ZERO", "    STA 9304", "    STA 9305", "    LDA AT_TWO", "    STA 93EF",
        "AVO_ATAN2_RETURN:",
        "    LDA 9355", "    STA 93F1", "    LDA 9356", "    STA 93F2", "    JMP 93F0",
        "AVO_ATAN2_QDIV_RET_LO: DB 00", "AVO_ATAN2_QDIV_RET_HI: DB 00",
        "AVO_ATAN2_ATAN_RET_LO: DB 00", "AVO_ATAN2_ATAN_RET_HI: DB 00",
        "AVO_ATAN2_YDIV_RET_LO: DB 00", "AVO_ATAN2_YDIV_RET_HI: DB 00",
        "AVO_ATAN2_YATAN_RET_LO: DB 00", "AVO_ATAN2_YATAN_RET_HI: DB 00",
        "AT_ZERO: DB 00", "AT_ONE: DB 01", "AT_TWO: DB 02", "AT_FF: DB FF",
        "AT_SIGN: DB 80", "AT_7F: DB 7F", "AT_JMP: DB C0", "AT_Q1_LO: DB 00", "AT_Q1_HI: DB 01",
        "AT_COEFF_LO: DB 46", "AT_PI4_LO: DB C9", "AT_PI2_LO: DB 92", "AT_PI2_HI: DB 01",
        "AT_PI_LO: DB 24", "AT_PI_HI: DB 03",
    ]

def build_runtime_source() -> str:
    lines = [
        "; AVO Lang Q8.8 math runtime v0.4 (table-free trig)",
        "; qmul/qdiv ABI: operands at 9300-9303; signed result at 9304-9305",
        "; trig ABI: input at 9300-9301; signed result at 9302-9303",
        "; shared return JMP at 93F0-93F2; trig is algorithmic and table-free",
        *build_trig_lines(),
        "ORG 5000",
        "AVO_QMUL:",
        "    ; copy inputs and record the sign of the final result",
        "    LDA 9300",
        "    STA 930A",
        "    LDA 9301",
        "    STA 930B",
        "    LDA 9302",
        "    STA 930C",
        "    LDA 9303",
        "    STA 930D",
        "    LDA K_ZERO",
        "    STA 9306",
        "    LDA 930B",
        "    LDB K_SIGN_BIT",
        "    AND",
        "    JN AVO_QMUL_NEG_A",
        "    JMP AVO_QMUL_CHECK_B",
        "AVO_QMUL_NEG_A:",
        "    LDA 9306",
        "    LDB K_ONE",
        "    XOR",
        "    STA 9306",
        "    LDA 930A",
        "    LDB K_FF",
        "    XOR",
        "    STA 930A",
        "    LDA 930B",
        "    LDB K_FF",
        "    XOR",
        "    STA 930B",
        "    LDA 930A",
        "    LDB K_ONE",
        "    ADD",
        "    STA 930A",
        "    JZ AVO_QMUL_NEG_A_HI",
        "    JMP AVO_QMUL_CHECK_B",
        "AVO_QMUL_NEG_A_HI:",
        "    LDA 930B",
        "    LDB K_ONE",
        "    ADD",
        "    STA 930B",
        "AVO_QMUL_CHECK_B:",
        "    LDA 930D",
        "    LDB K_SIGN_BIT",
        "    AND",
        "    JN AVO_QMUL_NEG_B",
        "    JMP AVO_QMUL_START",
        "AVO_QMUL_NEG_B:",
        "    LDA 9306",
        "    LDB K_ONE",
        "    XOR",
        "    STA 9306",
        "    LDA 930C",
        "    LDB K_FF",
        "    XOR",
        "    STA 930C",
        "    LDA 930D",
        "    LDB K_FF",
        "    XOR",
        "    STA 930D",
        "    LDA 930C",
        "    LDB K_ONE",
        "    ADD",
        "    STA 930C",
        "    JZ AVO_QMUL_NEG_B_HI",
        "    JMP AVO_QMUL_START",
        "AVO_QMUL_NEG_B_HI:",
        "    LDA 930D",
        "    LDB K_ONE",
        "    ADD",
        "    STA 930D",
        "AVO_QMUL_START:",
    ]

    # Each partial product is a shift/add 8x8 multiply, unrolled over bit masks.
    # Shared temporary: M=9310/11, multiplier=9312, accumulator=9313/14.
    def mul8_block(xaddr: int, yaddr: int, outaddr: int, suffix: str):
        def e(x): lines.append("    " + x)
        e(f"LDA {xaddr:04X}"); e("STA 9310")
        e("LDA K_ZERO"); e("STA 9311")
        e(f"LDA {yaddr:04X}"); e("STA 9312")
        e("LDA K_ZERO"); e("STA 9313"); e("STA 9314")
        for bit, mask in enumerate((1,2,4,8,16,32,64,128)):
            skip=f"AVO_MUL8_{suffix}_SKIP_{bit}"
            done=f"AVO_MUL8_{suffix}_ADD_DONE_{bit}"
            e("LDA 9312"); e(f"LDB K_MASK_{bit}"); e("AND"); e(f"JZ {skip}")
            # low-byte sum and carry-out bit
            e("LDA 9313"); e("LDB 9310"); e("ADD"); e("STA 9315")
            e("LDA 9313"); e("LDB 9310"); e("AND"); e("STA 9316")
            e("LDA 9313"); e("LDB 9310"); e("OR"); e("STA 9317")
            e("LDA 9315"); e("LDB K_FF"); e("XOR"); e("STA 9318")
            e("LDA 9317"); e("LDB 9318"); e("AND"); e("LDB 9316"); e("OR"); e("LDB K_SIGN_BIT"); e("AND"); e(f"JN AVO_MUL8_{suffix}_CARRY_{bit}")
            e("LDA 9315"); e("STA 9313")
            e("LDA 9314"); e("LDB 9311"); e("ADD"); e("STA 9314"); e(f"JMP {done}")
            e(f"AVO_MUL8_{suffix}_CARRY_{bit}:")
            e("LDA 9315"); e("STA 9313")
            e("LDA 9314"); e("LDB 9311"); e("ADD"); e("LDB K_ONE"); e("ADD"); e("STA 9314")
            e(f"{done}:")
            e(f"{skip}:")
            if bit != 7:
                # Shift the 16-bit multiplicand left, carrying bit 7 of low into high.
                e("LDA 9310"); e("LDB K_SIGN_BIT"); e("AND"); e(f"JN AVO_MUL8_{suffix}_SHIFT_CARRY_{bit}")
                e("LDA 9310"); e("LDB 9310"); e("ADD"); e("STA 9310")
                e("LDA 9311"); e("LDB 9311"); e("ADD"); e("STA 9311")
                e(f"JMP AVO_MUL8_{suffix}_SHIFT_DONE_{bit}")
                e(f"AVO_MUL8_{suffix}_SHIFT_CARRY_{bit}:")
                e("LDA 9310"); e("LDB 9310"); e("ADD"); e("STA 9310")
                e("LDA 9311"); e("LDB 9311"); e("ADD"); e("LDB K_ONE"); e("ADD"); e("STA 9311")
                e(f"AVO_MUL8_{suffix}_SHIFT_DONE_{bit}:")
        lines.extend([f"    LDA 9313", f"    STA {outaddr:04X}", f"    LDA 9314", f"    STA {outaddr+1:04X}"])

    # Four byte partial products: A0*B0, A0*B1, A1*B0, A1*B1.
    mul8_block(0x930A, 0x930C, 0x931A, "P0")
    mul8_block(0x930A, 0x930D, 0x931C, "P1")
    mul8_block(0x930B, 0x930C, 0x931E, "P2")
    mul8_block(0x930B, 0x930D, 0x9320, "P3")

    # Q8.8 result = (A0*B0 >> 8) + A0*B1 + A1*B0 + (A1*B1 << 8), modulo 16 bits.
    # Initialize result with the high byte of P0.
    lines.extend([
        "    LDA 931B", "    STA 9304", "    LDA K_ZERO", "    STA 9305",
    ])
    def add16_to_result(src_lo: int, src_hi: int, suffix: str):
        lines.extend([
            f"    LDA 9304", f"    LDB {src_lo:04X}", "    ADD", "    STA 9322",
            f"    LDA 9304", f"    LDB {src_lo:04X}", "    AND", "    STA 9323",
            f"    LDA 9304", f"    LDB {src_lo:04X}", "    OR", "    STA 9324",
            "    LDA 9322", "    LDB K_FF", "    XOR", "    STA 9325",
            "    LDA 9324", "    LDB 9325", "    AND", "    LDB 9323", "    OR", "    LDB K_SIGN_BIT", "    AND",
            f"    JN AVO_QMUL_ADD_CARRY_{suffix}",
            "    LDA 9322", "    STA 9304", "    LDA 9305", f"    LDB {src_hi:04X}", "    ADD", "    STA 9305",
            f"    JMP AVO_QMUL_ADD_DONE_{suffix}",
            f"AVO_QMUL_ADD_CARRY_{suffix}:",
            "    LDA 9322", "    STA 9304", "    LDA 9305", f"    LDB {src_hi:04X}", "    ADD", "    LDB K_ONE", "    ADD", "    STA 9305",
            f"AVO_QMUL_ADD_DONE_{suffix}:",
        ])
    add16_to_result(0x931C,0x931D,"P1")
    add16_to_result(0x931E,0x931F,"P2")
    # Add P3 low byte to the high result byte.
    lines.extend(["    LDA 9305", "    LDB 9320", "    ADD", "    STA 9305"])
    # Apply sign if exactly one operand was negative.
    lines.extend([
        "    LDA 9306", "    LDB K_ONE", "    SUB", "    JZ AVO_QMUL_NEGATE",
        "    JMP AVO_QMUL_RETURN", "AVO_QMUL_NEGATE:",
        "    LDA 9304", "    LDB K_FF", "    XOR", "    STA 9304",
        "    LDA 9305", "    LDB K_FF", "    XOR", "    STA 9305",
        "    LDA 9304", "    LDB K_ONE", "    ADD", "    STA 9304",
        "    JZ AVO_QMUL_NEGATE_HI", "    JMP AVO_QMUL_RETURN",
        "AVO_QMUL_NEGATE_HI:", "    LDA 9305", "    LDB K_ONE", "    ADD", "    STA 9305",
        "AVO_QMUL_RETURN:", "    JMP 93F0",
        "AVO_TRIG_CONSTANTS:",
        "K_ZERO: DB 00", "K_ONE: DB 01", "K_FF: DB FF", "K_SIGN_BIT: DB 80",
        "K_PERIOD_LO: DB 48", "K_PERIOD_HI: DB 06",
        "K_PI_LO: DB 24", "K_PI_HI: DB 03",
        "K_PI_HALF_LO: DB 92", "K_PI_HALF_HI: DB 01",
        "K_QUARTER_LO: DB 92", "K_QUARTER_HI: DB 01",
        "K_BHASKARA_LO: DB 59", "K_BHASKARA_HI: DB 31",
        "K_LDA_OPCODE: DB 80", "K_JMP_OPCODE: DB C0",
        "K_MASK_0: DB 01", "K_MASK_1: DB 02", "K_MASK_2: DB 04", "K_MASK_3: DB 08",
        "K_MASK_4: DB 10", "K_MASK_5: DB 20", "K_MASK_6: DB 40", "K_MASK_7: DB 80", "K_LOW7F: DB 7F", "K_18: DB 18", "K_TWO: DB 02", "K_08: DB 08", "K_10: DB 10",

    ])
    # 16-bit Q8.8 division implemented as 24-bit restoring long division.
    # Inputs: signed Q8.8 at 9300/01 and 9302/03. Result: 9304/05.
    # 93EF is status (0=OK, 1=divide by zero). Uses scratch 930A..9344.
    lines.extend(["ORG 2400", "AVO_QDIV:"])
    div_lines = []
    def d(x): div_lines.append("    " + x if not x.endswith(":") else x)
    def cmp_u8(a, b, lt, eq, gt, prefix):
        same = f"AVO_QDIV_{prefix}_MSB_SAME"
        d(f"LDA {a:04X}"); d("LDB K_SIGN_BIT"); d("AND"); d("STA 9343")
        d(f"LDA {b:04X}"); d("LDB K_SIGN_BIT"); d("AND"); d("STA 9344")
        d("LDA 9343"); d("LDB 9344"); d("XOR"); d(f"JZ {same}")
        d("LDA 9343"); d("LDB K_ZERO"); d("SUB"); d(f"JN {gt}"); d(f"JMP {lt}")
        d(f"{same}:")
        d(f"LDA {a:04X}"); d("LDB K_LOW7F"); d("AND"); d("STA 9343")
        d(f"LDA {b:04X}"); d("LDB K_LOW7F"); d("AND"); d("STA 9344")
        d("LDA 9343"); d("LDB 9344"); d("SUB"); d(f"JN {lt}"); d(f"JZ {eq}"); d(f"JMP {gt}")
    div_lines.extend([
        "    LDA K_ZERO", "    STA 93EF",
        "    LDA 9302", "    LDB 9303", "    OR", "    JZ AVO_QDIV_ZERO",
        "    LDA 9300", "    STA 930A", "    LDA 9301", "    STA 930B",
        "    LDA K_ZERO", "    STA 9306",
        "    LDA 930B", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_QDIV_NEG_A",
        "    JMP AVO_QDIV_COPY_B",
        "AVO_QDIV_NEG_A:",
        "    LDA K_ONE", "    STA 9306",
        "    LDA 930A", "    LDB K_FF", "    XOR", "    STA 930A",
        "    LDA 930B", "    LDB K_FF", "    XOR", "    STA 930B",
        "    LDA 930A", "    LDB K_ONE", "    ADD", "    STA 930A",
        "    JZ AVO_QDIV_NEG_A_HI", "    JMP AVO_QDIV_COPY_B",
        "AVO_QDIV_NEG_A_HI:", "    LDA 930B", "    LDB K_ONE", "    ADD", "    STA 930B",
        "AVO_QDIV_COPY_B:",
        "    LDA 9302", "    STA 930C", "    LDA 9303", "    STA 930D",
        "    LDA 930D", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_QDIV_NEG_B",
        "    JMP AVO_QDIV_INIT",
        "AVO_QDIV_NEG_B:",
        "    LDA 9306", "    LDB K_ONE", "    XOR", "    STA 9306",
        "    LDA 930C", "    LDB K_FF", "    XOR", "    STA 930C",
        "    LDA 930D", "    LDB K_FF", "    XOR", "    STA 930D",
        "    LDA 930C", "    LDB K_ONE", "    ADD", "    STA 930C",
        "    JZ AVO_QDIV_NEG_B_HI", "    JMP AVO_QDIV_INIT",
        "AVO_QDIV_NEG_B_HI:", "    LDA 930D", "    LDB K_ONE", "    ADD", "    STA 930D",
        "AVO_QDIV_INIT:",
        "    LDA K_ZERO", "    STA 9330", "    LDA 930A", "    STA 9331", "    LDA 930B", "    STA 9332",
        "    LDA K_ZERO", "    STA 9333", "    STA 9334", "    STA 9335", "    STA 9336", "    STA 9337",
        "    LDA K_18", "    STA 9338",
        "AVO_QDIV_LOOP:",
        # Save next numerator bit (old N2 bit 7), then shift numerator left.
        "    LDA 9332", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_QDIV_NBIT_ONE",
        "    LDA K_ZERO", "    STA 9339", "    JMP AVO_QDIV_NBIT_DONE",
        "AVO_QDIV_NBIT_ONE:", "    LDA K_ONE", "    STA 9339",
        "AVO_QDIV_NBIT_DONE:",
        "    LDA 9330", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_QDIV_N0_CARRY",
        "    LDA K_ZERO", "    STA 933A", "    JMP AVO_QDIV_N0_CARRY_DONE",
        "AVO_QDIV_N0_CARRY:", "    LDA K_ONE", "    STA 933A",
        "AVO_QDIV_N0_CARRY_DONE:",
        "    LDA 9331", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_QDIV_N1_CARRY",
        "    LDA K_ZERO", "    STA 933B", "    JMP AVO_QDIV_N1_CARRY_DONE",
        "AVO_QDIV_N1_CARRY:", "    LDA K_ONE", "    STA 933B",
        "AVO_QDIV_N1_CARRY_DONE:",
        "    LDA 9330", "    LDB 9330", "    ADD", "    STA 9330",
        "    LDA 9331", "    LDB 9331", "    ADD", "    STA 9331",
        "    LDA 933A", "    LDB K_ONE", "    SUB", "    JZ AVO_QDIV_ADD_N1_CARRY", "    JMP AVO_QDIV_N1_SHIFTED",
        "AVO_QDIV_ADD_N1_CARRY:", "    LDA 9331", "    LDB K_ONE", "    ADD", "    STA 9331",
        "AVO_QDIV_N1_SHIFTED:",
        "    LDA 9332", "    LDB 9332", "    ADD", "    STA 9332",
        "    LDA 933B", "    LDB K_ONE", "    SUB", "    JZ AVO_QDIV_ADD_N2_CARRY", "    JMP AVO_QDIV_N2_SHIFTED",
        "AVO_QDIV_ADD_N2_CARRY:", "    LDA 9332", "    LDB K_ONE", "    ADD", "    STA 9332",
        "AVO_QDIV_N2_SHIFTED:",
        # Shift the 16-bit remainder left, bringing in the next numerator bit.
        "    LDA 9333", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_QDIV_R_CARRY",
        "    LDA K_ZERO", "    STA 933C", "    JMP AVO_QDIV_R_CARRY_DONE",
        "AVO_QDIV_R_CARRY:", "    LDA K_ONE", "    STA 933C",
        "AVO_QDIV_R_CARRY_DONE:",
        "    LDA 9333", "    LDB 9333", "    ADD", "    STA 9333",
        "    LDA 9339", "    LDB K_ONE", "    SUB", "    JZ AVO_QDIV_ADD_INPUT_BIT", "    JMP AVO_QDIV_INPUT_DONE",
        "AVO_QDIV_ADD_INPUT_BIT:", "    LDA 9333", "    LDB K_ONE", "    ADD", "    STA 9333",
        "AVO_QDIV_INPUT_DONE:",
        "    LDA 9334", "    LDB 9334", "    ADD", "    STA 9334",
        "    LDA 933C", "    LDB K_ONE", "    SUB", "    JZ AVO_QDIV_ADD_R_CARRY", "    JMP AVO_QDIV_R_SHIFTED",
        "AVO_QDIV_ADD_R_CARRY:", "    LDA 9334", "    LDB K_ONE", "    ADD", "    STA 9334",
        "AVO_QDIV_R_SHIFTED:",
    ])
    cmp_u8(0x9334, 0x930D, "AVO_QDIV_REM_LT", "AVO_QDIV_COMPARE_LOW", "AVO_QDIV_SUBTRACT", "HIGH")
    div_lines.extend(["AVO_QDIV_COMPARE_LOW:"])
    cmp_u8(0x9333, 0x930C, "AVO_QDIV_REM_LT", "AVO_QDIV_SUBTRACT", "AVO_QDIV_SUBTRACT", "LOW")
    div_lines.extend([
        "AVO_QDIV_SUBTRACT:",
        "    LDA 9333", "    LDB 930C", "    SUB", "    STA 9340",
    ])
    cmp_u8(0x9333, 0x930C, "AVO_QDIV_LOW_BORROW", "AVO_QDIV_LOW_NO_BORROW", "AVO_QDIV_LOW_NO_BORROW", "BORROW")
    div_lines.extend([
        "AVO_QDIV_LOW_BORROW:", "    LDA K_ONE", "    STA 9341", "    JMP AVO_QDIV_BORROW_READY",
        "AVO_QDIV_LOW_NO_BORROW:", "    LDA K_ZERO", "    STA 9341",
        "AVO_QDIV_BORROW_READY:",
        "    LDA 9334", "    LDB 930D", "    SUB", "    STA 9342",
        "    LDA 9341", "    LDB K_ONE", "    SUB", "    JZ AVO_QDIV_HIGH_MINUS_ONE", "    JMP AVO_QDIV_HIGH_READY",
        "AVO_QDIV_HIGH_MINUS_ONE:", "    LDA 9342", "    LDB K_ONE", "    SUB", "    STA 9342",
        "AVO_QDIV_HIGH_READY:",
        "    LDA 9340", "    STA 9333", "    LDA 9342", "    STA 9334",
        "    LDA K_ONE", "    STA 933F", "    JMP AVO_QDIV_QUOTIENT_SHIFT",
        "AVO_QDIV_REM_LT:", "    LDA K_ZERO", "    STA 933F",
        "AVO_QDIV_QUOTIENT_SHIFT:",
        "    LDA 9335", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_QDIV_Q0_CARRY",
        "    LDA K_ZERO", "    STA 9344", "    JMP AVO_QDIV_Q0_CARRY_DONE",
        "AVO_QDIV_Q0_CARRY:", "    LDA K_ONE", "    STA 9344",
        "AVO_QDIV_Q0_CARRY_DONE:",
        "    LDA 9336", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_QDIV_Q1_CARRY",
        "    LDA K_ZERO", "    STA 9345", "    JMP AVO_QDIV_Q1_CARRY_DONE",
        "AVO_QDIV_Q1_CARRY:", "    LDA K_ONE", "    STA 9345",
        "AVO_QDIV_Q1_CARRY_DONE:",
        "    LDA 9335", "    LDB 9335", "    ADD", "    STA 9335",
        "    LDA 933F", "    LDB K_ONE", "    SUB", "    JZ AVO_QDIV_QBIT_ONE", "    JMP AVO_QDIV_QBIT_DONE",
        "AVO_QDIV_QBIT_ONE:", "    LDA 9335", "    LDB K_ONE", "    ADD", "    STA 9335",
        "AVO_QDIV_QBIT_DONE:",
        "    LDA 9336", "    LDB 9336", "    ADD", "    STA 9336",
        "    LDA 9344", "    LDB K_ONE", "    SUB", "    JZ AVO_QDIV_Q1_ADD_CARRY", "    JMP AVO_QDIV_Q1_DONE",
        "AVO_QDIV_Q1_ADD_CARRY:", "    LDA 9336", "    LDB K_ONE", "    ADD", "    STA 9336",
        "AVO_QDIV_Q1_DONE:",
        "    LDA 9337", "    LDB 9337", "    ADD", "    STA 9337",
        "    LDA 9345", "    LDB K_ONE", "    SUB", "    JZ AVO_QDIV_Q2_ADD_CARRY", "    JMP AVO_QDIV_Q2_DONE",
        "AVO_QDIV_Q2_ADD_CARRY:", "    LDA 9337", "    LDB K_ONE", "    ADD", "    STA 9337",
        "AVO_QDIV_Q2_DONE:",
        "    LDA 9338", "    LDB K_ONE", "    SUB", "    STA 9338", "    JZ AVO_QDIV_DONE", "    JMP AVO_QDIV_LOOP",
        "AVO_QDIV_DONE:",
        "    LDA 9335", "    STA 9304", "    LDA 9336", "    STA 9305",
        "    LDA 9306", "    LDB K_ONE", "    SUB", "    JZ AVO_QDIV_NEGATE", "    JMP AVO_QDIV_RETURN",
        "AVO_QDIV_NEGATE:",
        "    LDA 9304", "    LDB K_FF", "    XOR", "    STA 9304",
        "    LDA 9305", "    LDB K_FF", "    XOR", "    STA 9305",
        "    LDA 9304", "    LDB K_ONE", "    ADD", "    STA 9304",
        "    JZ AVO_QDIV_NEGATE_HI", "    JMP AVO_QDIV_RETURN",
        "AVO_QDIV_NEGATE_HI:", "    LDA 9305", "    LDB K_ONE", "    ADD", "    STA 9305",
        "AVO_QDIV_RETURN:", "    JMP 93F0",
        "AVO_QDIV_ZERO:",
        "    LDA K_ZERO", "    STA 9304", "    STA 9305",
        "    LDA K_ONE", "    STA 93EF", "    JMP 93F0",
    ])
    lines.extend(div_lines)
    # Square root runtime: eight fixed-point Newton rounds, calling QDIV twice
    # per round. Preserve caller's patched return address around internal calls.
    lines.extend([
        "ORG 2820", "AVO_SQRT:",
        "    LDA 93F1", "    STA 9346", "    LDA 93F2", "    STA 9347",
        "    LDA 9300", "    STA 9348", "    LDA 9301", "    STA 9349",
        "    LDA K_ZERO", "    STA 93EF",
        "    LDA 9349", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_SQRT_NEGATIVE",
        "    LDA 9348", "    LDB 9349", "    OR", "    JZ AVO_SQRT_ZERO",
        # Initial estimate y = 1 + x/16 keeps x/y and the next sum in range
        # even when x is near the positive Q8.8 limit.
        "    LDA 9348", "    STA 9300", "    LDA 9349", "    STA 9301",
        "    LDA K_ZERO", "    STA 9302", "    LDA K_10", "    STA 9303",
        "    LDA K_JMP_OPCODE", "    STA 93F0",
        "    LDA AVO_SQRT_SEED_RET_LO", "    STA 93F1", "    LDA AVO_SQRT_SEED_RET_HI", "    STA 93F2",
        "    JMP AVO_QDIV",
        "AVO_SQRT_SEED_CONT:",
        "    LDA 9304", "    STA 934A", "    LDA 9305", "    LDB K_ONE", "    ADD", "    STA 934B",
        "    LDA K_08", "    STA 934F",
        "AVO_SQRT_LOOP:",
        # q = x / y
        "    LDA 9348", "    STA 9300", "    LDA 9349", "    STA 9301",
        "    LDA 934A", "    STA 9302", "    LDA 934B", "    STA 9303",
        "    LDA K_JMP_OPCODE", "    STA 93F0",
        "    LDA AVO_SQRT_DIV_RET_LO", "    STA 93F1", "    LDA AVO_SQRT_DIV_RET_HI", "    STA 93F2",
        "    JMP AVO_QDIV",
        "AVO_SQRT_DIV_CONT:",
        "    LDA 9304", "    STA 9350", "    LDA 9305", "    STA 9351",
        # sum = y + q, with carry reconstructed from operands and sum.
        "    LDA 934A", "    LDB 9350", "    ADD", "    STA 934C",
        "    LDA 934A", "    LDB 9350", "    AND", "    STA 9352",
        "    LDA 934A", "    LDB 9350", "    OR", "    STA 9353",
        "    LDA 934C", "    LDB K_FF", "    XOR", "    STA 9354",
        "    LDA 9353", "    LDB 9354", "    AND", "    LDB 9352", "    OR", "    LDB K_SIGN_BIT", "    AND",
        "    JN AVO_SQRT_SUM_CARRY",
        "    LDA 934B", "    LDB 9351", "    ADD", "    STA 934D", "    JMP AVO_SQRT_SUM_DONE",
        "AVO_SQRT_SUM_CARRY:",
        "    LDA 934B", "    LDB 9351", "    ADD", "    LDB K_ONE", "    ADD", "    STA 934D",
        "AVO_SQRT_SUM_DONE:",
        # y = (y + x/y) / 2.0
        "    LDA 934C", "    STA 9300", "    LDA 934D", "    STA 9301",
        "    LDA K_ZERO", "    STA 9302", "    LDA K_TWO", "    STA 9303",
        "    LDA K_JMP_OPCODE", "    STA 93F0",
        "    LDA AVO_SQRT_HALF_RET_LO", "    STA 93F1", "    LDA AVO_SQRT_HALF_RET_HI", "    STA 93F2",
        "    JMP AVO_QDIV",
        "AVO_SQRT_HALF_CONT:",
        "    LDA 9304", "    STA 934A", "    LDA 9305", "    STA 934B",
        "    LDA 934F", "    LDB K_ONE", "    SUB", "    STA 934F", "    JZ AVO_SQRT_DONE", "    JMP AVO_SQRT_LOOP",
        "AVO_SQRT_DONE:",
        "    LDA 934A", "    STA 9304", "    LDA 934B", "    STA 9305", "    JMP AVO_SQRT_RETURN",
        "AVO_SQRT_NEGATIVE:",
        "    LDA K_ZERO", "    STA 9304", "    STA 9305", "    LDA K_TWO", "    STA 93EF", "    JMP AVO_SQRT_RETURN",
        "AVO_SQRT_ZERO:",
        "    LDA K_ZERO", "    STA 9304", "    STA 9305", "    STA 93EF",
        "AVO_SQRT_RETURN:",
        "    LDA 9346", "    STA 93F1", "    LDA 9347", "    STA 93F2", "    JMP 93F0",
        "AVO_SQRT_SEED_RET_LO: DB 00", "AVO_SQRT_SEED_RET_HI: DB 00",
        "AVO_SQRT_DIV_RET_LO: DB 00", "AVO_SQRT_DIV_RET_HI: DB 00",
        "AVO_SQRT_HALF_RET_LO: DB 00", "AVO_SQRT_HALF_RET_HI: DB 00",
    ])

    # Signed int32 multiplication. This is a modulo-2^32 bit-pattern multiply,
    # so it works for signed two's-complement operands without abs/sign fixes.
    # ABI: left 9300..9303, right 9304..9307; result 9310..9313.
    # The Horner loop scans multiplier bits from MSB to LSB: acc = acc*2 + bit*A.
    # Scratch: multiplier 9308..930B, multiplicand 930C..930F,
    # acc 9310..9313, arithmetic 9314..9318, bit/count 9319..931A,
    # shift carries 931B..931C, inverted sum 931D.
    lines.extend([
        "ORG 6B00",
        "AVO_I32_MUL:",
        "    LDA 9300", "    STA 930C",
        "    LDA 9301", "    STA 930D",
        "    LDA 9302", "    STA 930E",
        "    LDA 9303", "    STA 930F",
        "    LDA 9304", "    STA 9308",
        "    LDA 9305", "    STA 9309",
        "    LDA 9306", "    STA 930A",
        "    LDA 9307", "    STA 930B",
        "    LDA K_ZERO", "    STA 9310", "    STA 9311", "    STA 9312", "    STA 9313",
        "    LDA I32_MUL_COUNT", "    STA 931A",
        "AVO_I32_MUL_LOOP:",
        # Save the current most-significant multiplier bit before shifting it.
        "    LDA 930B", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_I32_MUL_BIT_ONE",
        "    LDA K_ZERO", "    STA 9319", "    JMP AVO_I32_MUL_BIT_READY",
        "AVO_I32_MUL_BIT_ONE:", "    LDA K_ONE", "    STA 9319",
        "AVO_I32_MUL_BIT_READY:",
    ])

    def shift32_block(base: int, prefix: str):
        # Shift a little-endian 32-bit word left by one. The byte's old bit 7
        # becomes the carry into the next byte; carry-out of byte 3 is dropped.
        for off in range(4):
            carry = f"{prefix}_CARRY_{off}"
            ready = f"{prefix}_READY_{off}"
            no_input = f"{prefix}_NO_INPUT_{off}"
            lines.extend([
                f"    LDA {base+off:04X}", "    LDB K_SIGN_BIT", "    AND", f"    JN {carry}",
                "    LDA K_ZERO", "    STA 931B", f"    JMP {ready}",
                f"{carry}:", "    LDA K_ONE", "    STA 931B",
                f"{ready}:",
                f"    LDA {base+off:04X}", f"    LDB {base+off:04X}", "    ADD", f"    STA {base+off:04X}",
            ])
            if off > 0:
                lines.extend([
                    "    LDA 931C", "    LDB K_ZERO", "    SUB", f"    JZ {no_input}",
                    f"    LDA {base+off:04X}", "    LDB K_ONE", "    ADD", f"    STA {base+off:04X}",
                    f"{no_input}:",
                ])
            lines.extend(["    LDA 931B", "    STA 931C"])

    def add32_block(dst: int, src: int):
        # Byte-wise add with carry reconstructed from the conventional
        # carry equation, including the incoming carry-in.
        for off in range(4):
            carry1 = f"AVO_I32_MUL_ADD_CARRY1_{off}"
            no_carry1 = f"AVO_I32_MUL_ADD_NO_CARRY1_{off}"
            carry_ready = f"AVO_I32_MUL_ADD_CARRY_READY_{off}"
            no_cin = f"AVO_I32_MUL_ADD_NO_CIN_{off}"
            set_carry = f"AVO_I32_MUL_ADD_SET_CARRY_{off}"
            cin_done = f"AVO_I32_MUL_ADD_CIN_DONE_{off}"
            lines.extend([
                f"    LDA {dst+off:04X}", f"    LDB {src+off:04X}", "    AND", "    STA 9314",
                f"    LDA {dst+off:04X}", f"    LDB {src+off:04X}", "    OR", "    STA 9315",
                f"    LDA {dst+off:04X}", f"    LDB {src+off:04X}", "    ADD", "    STA 9316",
                "    LDA 9316", "    LDB K_FF", "    XOR", "    STA 931D",
                "    LDA 9315", "    LDB 931D", "    AND", "    LDB 9314", "    OR", "    LDB K_SIGN_BIT", "    AND",
                f"    JN {carry1}", f"    JMP {no_carry1}",
                f"{carry1}:", "    LDA K_ONE", "    STA 9318", f"    JMP {carry_ready}",
                f"{no_carry1}:", "    LDA K_ZERO", "    STA 9318",
                f"{carry_ready}:",
                "    LDA 9317", "    LDB K_ZERO", "    SUB", f"    JZ {no_cin}",
                "    LDA 9316", "    LDB K_FF", "    XOR", f"    JZ {set_carry}",
                "    LDA 9316", "    LDB K_ONE", "    ADD", "    STA 9316", f"    JMP {cin_done}",
                f"{set_carry}:", "    LDA K_ONE", "    STA 9318",
                "    LDA 9316", "    LDB K_ONE", "    ADD", "    STA 9316", f"    JMP {cin_done}",
                f"{no_cin}:",
                f"{cin_done}:",
                f"    LDA 9316", f"    STA {dst+off:04X}",
                "    LDA 9318", "    STA 9317",
            ])

    # Shift the accumulator, conditionally add the multiplicand, then shift
    # the multiplier. Repeating this 32 times computes the low 32 product bits.
    shift32_block(0x9310, "AVO_I32_MUL_ACC_SHIFT")
    lines.extend([
        "    LDA 9319", "    LDB K_ZERO", "    SUB", "    JZ AVO_I32_MUL_NO_ADD",
        "    LDA K_ZERO", "    STA 9317",
    ])
    add32_block(0x9310, 0x930C)
    lines.extend([
        "    JMP AVO_I32_MUL_ADD_DONE",
        "AVO_I32_MUL_NO_ADD:",
        "    ; no addition this round",
        "AVO_I32_MUL_ADD_DONE:",
    ])
    shift32_block(0x9308, "AVO_I32_MUL_MULT_SHIFT")
    lines.extend([
        "    LDA 931A", "    LDB K_ONE", "    SUB", "    STA 931A",
        "    JZ AVO_I32_MUL_RETURN", "    JMP AVO_I32_MUL_LOOP",
        "AVO_I32_MUL_RETURN:", "    JMP 93F0",
        "I32_MUL_COUNT: DB 20",
    ])

    # Signed int32 decimal formatter. Input: 9300..9303 little-endian.
    # Output: ASCII decimal to TX 9FFF. Uses RAM scratch 9355..9369 and
    # the existing self-modifying RAM read/write trampoline 93F3..93F8.
    lines.extend([
        "ORG 6828",
        "AVO_PRINT32:",
        "    LDA 9300", "    STA 9355",
        "    LDA 9301", "    STA 9356",
        "    LDA 9302", "    STA 9357",
        "    LDA 9303", "    STA 9358",
        "    LDA 9358", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_PRINT32_NEG",
        "    JMP AVO_PRINT32_ABS_DONE",
        "AVO_PRINT32_NEG:",
        "    LDA AVO_PRINT32_MINUS", "    STA 9FFF",
        "    LDA 9355", "    LDB K_FF", "    XOR", "    STA 9355",
        "    LDA 9356", "    LDB K_FF", "    XOR", "    STA 9356",
        "    LDA 9357", "    LDB K_FF", "    XOR", "    STA 9357",
        "    LDA 9358", "    LDB K_FF", "    XOR", "    STA 9358",
        "    LDA 9355", "    LDB K_ONE", "    ADD", "    STA 9355", "    JZ AVO_PRINT32_NEG1",
        "    JMP AVO_PRINT32_ABS_DONE",
        "AVO_PRINT32_NEG1:",
        "    LDA 9356", "    LDB K_ONE", "    ADD", "    STA 9356", "    JZ AVO_PRINT32_NEG2",
        "    JMP AVO_PRINT32_ABS_DONE",
        "AVO_PRINT32_NEG2:",
        "    LDA 9357", "    LDB K_ONE", "    ADD", "    STA 9357", "    JZ AVO_PRINT32_NEG3",
        "    JMP AVO_PRINT32_ABS_DONE",
        "AVO_PRINT32_NEG3:",
        "    LDA 9358", "    LDB K_ONE", "    ADD", "    STA 9358",
        "AVO_PRINT32_ABS_DONE:",
        "    LDA 9355", "    LDB 9356", "    OR", "    LDB 9357", "    OR", "    LDB 9358", "    OR", "    JZ AVO_PRINT32_ZERO",
        "    LDA K_ZERO", "    STA 935E",
        "AVO_PRINT32_OUTER:",
        "    LDA K_ZERO", "    STA 9359",
        "    LDA K_20", "    STA 935A",
        "AVO_PRINT32_BIT_LOOP:",
        "    LDA 9358", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_PRINT32_INPUT_ONE",
        "    LDA K_ZERO", "    STA 935D", "    JMP AVO_PRINT32_INPUT_READY",
        "AVO_PRINT32_INPUT_ONE:",
        "    LDA K_ONE", "    STA 935D",
        "AVO_PRINT32_INPUT_READY:",
        # Shift 32-bit quotient left by one, carrying the top bit of each byte.
        "    LDA K_ZERO", "    STA 935B",
        "    LDA 9355", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_PRINT32_SH0_C1",
        "    LDA K_ZERO", "    STA 935C", "    JMP AVO_PRINT32_SH0_GO",
        "AVO_PRINT32_SH0_C1:", "    LDA K_ONE", "    STA 935C",
        "AVO_PRINT32_SH0_GO:",
        "    LDA 9355", "    LDB 9355", "    ADD", "    STA 9355",
        "    LDA 935B", "    LDB K_ZERO", "    SUB", "    JZ AVO_PRINT32_SH0_NO_IN",
        "    LDA 9355", "    LDB K_ONE", "    ADD", "    STA 9355",
        "AVO_PRINT32_SH0_NO_IN:", "    LDA 935C", "    STA 935B",
        "    LDA 9356", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_PRINT32_SH1_C1",
        "    LDA K_ZERO", "    STA 935C", "    JMP AVO_PRINT32_SH1_GO",
        "AVO_PRINT32_SH1_C1:", "    LDA K_ONE", "    STA 935C",
        "AVO_PRINT32_SH1_GO:",
        "    LDA 9356", "    LDB 9356", "    ADD", "    STA 9356",
        "    LDA 935B", "    LDB K_ZERO", "    SUB", "    JZ AVO_PRINT32_SH1_NO_IN",
        "    LDA 9356", "    LDB K_ONE", "    ADD", "    STA 9356",
        "AVO_PRINT32_SH1_NO_IN:", "    LDA 935C", "    STA 935B",
        "    LDA 9357", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_PRINT32_SH2_C1",
        "    LDA K_ZERO", "    STA 935C", "    JMP AVO_PRINT32_SH2_GO",
        "AVO_PRINT32_SH2_C1:", "    LDA K_ONE", "    STA 935C",
        "AVO_PRINT32_SH2_GO:",
        "    LDA 9357", "    LDB 9357", "    ADD", "    STA 9357",
        "    LDA 935B", "    LDB K_ZERO", "    SUB", "    JZ AVO_PRINT32_SH2_NO_IN",
        "    LDA 9357", "    LDB K_ONE", "    ADD", "    STA 9357",
        "AVO_PRINT32_SH2_NO_IN:", "    LDA 935C", "    STA 935B",
        "    LDA 9358", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_PRINT32_SH3_C1",
        "    LDA K_ZERO", "    STA 935C", "    JMP AVO_PRINT32_SH3_GO",
        "AVO_PRINT32_SH3_C1:", "    LDA K_ONE", "    STA 935C",
        "AVO_PRINT32_SH3_GO:",
        "    LDA 9358", "    LDB 9358", "    ADD", "    STA 9358",
        "    LDA 935B", "    LDB K_ZERO", "    SUB", "    JZ AVO_PRINT32_SH3_NO_IN",
        "    LDA 9358", "    LDB K_ONE", "    ADD", "    STA 9358",
        "AVO_PRINT32_SH3_NO_IN:",
        # Shift remainder and append the dividend bit.
        "    LDA 9359", "    LDB 9359", "    ADD", "    STA 9359",
        "    LDA 935D", "    LDB K_ZERO", "    SUB", "    JZ AVO_PRINT32_REM_BIT_DONE",
        "    LDA 9359", "    LDB K_ONE", "    ADD", "    STA 9359",
        "AVO_PRINT32_REM_BIT_DONE:",
        # Remainder is at most 19; subtract ten and set quotient bit if needed.
        "    LDA 9359", "    LDB AVO_PRINT32_TEN", "    SUB", "    JN AVO_PRINT32_REM_LT",
        "    STA 9359",
        "    LDA 9355", "    LDB K_ONE", "    ADD", "    STA 9355",
        "AVO_PRINT32_REM_LT:",
        "    LDA 935A", "    LDB K_ONE", "    SUB", "    STA 935A", "    JZ AVO_PRINT32_DIV_DONE",
        "    JMP AVO_PRINT32_BIT_LOOP",
        "AVO_PRINT32_DIV_DONE:",
        # Store this decimal remainder at buffer[digits] via RAM STA trampoline.
        "    LDA K_STA_OPCODE", "    STA 93F3",
        "    LDA K_JMP_OPCODE", "    STA 93F6",        "    LDA 935E", "    LDB AVO_PRINT32_BUF_LO", "    ADD", "    STA 93F4",
        "    LDA AVO_PRINT32_BUF_HI", "    STA 93F5",
        "    LDA AVO_PRINT32_STORE_RET_LO", "    STA 93F7",
        "    LDA AVO_PRINT32_STORE_RET_HI", "    STA 93F8",
        "    LDA 9359", "    JMP 93F3",
        "AVO_PRINT32_STORE_CONT:",
        "    LDA 935E", "    LDB K_ONE", "    ADD", "    STA 935E",
        "    LDA 9355", "    LDB 9356", "    OR", "    LDB 9357", "    OR", "    LDB 9358", "    OR", "    JZ AVO_PRINT32_OUTPUT",
        "    JMP AVO_PRINT32_OUTER",
        "AVO_PRINT32_OUTPUT:",
        "    LDA 935E", "    LDB K_ZERO", "    SUB", "    JZ AVO_PRINT32_RETURN",
        "    LDA 935E", "    LDB K_ONE", "    SUB", "    STA 935E",
        "    LDA K_LDA_OPCODE", "    STA 93F3",
        "    LDA K_JMP_OPCODE", "    STA 93F6",
        "    LDA 935E", "    LDB AVO_PRINT32_BUF_LO", "    ADD", "    STA 93F4",
        "    LDA AVO_PRINT32_BUF_HI", "    STA 93F5",
        "    LDA AVO_PRINT32_READ_RET_LO", "    STA 93F7",
        "    LDA AVO_PRINT32_READ_RET_HI", "    STA 93F8",
        "    JMP 93F3",
        "AVO_PRINT32_READ_CONT:",
        "    LDB AVO_PRINT32_ASCII_ZERO", "    ADD", "    STA 9FFF",
        "    JMP AVO_PRINT32_OUTPUT",
        "AVO_PRINT32_ZERO:",
        "    LDA AVO_PRINT32_ASCII_ZERO", "    STA 9FFF",
        "AVO_PRINT32_RETURN:", "    JMP 93F0",
        "AVO_PRINT32_STORE_RET_LO: DB 00", "AVO_PRINT32_STORE_RET_HI: DB 00",
        "AVO_PRINT32_READ_RET_LO: DB 00", "AVO_PRINT32_READ_RET_HI: DB 00",
        "AVO_PRINT32_BUF_LO: DB 60", "AVO_PRINT32_BUF_HI: DB 93",
        "AVO_PRINT32_ASCII_ZERO: DB 30", "AVO_PRINT32_MINUS: DB 2D",
        "AVO_PRINT32_TEN: DB 0A", "K_20: DB 20", "K_STA_OPCODE: DB 60",
    ])

    # Signed int32 divide/remainder runtime. The unsigned core uses restoring
    # long division with a 33-bit remainder (five bytes); this avoids losing
    # the carry bit when the partial remainder is shifted. The signed wrapper
    # divides absolute bit-patterns, then applies quotient/dividend signs.
    # ABI: dividend 9300..9303, divisor 9304..9307; quotient 9308..930B,
    # remainder 9310..9313, divide-by-zero status 93EF.
    # 0E00 entry/wrapper, 22E4 quotient shift, 7D00 remainder shift, 2C00 compare helper.
    div_entry = [
        "ORG 0E00", "AVO_I32_DIVMOD:",
        "    LDA K_ZERO", "    STA 93EF",
        "    LDA 9304", "    LDB 9305", "    OR", "    LDB 9306", "    OR", "    LDB 9307", "    OR",
        "    JZ AVO_I32_DIV_ZERO",
        "    LDA 9300", "    STA 9308", "    LDA 9301", "    STA 9309",
        "    LDA 9302", "    STA 930A", "    LDA 9303", "    STA 930B",
        "    LDA 9304", "    STA 930C", "    LDA 9305", "    STA 930D",
        "    LDA 9306", "    STA 930E", "    LDA 9307", "    STA 930F",
        "    LDA K_ZERO", "    STA 9315", "    STA 9316",
        "    LDA 9303", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_I32_DIV_NEG_A",
        "    JMP AVO_I32_DIV_CHECK_B",
        "AVO_I32_DIV_NEG_A:",
        "    LDA K_ONE", "    STA 9315", "    STA 9316",
    ]

    def negate32_lines(base: int, prefix: str):
        out = []
        for off in range(4):
            out.extend([f"    LDA {base+off:04X}", "    LDB K_FF", "    XOR", f"    STA {base+off:04X}"])
        done = f"{prefix}_DONE"
        for off in range(4):
            if off < 3:
                carry = f"{prefix}_CARRY_{off}"
                out.extend([
                    f"    LDA {base+off:04X}", "    LDB K_ONE", "    ADD", f"    STA {base+off:04X}",
                    f"    JZ {carry}", f"    JMP {done}", f"{carry}:",
                ])
            else:
                out.extend([f"    LDA {base+off:04X}", "    LDB K_ONE", "    ADD", f"    STA {base+off:04X}", f"    JMP {done}"])
        out.append(f"{done}:")
        return out

    div_entry.extend(negate32_lines(0x9308, "AVO_I32_DIV_ABS_A"))
    div_entry.extend([
        "AVO_I32_DIV_CHECK_B:",
        "    LDA 9307", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_I32_DIV_NEG_B",
        "    JMP AVO_I32_DIV_INIT",
        "AVO_I32_DIV_NEG_B:",
        "    LDA 9315", "    LDB K_ONE", "    XOR", "    STA 9315",
    ])
    div_entry.extend(negate32_lines(0x930C, "AVO_I32_DIV_ABS_B"))
    div_entry.extend([
        "AVO_I32_DIV_INIT:",
        "    LDA K_ZERO", "    STA 9310", "    STA 9311", "    STA 9312", "    STA 9313", "    STA 9314",
        "    LDA I32_DIV_COUNT", "    STA 9317",
        "    JMP AVO_I32_DIV_LOOP",
        "AVO_I32_DIV_DONE:",
        "    LDA 9315", "    LDB K_ZERO", "    SUB", "    JZ AVO_I32_DIV_Q_SIGN_DONE",
    ])
    div_entry.extend(negate32_lines(0x9308, "AVO_I32_DIV_Q_NEGATE"))
    div_entry.extend([
        "AVO_I32_DIV_Q_SIGN_DONE:", "    JMP AVO_I32_DIV_R_SIGN_DONE",
    ])

    div_return = [
        "ORG 0100",
        "AVO_I32_DIV_R_SIGN_DONE:",
        "    LDA 9316", "    LDB K_ZERO", "    SUB", "    JZ AVO_I32_DIV_RETURN",
    ]
    div_return.extend(negate32_lines(0x9310, "AVO_I32_DIV_R_NEGATE"))
    div_return.extend([
        "AVO_I32_DIV_RETURN:", "    JMP 93F0",
        "AVO_I32_DIV_ZERO:",
        "    LDA K_ZERO", "    STA 9308", "    STA 9309", "    STA 930A", "    STA 930B",
        "    STA 9310", "    STA 9311", "    STA 9312", "    STA 9313",
        "    LDA K_ONE", "    STA 93EF", "    JMP 93F0",
        "AVO_I32_DIV_AFTER_COMPARE:",
        "    LDA 9317", "    LDB K_ONE", "    SUB", "    STA 9317",
        "    JZ AVO_I32_DIV_DONE", "    JMP AVO_I32_DIV_LOOP",
    ])

    div_loop = [
        "ORG 22E4", "AVO_I32_DIV_LOOP:",
        # Save the next dividend bit, then shift the quotient register left.
        "    LDA 930B", "    LDB K_SIGN_BIT", "    AND", "    JN AVO_I32_DIV_QBIT_ONE",
        "    LDA K_ZERO", "    STA 9318", "    JMP AVO_I32_DIV_QBIT_READY",
        "AVO_I32_DIV_QBIT_ONE:", "    LDA K_ONE", "    STA 9318",
        "AVO_I32_DIV_QBIT_READY:",
        "    LDA K_ZERO", "    STA 931A",
    ]

    def shift_word_lines(base: int, width: int, prefix: str, initial_carry_addr: int | None = None):
        out = []
        if initial_carry_addr is not None:
            out.extend([f"    LDA {initial_carry_addr:04X}", "    STA 931A"])
        for off in range(width):
            carry = f"{prefix}_CARRY_{off}"
            ready = f"{prefix}_READY_{off}"
            no_input = f"{prefix}_NO_INPUT_{off}"
            out.extend([
                f"    LDA {base+off:04X}", "    LDB K_SIGN_BIT", "    AND", f"    JN {carry}",
                "    LDA K_ZERO", "    STA 9319", f"    JMP {ready}",
                f"{carry}:", "    LDA K_ONE", "    STA 9319", f"{ready}:",
                f"    LDA {base+off:04X}", f"    LDB {base+off:04X}", "    ADD", f"    STA {base+off:04X}",
                "    LDA 931A", "    LDB K_ZERO", "    SUB", f"    JZ {no_input}",
                f"    LDA {base+off:04X}", "    LDB K_ONE", "    ADD", f"    STA {base+off:04X}",
                f"{no_input}:", "    LDA 9319", "    STA 931A",
            ])
        return out

    div_loop.extend(shift_word_lines(0x9308, 4, "AVO_I32_DIV_QSHIFT"))
    div_loop.extend(["    JMP AVO_I32_DIV_R_SHIFT"])
    div_rshift = ["ORG 7D00", "AVO_I32_DIV_R_SHIFT:"]
    div_rshift.extend(shift_word_lines(0x9310, 5, "AVO_I32_DIV_RSHIFT", initial_carry_addr=0x9318))
    div_rshift.extend(["    JMP AVO_I32_DIV_COMPARE"])

    # Compare R[4:0] with D[3:0]. If R >= D, subtract D from the low four
    # bytes, consume the borrow from R[4], and set the quotient's low bit.
    div_compare = ["ORG 2C00", "AVO_I32_DIV_COMPARE:",
                   "    LDA 9314", "    LDB K_ZERO", "    SUB", "    JZ AVO_I32_DIV_CMP_B3",
                   "    JMP AVO_I32_DIV_SUBTRACT"]

    def cmp_unsigned_byte(a: int, b: int, less: str, equal: str, greater: str, prefix: str):
        same = f"{prefix}_MSB_SAME"
        return [
            f"    LDA {a:04X}", "    LDB K_SIGN_BIT", "    AND", "    STA 931B",
            f"    LDA {b:04X}", "    LDB K_SIGN_BIT", "    AND", "    STA 931C",
            "    LDA 931B", "    LDB 931C", "    XOR", f"    JZ {same}",
            "    LDA 931B", "    LDB K_ZERO", "    SUB", f"    JN {greater}", f"    JMP {less}",
            f"{same}:",
            f"    LDA {a:04X}", "    LDB K_LOW7F", "    AND", "    STA 931B",
            f"    LDA {b:04X}", "    LDB K_LOW7F", "    AND", "    STA 931C",
            "    LDA 931B", "    LDB 931C", "    SUB", f"    JN {less}", f"    JZ {equal}", f"    JMP {greater}",
        ]

    for i in (3, 2, 1, 0):
        less = "AVO_I32_DIV_REM_LT"
        equal = f"AVO_I32_DIV_CMP_B{i-1}" if i else "AVO_I32_DIV_SUBTRACT"
        div_compare.extend([f"AVO_I32_DIV_CMP_B{i}:"])
        div_compare.extend(cmp_unsigned_byte(0x9310+i, 0x930C+i, less, equal, "AVO_I32_DIV_SUBTRACT", f"AVO_I32_DIV_CMP_{i}"))
    div_compare.extend([
        "AVO_I32_DIV_REM_LT:", "    JMP AVO_I32_DIV_AFTER_COMPARE",
        "AVO_I32_DIV_SUBTRACT:", "    JMP AVO_I32_DIV_SUB_BYTES_0",
    ])

    div_sub_low = ["AVO_I32_DIV_SUB_BYTES_0:", "    LDA K_ZERO", "    STA 931A"]
    div_sub_high = ["ORG 7E40", "AVO_I32_DIV_SUB_BYTES_2:"]

    for off in range(4):
        borrow1 = f"AVO_I32_DIV_BORROW1_{off}"
        no_borrow1 = f"AVO_I32_DIV_NO_BORROW1_{off}"
        carry_ready = f"AVO_I32_DIV_BORROW_READY_{off}"
        no_in = f"AVO_I32_DIV_NO_IN_{off}"
        set_borrow = f"AVO_I32_DIV_SET_BORROW_{off}"
        in_done = f"AVO_I32_DIV_IN_DONE_{off}"
        sub_lines = div_sub_low if off < 2 else div_sub_high
        sub_lines.extend([
            f"    LDA {0x9310+off:04X}", "    LDB K_FF", "    XOR", f"    LDB {0x930C+off:04X}", "    AND", "    STA 931B",
            f"    LDA {0x9310+off:04X}", f"    LDB {0x930C+off:04X}", "    XOR", "    LDB K_FF", "    XOR", "    STA 931C",
            f"    LDA {0x9310+off:04X}", f"    LDB {0x930C+off:04X}", "    SUB", "    STA 931D",
            "    LDA 931D", "    LDB K_FF", "    XOR", "    STA 931E",
            "    LDA 931C", "    LDB 931D", "    AND", "    LDB 931B", "    OR", "    LDB K_SIGN_BIT", "    AND",
            f"    JN {borrow1}", f"    JMP {no_borrow1}",
            f"{borrow1}:", "    LDA K_ONE", "    STA 931F", f"    JMP {carry_ready}",
            f"{no_borrow1}:", "    LDA K_ZERO", "    STA 931F",
            f"{carry_ready}:",
            "    LDA 931A", "    LDB K_ZERO", "    SUB", f"    JZ {no_in}",
            "    LDA 931D", "    LDB K_ZERO", "    SUB", f"    JZ {set_borrow}",
            "    LDA 931D", "    LDB K_ONE", "    SUB", "    STA 931D", f"    JMP {in_done}",
            f"{set_borrow}:", "    LDA K_ONE", "    STA 931F",
            "    LDA 931D", "    LDB K_ONE", "    SUB", "    STA 931D", f"    JMP {in_done}",
            f"{no_in}:",
            f"{in_done}:",
            "    LDA 931D", f"    STA {0x9310+off:04X}",
            "    LDA 931F", "    STA 931A",
        ])
    div_sub_low.extend(["    JMP AVO_I32_DIV_SUB_BYTES_2"])
    div_return.extend(div_sub_low)
    div_sub_high.extend([
        "    LDA 9314", "    LDB 931A", "    SUB", "    STA 9314",
        "    LDA 9308", "    LDB K_ONE", "    OR", "    STA 9308",
        "    JMP AVO_I32_DIV_AFTER_COMPARE",
    ])

    lines.extend(div_entry)
    lines.extend(div_return)
    lines.extend(div_loop)
    lines.extend(div_rshift)
    lines.extend(div_compare)
    lines.extend(div_sub_high)

    # Shared 16-bit array-address calculation. The compiler performs the
    # bounds check and passes base/index/stride in 93D0-93D4. This compact
    # runtime routine advances the base by stride exactly index times and
    # returns the effective address in 93D5-93D6. The code is shared by every
    # ROM program; RAM scratch is reserved only for programs using dynamic
    # array indexing.
    lines.extend([
        "ORG 7500", "AVO_ARRAY_ADDR:",
        "    LDA 93D0", "    STA 93D5",
        "    LDA 93D1", "    STA 93D6",
        "AVO_ARRAY_ADDR_LOOP:",
        "    LDA 93D2", "    LDB K_ZERO", "    SUB", "    JZ AVO_ARRAY_ADDR_BORROW",
        "    LDA 93D2", "    LDB K_ONE", "    SUB", "    STA 93D2",
        "    JMP AVO_ARRAY_ADDR_STEP_INIT",
        "AVO_ARRAY_ADDR_BORROW:",
        "    LDA 93D3", "    LDB K_ZERO", "    SUB", "    JZ AVO_ARRAY_ADDR_DONE",
        "    LDA 93D2", "    LDB K_ONE", "    SUB", "    STA 93D2",
        "    LDA 93D3", "    LDB K_ONE", "    SUB", "    STA 93D3",
        "AVO_ARRAY_ADDR_STEP_INIT:",
        "    LDA 93D4", "    STA 93D7",
        "AVO_ARRAY_ADDR_STEP_LOOP:",
        "    LDA 93D7", "    LDB K_ZERO", "    SUB", "    JZ AVO_ARRAY_ADDR_LOOP",
        "    LDA 93D5", "    LDB K_ONE", "    ADD", "    STA 93D5",
        "    JZ AVO_ARRAY_ADDR_CARRY",
        "    JMP AVO_ARRAY_ADDR_STEP_NEXT",
        "AVO_ARRAY_ADDR_CARRY:",
        "    LDA 93D6", "    LDB K_ONE", "    ADD", "    STA 93D6",
        "AVO_ARRAY_ADDR_STEP_NEXT:",
        "    LDA 93D7", "    LDB K_ONE", "    SUB", "    STA 93D7",
        "    JMP AVO_ARRAY_ADDR_STEP_LOOP",
        "AVO_ARRAY_ADDR_DONE:", "    JMP 93F0",
    ])
    lines.extend(["ORG 7FF0", "I32_DIV_COUNT: DB 20"])

    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    p=Path(__file__).with_name("math_runtime_v04.asm")
    p.write_text(build_runtime_source(), encoding="ascii")
    print(p)


def build_logexp_lines() -> list[str]:
    """ROM-resident Q8.8 natural log and exponential using compact series.

    LOG uses binary range reduction and an atanh series. EXP reduces the input
    by eight, evaluates a Taylor series, then squares three times. Scratch is
    program-private at 9374..93AF (reserved only for log/exp/pow users).
    """
    lines = [
        # -----------------------------------------------------------------
        # log(x), x in 9300/9301, result 9304/9305. Domain: x > 0.
        # -----------------------------------------------------------------
        "AVO_LOG:",
        "    LDA 93F1", "    STA 9374", "    LDA 93F2", "    STA 9375",
        "    LDA LX_ZERO", "    STA 93EF",
        "    LDA 9301", "    LDB LX_SIGN", "    AND", "    JN AVO_LOG_DOMAIN",
        "    LDA 9300", "    LDB 9301", "    OR", "    JZ AVO_LOG_DOMAIN",
        "    LDA 9300", "    STA 9376", "    LDA 9301", "    STA 9377",
        "    LDA LX_ZERO", "    STA 9378", "    STA 9384",
        # Normalize m into [1,2). For m>=2, divide by 2 and increment k.
        "AVO_LOG_NORM_UP:",
        "    LDA 9377", "    LDB LX_TWO", "    SUB", "    JN AVO_LOG_NORM_DOWN_CHECK",
        "    LDA 9376", "    STA 9300", "    LDA 9377", "    STA 9301",
        "    LDA LX_ZERO", "    STA 9302", "    LDA LX_TWO", "    STA 9303",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_DIV_UP_RET_LO", "    STA 93F1",
        "    LDA LX_DIV_UP_RET_HI", "    STA 93F2", "AVO_LOG_JUMP_QDIV_UP: JMP 0000",
        "LX_DIV_UP_CONT:",
        "    LDA 9304", "    STA 9376", "    LDA 9305", "    STA 9377",
        "    LDA 9378", "    LDB LX_ONE", "    ADD", "    STA 9378", "    JMP AVO_LOG_NORM_UP",
        # For m<1, multiply by 2 and decrement k.
        "AVO_LOG_NORM_DOWN_CHECK:",
        "    LDA 9377", "    LDB LX_ZERO", "    SUB", "    JZ AVO_LOG_NORM_DOWN",
        "    JMP AVO_LOG_NORM_DONE",
        "AVO_LOG_NORM_DOWN:",
        "    LDA 9376", "    STA 9300", "    LDA 9377", "    STA 9301",
        "    LDA LX_ZERO", "    STA 9302", "    LDA LX_TWO", "    STA 9303",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_MUL_DOWN_RET_LO", "    STA 93F1",
        "    LDA LX_MUL_DOWN_RET_HI", "    STA 93F2", "AVO_LOG_JUMP_QMUL_DOWN: JMP 0000",
        "LX_MUL_DOWN_CONT:",
        "    LDA 9304", "    STA 9376", "    LDA 9305", "    STA 9377",
        "    LDA 9378", "    LDB LX_ONE", "    SUB", "    STA 9378", "    JMP AVO_LOG_NORM_DOWN_CHECK",
        "AVO_LOG_NORM_DONE:",
        # z=(m-1)/(m+1); because m is in [1,2), the high bytes are known.
        "    LDA 9376", "    STA 9300", "    LDA LX_ZERO", "    STA 9301",
        "    LDA 9376", "    STA 9302", "    LDA LX_TWO", "    STA 9303",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_ZDIV_RET_LO", "    STA 93F1",
        "    LDA LX_ZDIV_RET_HI", "    STA 93F2", "AVO_LOG_JUMP_QDIV_Z: JMP 0000",
        "LX_ZDIV_CONT:",
        "    LDA 9304", "    STA 9379", "    LDA 9305", "    STA 937A",
        # z2 = z*z.
        "    LDA 9379", "    STA 9300", "    LDA 937A", "    STA 9301",
        "    LDA 9379", "    STA 9302", "    LDA 937A", "    STA 9303",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_Z2_RET_LO", "    STA 93F1",
        "    LDA LX_Z2_RET_HI", "    STA 93F2", "AVO_LOG_JUMP_QMUL_Z2: JMP 0000",
        "LX_Z2_CONT:",
        "    LDA 9304", "    STA 937B", "    LDA 9305", "    STA 937C",
        # First power z3 = z*z2.
        "    LDA 9379", "    STA 9300", "    LDA 937A", "    STA 9301",
        "    LDA 937B", "    STA 9302", "    LDA 937C", "    STA 9303",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_Z3_RET_LO", "    STA 93F1",
        "    LDA LX_Z3_RET_HI", "    STA 93F2", "AVO_LOG_JUMP_QMUL_Z3: JMP 0000",
        "LX_Z3_CONT:",
        "    LDA 9304", "    STA 937D", "    LDA 9305", "    STA 937E",
        # term3=z3/3; sum=z+term3.
        "    LDA 937D", "    STA 9300", "    LDA 937E", "    STA 9301",
        "    LDA LX_ZERO", "    STA 9302", "    LDA LX_THREE", "    STA 9303",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_T3_RET_LO", "    STA 93F1",
        "    LDA LX_T3_RET_HI", "    STA 93F2", "AVO_LOG_JUMP_QDIV_T3: JMP 0000",
        "LX_T3_CONT:",
        "    LDA 9304", "    STA 9381", "    LDA 9305", "    STA 9382",
        "    LDA 9379", "    STA 937F", "    LDA 937A", "    STA 9380",
        "    LDA 937F", "    LDB 9381", "    ADD", "    STA 937F",
        # z5=z3*z2.
        "    LDA 937D", "    STA 9300", "    LDA 937E", "    STA 9301",
        "    LDA 937B", "    STA 9302", "    LDA 937C", "    STA 9303",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_Z5_RET_LO", "    STA 93F1",
        "    LDA LX_Z5_RET_HI", "    STA 93F2", "AVO_LOG_JUMP_QMUL_Z5: JMP 0000",
        "LX_Z5_CONT:",
        "    LDA 9304", "    STA 937D", "    LDA 9305", "    STA 937E",
        # term5=z5/5; add to the low-word sum. The series remainder at z<=1/3
        # is below one raw Q8.8 unit after the z5 term.
        "    LDA 937D", "    STA 9300", "    LDA 937E", "    STA 9301",
        "    LDA LX_ZERO", "    STA 9302", "    LDA LX_FIVE", "    STA 9303",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_T5_RET_LO", "    STA 93F1",
        "    LDA LX_T5_RET_HI", "    STA 93F2", "AVO_LOG_JUMP_QDIV_T5: JMP 0000",
        "LX_T5_CONT:",
        "    LDA 9304", "    STA 9381", "    LDA 9305", "    STA 9382",
        "    LDA 937F", "    LDB 9381", "    ADD", "    STA 937F",
        # 2*sum(z + z3/3 + z5/5). It is <1 and therefore fits low byte.
        "    LDA 937F", "    LDB 937F", "    ADD", "    STA 937F",
        "    LDA LX_ZERO", "    STA 9380",
        # The remaining term is ln(m), then add k*ln(2). We use alternating
        # raw constants 177 and 178 to approximate ln(2)*256=177.445.
        "    LDA 9378", "    LDB LX_SIGN", "    AND", "    JN AVO_LOG_K_NEG",
        "    LDA 9378", "    STA 9383", "    JMP AVO_LOG_K_POS_LOOP",
        "AVO_LOG_K_POS_LOOP:",
        "    LDA 9383", "    LDB LX_ZERO", "    SUB", "    JZ AVO_LOG_RESULT",
        "    LDA 9384", "    LDB LX_ZERO", "    SUB", "    JZ AVO_LOG_POS_177",
        "    LDA 937F", "    LDB LX_SIGN", "    AND", "    JN AVO_LOG_POS_178_CARRY",
        "    LDA 937F", "    LDB LX_4E", "    SUB", "    JN AVO_LOG_POS_178_NO_CARRY",
        "AVO_LOG_POS_178_CARRY:",
        "    LDA 9380", "    LDB LX_ONE", "    ADD", "    STA 9380",
        "AVO_LOG_POS_178_NO_CARRY:",
        "    LDA 937F", "    LDB LX_178", "    ADD", "    STA 937F", "    JMP AVO_LOG_POS_TOGGLE",
        "AVO_LOG_POS_177:",
        "    LDA 937F", "    LDB LX_SIGN", "    AND", "    JN AVO_LOG_POS_177_CARRY",
        "    LDA 937F", "    LDB LX_4F", "    SUB", "    JN AVO_LOG_POS_177_NO_CARRY",
        "AVO_LOG_POS_177_CARRY:",
        "    LDA 9380", "    LDB LX_ONE", "    ADD", "    STA 9380",
        "AVO_LOG_POS_177_NO_CARRY:",
        "    LDA 937F", "    LDB LX_177", "    ADD", "    STA 937F",
        "AVO_LOG_POS_TOGGLE:",
        "    LDA 9384", "    LDB LX_ONE", "    XOR", "    STA 9384",
        "    LDA 9383", "    LDB LX_ONE", "    SUB", "    STA 9383", "    JMP AVO_LOG_K_POS_LOOP",
        "AVO_LOG_POS_NO_CARRY:",
        "    LDA 937F", "    LDB LX_177", "    ADD", "    STA 937F", "    JMP AVO_LOG_POS_TOGGLE",
        "AVO_LOG_K_NEG:",
        "    LDA 9378", "    LDB LX_FF", "    XOR", "    STA 9383",
        "    LDA 9383", "    LDB LX_ONE", "    ADD", "    STA 9383",
        "    JMP AVO_LOG_K_NEG_LOOP",
        "AVO_LOG_K_NEG_LOOP:",
        "    LDA 9383", "    LDB LX_ZERO", "    SUB", "    JZ AVO_LOG_RESULT",
        "    LDA 9384", "    LDB LX_ZERO", "    SUB", "    JZ AVO_LOG_NEG_177",
        # subtract 178; with ln(m)<=177 this always borrows.
        "    LDA 937F", "    LDB LX_SIGN", "    AND", "    JZ AVO_LOG_NEG_178_BORROW",
        "    LDA 937F", "    LDB LX_178", "    SUB", "    JN AVO_LOG_NEG_178_BORROW",
        "    STA 937F", "    JMP AVO_LOG_NEG_TOGGLE",
        "AVO_LOG_NEG_178_BORROW:",
        "    LDA 937F", "    LDB LX_178", "    SUB", "    STA 937F",
        "    LDA 9380", "    LDB LX_ONE", "    SUB", "    STA 9380", "    JMP AVO_LOG_NEG_TOGGLE",
        "AVO_LOG_NEG_177:",
        "    LDA 937F", "    LDB LX_SIGN", "    AND", "    JZ AVO_LOG_NEG_177_BORROW",
        "    LDA 937F", "    LDB LX_177", "    SUB", "    JN AVO_LOG_NEG_177_BORROW",
        "    STA 937F", "    JMP AVO_LOG_NEG_TOGGLE",
        "AVO_LOG_NEG_177_BORROW:",
        "    LDA 937F", "    LDB LX_177", "    SUB", "    STA 937F",
        "    LDA 9380", "    LDB LX_ONE", "    SUB", "    STA 9380",
        "AVO_LOG_NEG_TOGGLE:",
        "    LDA 9384", "    LDB LX_ONE", "    XOR", "    STA 9384",
        "    LDA 9383", "    LDB LX_ONE", "    SUB", "    STA 9383", "    JMP AVO_LOG_K_NEG_LOOP",
        "AVO_LOG_RESULT:",
        "    LDA 937F", "    STA 9304", "    LDA 9380", "    STA 9305",
        "    LDA 9374", "    STA 93F1", "    LDA 9375", "    STA 93F2", "    JMP 93F0",
        "AVO_LOG_DOMAIN:",
        "    LDA LX_ZERO", "    STA 9304", "    STA 9305", "    LDA LX_TWO", "    STA 93EF",
        "    LDA 9374", "    STA 93F1", "    LDA 9375", "    STA 93F2", "    JMP 93F0",

        # -----------------------------------------------------------------
        # exp(x), x in 9300/9301, result 9304/9305.
        # -----------------------------------------------------------------
        "AVO_EXP:",
        "    LDA 93F1", "    STA 9386", "    LDA 93F2", "    STA 9387",
        "    LDA LX_ZERO", "    STA 93EF",
        # Reject only values whose mathematical result is outside Q8.8.
        "    LDA 9301", "    LDB LX_SIGN", "    AND", "    JN AVO_EXP_NEG_CHECK",
        "    LDA 9301", "    LDB LX_FOUR", "    SUB", "    JN AVO_EXP_REDUCE_INIT",
        "    JZ AVO_EXP_POS_EDGE", "    JMP AVO_EXP_OVERFLOW",
        "AVO_EXP_POS_EDGE:",
        "    LDA 9300", "    LDB LX_SIGN", "    AND", "    JZ AVO_EXP_REDUCE_INIT",
        "    LDA 9300", "    LDB LX_DA", "    SUB", "    JN AVO_EXP_REDUCE_INIT",
        "    JZ AVO_EXP_REDUCE_INIT", "    JMP AVO_EXP_OVERFLOW",
        "AVO_EXP_NEG_CHECK:",
        # exp(-6.25) is below half of one Q8.8 unit; smaller inputs round to 0.
        "    LDA 9301", "    LDB LX_F9", "    SUB", "    JN AVO_EXP_UNDERFLOW",
        "    JZ AVO_EXP_NEG_EDGE", "    JMP AVO_EXP_REDUCE_INIT",
        "AVO_EXP_NEG_EDGE:",
        "    LDA 9300", "    LDB LX_C0", "    SUB", "    JN AVO_EXP_UNDERFLOW",
        "    JZ AVO_EXP_UNDERFLOW", "    JMP AVO_EXP_REDUCE_INIT",
        # Range reduction: x = k*ln(2) + r, 0 <= r < ln(2).
        # The 177/178 alternating byte sequence tracks 256*ln(2) without a table.
        "AVO_EXP_REDUCE_INIT:",
        "    LDA 9300", "    STA 9388", "    LDA 9301", "    STA 9389",
        "    LDA LX_ZERO", "    STA 9391", "    STA 9392",
        "    LDA 9301", "    LDB LX_SIGN", "    AND", "    JN AVO_EXP_REDUCE_NEG",
        "AVO_EXP_REDUCE_POS:",
        "    LDA 9389", "    LDB LX_ZERO", "    SUB", "    JZ AVO_EXP_POS_LOW_CHECK",
        "    JMP AVO_EXP_POS_SELECT",
        "AVO_EXP_POS_LOW_CHECK:",
        "    LDA 9388", "    LDB LX_SIGN", "    AND", "    JZ AVO_EXP_TAYLOR_INIT",
        "    LDA 9392", "    LDB LX_ZERO", "    SUB", "    JZ AVO_EXP_POS_LOW_177",
        "    LDA 9388", "    LDB LX_178", "    SUB", "    JN AVO_EXP_TAYLOR_INIT",
        "    JMP AVO_EXP_POS_LOW_SUB_178",
        "AVO_EXP_POS_LOW_177:",
        "    LDA 9388", "    LDB LX_177", "    SUB", "    JN AVO_EXP_TAYLOR_INIT",
        "    JMP AVO_EXP_POS_LOW_SUB_177",
        "AVO_EXP_POS_SELECT:",
        "    LDA 9392", "    LDB LX_ZERO", "    SUB", "    JZ AVO_EXP_POS_HIGH_177",
        "    JMP AVO_EXP_POS_HIGH_178",
        # When the high byte is nonzero, subtraction may borrow from it.
        "AVO_EXP_POS_HIGH_177:",
        "    LDA 9388", "    LDB LX_SIGN", "    AND", "    JZ AVO_EXP_POS_BORROW_177",
        "    LDA 9388", "    LDB LX_177", "    SUB", "    JN AVO_EXP_POS_BORROW_177",
        "    JMP AVO_EXP_POS_NO_BORROW_177",
        "AVO_EXP_POS_BORROW_177:",
        "    LDA 9388", "    LDB LX_177", "    SUB", "    STA 9388",
        "    LDA 9389", "    LDB LX_ONE", "    SUB", "    STA 9389", "    JMP AVO_EXP_POS_COUNT",
        "AVO_EXP_POS_NO_BORROW_177:",
        "    LDA 9388", "    LDB LX_177", "    SUB", "    STA 9388", "    JMP AVO_EXP_POS_COUNT",
        "AVO_EXP_POS_HIGH_178:",
        "    LDA 9388", "    LDB LX_SIGN", "    AND", "    JZ AVO_EXP_POS_BORROW_178",
        "    LDA 9388", "    LDB LX_178", "    SUB", "    JN AVO_EXP_POS_BORROW_178",
        "    JMP AVO_EXP_POS_NO_BORROW_178",
        "AVO_EXP_POS_BORROW_178:",
        "    LDA 9388", "    LDB LX_178", "    SUB", "    STA 9388",
        "    LDA 9389", "    LDB LX_ONE", "    SUB", "    STA 9389", "    JMP AVO_EXP_POS_COUNT",
        "AVO_EXP_POS_NO_BORROW_178:",
        "    LDA 9388", "    LDB LX_178", "    SUB", "    STA 9388", "    JMP AVO_EXP_POS_COUNT",
        # With high byte zero, the low-byte precheck guarantees no borrow.
        "AVO_EXP_POS_LOW_SUB_177:",
        "    LDA 9388", "    LDB LX_177", "    SUB", "    STA 9388", "    JMP AVO_EXP_POS_COUNT",
        "AVO_EXP_POS_LOW_SUB_178:",
        "    LDA 9388", "    LDB LX_178", "    SUB", "    STA 9388",
        "AVO_EXP_POS_COUNT:",
        "    LDA 9391", "    LDB LX_ONE", "    ADD", "    STA 9391",
        "    LDA 9392", "    LDB LX_ONE", "    XOR", "    STA 9392", "    JMP AVO_EXP_REDUCE_POS",
        # For x<0, add ln(2) until the remainder becomes nonnegative; k decrements.
        "AVO_EXP_REDUCE_NEG:",
        "    LDA 9389", "    LDB LX_SIGN", "    AND", "    JN AVO_EXP_NEG_SELECT",
        "    JMP AVO_EXP_TAYLOR_INIT",
        "AVO_EXP_NEG_SELECT:",
        "    LDA 9392", "    LDB LX_ZERO", "    SUB", "    JZ AVO_EXP_NEG_ADD_177",
        "    JMP AVO_EXP_NEG_ADD_178",
        "AVO_EXP_NEG_ADD_177:",
        "    LDA 9388", "    LDB LX_SIGN", "    AND", "    JN AVO_EXP_NEG_CARRY_177",
        "    LDA 9388", "    LDB LX_177", "    ADD", "    STA 9388",
        "    LDA 9388", "    LDB LX_SIGN", "    AND", "    JZ AVO_EXP_NEG_HIGH_CARRY",
        "    JMP AVO_EXP_NEG_COUNT",
        "AVO_EXP_NEG_CARRY_177:",
        "    LDA 9388", "    LDB LX_177", "    ADD", "    STA 9388", "    JMP AVO_EXP_NEG_HIGH_CARRY",
        "AVO_EXP_NEG_ADD_178:",
        "    LDA 9388", "    LDB LX_SIGN", "    AND", "    JN AVO_EXP_NEG_CARRY_178",
        "    LDA 9388", "    LDB LX_178", "    ADD", "    STA 9388",
        "    LDA 9388", "    LDB LX_SIGN", "    AND", "    JZ AVO_EXP_NEG_HIGH_CARRY",
        "    JMP AVO_EXP_NEG_COUNT",
        "AVO_EXP_NEG_CARRY_178:",
        "    LDA 9388", "    LDB LX_178", "    ADD", "    STA 9388", "    JMP AVO_EXP_NEG_HIGH_CARRY",
        "AVO_EXP_NEG_HIGH_CARRY:",
        "    LDA 9389", "    LDB LX_ONE", "    ADD", "    STA 9389",
        "AVO_EXP_NEG_COUNT:",
        "    LDA 9391", "    LDB LX_ONE", "    SUB", "    STA 9391",
        "    LDA 9392", "    LDB LX_ONE", "    XOR", "    STA 9392", "    JMP AVO_EXP_REDUCE_NEG",
        # Evaluate exp(r), r in [0, ln(2)), by a short Taylor recurrence.
        "AVO_EXP_TAYLOR_INIT:",
        "    LDA 9388", "    STA 938C", "    LDA 9389", "    STA 938D",
        "    LDA 9388", "    STA 938A", "    LDA 9389", "    LDB LX_ONE", "    ADD", "    STA 938B",
        "    LDA LX_TWO", "    STA 938E",
        "AVO_EXP_TAYLOR_LOOP:",
        "    LDA 938C", "    STA 9300", "    LDA 938D", "    STA 9301",
        "    LDA 9388", "    STA 9302", "    LDA 9389", "    STA 9303",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_TERM_MUL_RET_LO", "    STA 93F1",
        "    LDA LX_TERM_MUL_RET_HI", "    STA 93F2", "AVO_EXP_JUMP_QMUL_TERM: JMP 0000",
        "LX_TERM_MUL_CONT:",
        "    LDA 9304", "    STA 9300", "    LDA 9305", "    STA 9301",
        "    LDA LX_ZERO", "    STA 9397",
        "    LDA 9301", "    LDB LX_SIGN", "    AND", "    JZ AVO_EXP_TERM_SIGN_READY",
        "    LDA LX_ONE", "    STA 9397",
        "    LDA 9300", "    LDB LX_FF", "    XOR", "    STA 9300",
        "    LDA 9301", "    LDB LX_FF", "    XOR", "    STA 9301",
        "    LDA 9300", "    LDB LX_ONE", "    ADD", "    STA 9300",
        "    JZ AVO_EXP_TERM_NEG_CARRY", "    JMP AVO_EXP_TERM_SIGN_READY",
        "AVO_EXP_TERM_NEG_CARRY:",
        "    LDA 9301", "    LDB LX_ONE", "    ADD", "    STA 9301",
        "AVO_EXP_TERM_SIGN_READY:",
        "    LDA 938E", "    LDB LX_FOUR", "    SUB", "    JN AVO_EXP_TERM_HALF_1",
        "    LDA 938E", "    LDB LX_SIX", "    SUB", "    JN AVO_EXP_TERM_HALF_2",
        "    LDA 938E", "    LDB LX_EIGHT", "    SUB", "    JN AVO_EXP_TERM_HALF_3",
        "    LDA LX_FOUR", "    STA 9392", "    JMP AVO_EXP_TERM_ADD_HALF",
        "AVO_EXP_TERM_HALF_1:", "    LDA LX_ONE", "    STA 9392", "    JMP AVO_EXP_TERM_ADD_HALF",
        "AVO_EXP_TERM_HALF_2:", "    LDA LX_TWO", "    STA 9392", "    JMP AVO_EXP_TERM_ADD_HALF",
        "AVO_EXP_TERM_HALF_3:", "    LDA LX_THREE", "    STA 9392",
        "AVO_EXP_TERM_ADD_HALF:",
        "    LDA 9300", "    LDB LX_SIGN", "    AND", "    STA 9396",
        "    LDA 9300", "    LDB 9392", "    ADD", "    STA 9300",
        "    LDA 9396", "    LDB LX_ZERO", "    SUB", "    JZ AVO_EXP_TERM_HALF_ADDED",
        "    LDA 9300", "    LDB LX_SIGN", "    AND", "    JZ AVO_EXP_TERM_HALF_CARRY",
        "    JMP AVO_EXP_TERM_HALF_ADDED",
        "AVO_EXP_TERM_HALF_CARRY:",
        "    LDA 9301", "    LDB LX_ONE", "    ADD", "    STA 9301",
        "AVO_EXP_TERM_HALF_ADDED:",
        "    LDA LX_ZERO", "    STA 9302", "    LDA 938E", "    STA 9303",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_TERM_DIV_RET_LO", "    STA 93F1",
        "    LDA LX_TERM_DIV_RET_HI", "    STA 93F2", "AVO_EXP_JUMP_QDIV_TERM: JMP 0000",
        "LX_TERM_DIV_CONT:",
        "    LDA 9397", "    LDB LX_ZERO", "    SUB", "    JZ AVO_EXP_TERM_RESULT_READY",
        "    LDA 9304", "    LDB LX_FF", "    XOR", "    STA 9304",
        "    LDA 9305", "    LDB LX_FF", "    XOR", "    STA 9305",
        "    LDA 9304", "    LDB LX_ONE", "    ADD", "    STA 9304",
        "    JZ AVO_EXP_TERM_RESULT_CARRY", "    JMP AVO_EXP_TERM_RESULT_READY",
        "AVO_EXP_TERM_RESULT_CARRY:",
        "    LDA 9305", "    LDB LX_ONE", "    ADD", "    STA 9305",
        "AVO_EXP_TERM_RESULT_READY:",
        "    LDA 9304", "    STA 938C", "    LDA 9305", "    STA 938D",
        # Add signed Q8.8 term to sum with explicit low-byte carry.
        "    LDA 938A", "    STA 9393", "    LDA 938C", "    STA 9394",
        "    LDA 9393", "    LDB 9394", "    ADD", "    STA 938A",
        "    LDA 9393", "    LDB LX_SIGN", "    AND", "    STA 9395",
        "    LDA 9394", "    LDB LX_SIGN", "    AND", "    STA 9396",
        "    LDA 9395", "    LDB 9396", "    XOR", "    JZ AVO_EXP_SUM_SAME_SIGN",
        "    LDA 938A", "    LDB LX_SIGN", "    AND", "    JZ AVO_EXP_SUM_CARRY",
        "    JMP AVO_EXP_SUM_NO_CARRY",
        "AVO_EXP_SUM_SAME_SIGN:",
        "    LDA 9395", "    LDB LX_ZERO", "    SUB", "    JZ AVO_EXP_SUM_NO_CARRY",
        "    JMP AVO_EXP_SUM_CARRY",
        "AVO_EXP_SUM_CARRY:",
        "    LDA 938B", "    LDB LX_ONE", "    ADD", "    STA 938B",
        "AVO_EXP_SUM_NO_CARRY:",
        "    LDA 938B", "    LDB 938D", "    ADD", "    STA 938B",
        "    LDA 938E", "    LDB LX_ONE", "    ADD", "    STA 938E",
        "    LDA 938E", "    LDB LX_NINE", "    SUB", "    JN AVO_EXP_TAYLOR_LOOP",
        # Positive k: multiply the Q8.8 result by two exactly k times.
        "    LDA 9391", "    LDB LX_SIGN", "    AND", "    JN AVO_EXP_SCALE_NEG",
        "AVO_EXP_SCALE_POS_LOOP:",
        "    LDA 9391", "    LDB LX_ZERO", "    SUB", "    JZ AVO_EXP_DONE",
        "    LDA 938B", "    LDB LX_SIGN", "    AND", "    JN AVO_EXP_CLAMP_MAX",
        "    LDA 938A", "    LDB LX_SIGN", "    AND", "    JN AVO_EXP_SCALE_POS_CARRY",
        "    LDA 938A", "    LDB 938A", "    ADD", "    STA 938A",
        "    LDA 938B", "    LDB 938B", "    ADD", "    STA 938B", "    JMP AVO_EXP_SCALE_POS_NEXT",
        "AVO_EXP_SCALE_POS_CARRY:",
        "    LDA 938A", "    LDB 938A", "    ADD", "    STA 938A",
        "    LDA 938B", "    LDB 938B", "    ADD", "    LDB LX_ONE", "    ADD", "    STA 938B",
        "AVO_EXP_SCALE_POS_NEXT:",
        "    LDA 938B", "    LDB LX_SIGN", "    AND", "    JN AVO_EXP_CLAMP_MAX",
        "    LDA 9391", "    LDB LX_ONE", "    SUB", "    STA 9391", "    JMP AVO_EXP_SCALE_POS_LOOP",
        # Negative k: add half an output unit before repeated division by two.
        "AVO_EXP_SCALE_NEG:",
        "    LDA 9391", "    LDB LX_FF", "    XOR", "    STA 9391",
        "    LDA 9391", "    LDB LX_ONE", "    ADD", "    STA 9391",
        "    LDA LX_ONE", "    STA 9392", "    LDA LX_ZERO", "    STA 9393",
        "    LDA 9391", "    LDB LX_ONE", "    SUB", "    STA 9394",
        "AVO_EXP_BIAS_LOOP:",
        "    LDA 9394", "    LDB LX_ZERO", "    SUB", "    JZ AVO_EXP_BIAS_DONE",
        "    LDA 9392", "    LDB LX_SIGN", "    AND", "    JN AVO_EXP_BIAS_CARRY",
        "    LDA 9392", "    LDB 9392", "    ADD", "    STA 9392",
        "    LDA 9393", "    LDB 9393", "    ADD", "    STA 9393", "    JMP AVO_EXP_BIAS_NEXT",
        "AVO_EXP_BIAS_CARRY:",
        "    LDA 9392", "    LDB 9392", "    ADD", "    STA 9392",
        "    LDA 9393", "    LDB 9393", "    ADD", "    LDB LX_ONE", "    ADD", "    STA 9393",
        "AVO_EXP_BIAS_NEXT:",
        "    LDA 9394", "    LDB LX_ONE", "    SUB", "    STA 9394", "    JMP AVO_EXP_BIAS_LOOP",
        "AVO_EXP_BIAS_DONE:",
        # Add rounding bias as an unsigned 16-bit value. Determine low-byte
        # carry from the three sign bits (A, B, and A+B), not byte equality.
        "    LDA 938A", "    STA 9395", "    LDA 9392", "    STA 9396",
        "    LDA 938A", "    LDB 9392", "    ADD", "    STA 938A",
        "    LDA 9395", "    LDB LX_SIGN", "    AND", "    STA 9395",
        "    LDA 9396", "    LDB LX_SIGN", "    AND", "    STA 9396",
        "    LDA 938A", "    LDB LX_SIGN", "    AND", "    STA 9397",
        "    LDA 9395", "    LDB 9396", "    XOR", "    JZ AVO_EXP_BIAS_SAME_SIGN",
        "    LDA 9397", "    LDB LX_ZERO", "    SUB", "    JZ AVO_EXP_BIAS_ADD_CARRY",
        "    JMP AVO_EXP_BIAS_NO_CARRY",
        "AVO_EXP_BIAS_SAME_SIGN:",
        "    LDA 9395", "    LDB LX_ZERO", "    SUB", "    JN AVO_EXP_BIAS_ADD_CARRY",
        "    JMP AVO_EXP_BIAS_NO_CARRY",
        "AVO_EXP_BIAS_ADD_CARRY:",
        "    LDA 938B", "    LDB LX_ONE", "    ADD", "    STA 938B",
        "AVO_EXP_BIAS_NO_CARRY:",
        "    LDA 938B", "    LDB 9393", "    ADD", "    STA 938B",
        "AVO_EXP_SCALE_NEG_LOOP:",
        "    LDA 9391", "    LDB LX_ZERO", "    SUB", "    JZ AVO_EXP_DONE",
        "    LDA 938A", "    STA 9300", "    LDA 938B", "    STA 9301",
        "    LDA LX_ZERO", "    STA 9302", "    LDA LX_TWO", "    STA 9303",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_SCALE_DIV_RET_LO", "    STA 93F1",
        "    LDA LX_SCALE_DIV_RET_HI", "    STA 93F2", "AVO_EXP_JUMP_QDIV_SCALE: JMP 0000",
        "LX_SCALE_DIV_CONT:",
        "    LDA 9304", "    STA 938A", "    LDA 9305", "    STA 938B",
        "    LDA 9391", "    LDB LX_ONE", "    SUB", "    STA 9391", "    JMP AVO_EXP_SCALE_NEG_LOOP",
        "AVO_EXP_DONE:",
        "    LDA 938A", "    STA 9304", "    LDA 938B", "    STA 9305", "JMP AVO_EXP_RETURN",
        "AVO_EXP_CLAMP_MAX:",
        "    LDA LX_FF", "    STA 9304", "    LDA LX_7F", "    STA 9305", "    JMP AVO_EXP_RETURN",
        "AVO_EXP_OVERFLOW:",
        "    LDA LX_FF", "    STA 9304", "    LDA LX_7F", "    STA 9305", "    LDA LX_THREE", "    STA 93EF", "    JMP AVO_EXP_RETURN",
        "AVO_EXP_UNDERFLOW:",
        "    LDA LX_ZERO", "    STA 9304", "    STA 9305", "    JMP AVO_EXP_RETURN",
        "AVO_EXP_RETURN:",
        "    LDA 9386", "    STA 93F1", "    LDA 9387", "    STA 93F2", "    JMP 93F0",

        # Local constants and return-address placeholders.
        "LX_ZERO: DB 00", "LX_ONE: DB 01", "LX_TWO: DB 02", "LX_THREE: DB 03",
        "LX_FOUR: DB 04", "LX_FIVE: DB 05", "LX_SIX: DB 06", "LX_EIGHT: DB 08", "LX_NINE: DB 09", "LX_SIGN: DB 80", "LX_FF: DB FF",
        "LX_7F: DB 7F", "LX_177: DB B1", "LX_178: DB B2", "LX_4F: DB 4F",
        "LX_4E: DB 4E", "LX_DA: DB DA", "LX_F9: DB F9", "LX_C0: DB C0", "LX_JMP: DB C0",
        "LX_DIV_UP_RET_LO: DB 00", "LX_DIV_UP_RET_HI: DB 00",
        "LX_MUL_DOWN_RET_LO: DB 00", "LX_MUL_DOWN_RET_HI: DB 00",
        "LX_ZDIV_RET_LO: DB 00", "LX_ZDIV_RET_HI: DB 00",
        "LX_Z2_RET_LO: DB 00", "LX_Z2_RET_HI: DB 00",
        "LX_Z3_RET_LO: DB 00", "LX_Z3_RET_HI: DB 00",
        "LX_T3_RET_LO: DB 00", "LX_T3_RET_HI: DB 00",
        "LX_Z5_RET_LO: DB 00", "LX_Z5_RET_HI: DB 00",
        "LX_T5_RET_LO: DB 00", "LX_T5_RET_HI: DB 00",
        "LX_TERM_MUL_RET_LO: DB 00", "LX_TERM_MUL_RET_HI: DB 00",
        "LX_TERM_DIV_RET_LO: DB 00", "LX_TERM_DIV_RET_HI: DB 00",
        "LX_SCALE_DIV_RET_LO: DB 00", "LX_SCALE_DIV_RET_HI: DB 00",
    ]
    lines += [
        # -----------------------------------------------------------------
        # pow(base, exponent) = exp(exponent * log(abs(base))). Positive bases
        # accept fractional exponents; negative bases require integer powers.
        # -----------------------------------------------------------------
        "AVO_POW:",
        "    LDA 93F1", "    STA 9398", "    LDA 93F2", "    STA 9399",
        "    LDA 9300", "    STA 939A", "    LDA 9301", "    STA 939B",
        "    LDA 9302", "    STA 939C", "    LDA 9303", "    STA 939D",
        "    LDA LX_ZERO", "    STA 939E", "    STA 93EF",
        # Zero base: 0^0 is defined as 1, positive powers are 0, negative
        # powers are a domain error.
        "    LDA 939A", "    LDB 939B", "    OR", "    JZ AVO_POW_ZERO_BASE",
        # Negative base must have an integral Q8.8 exponent.
        "    LDA 939B", "    LDB LX_SIGN", "    AND", "    JN AVO_POW_NEG_BASE",
        "    JMP AVO_POW_LOG_CALL",
        "AVO_POW_NEG_BASE:",
        "    LDA 939C", "    LDB LX_ZERO", "    SUB", "    JZ AVO_POW_NEG_INTEGER",
        "    JMP AVO_POW_DOMAIN",
        "AVO_POW_NEG_INTEGER:",
        "    LDA 939D", "    LDB LX_ONE", "    AND", "    JZ AVO_POW_NEG_ABS",
        "    LDA LX_ONE", "    STA 939E",
        "AVO_POW_NEG_ABS:",
        "    LDA 939A", "    LDB LX_FF", "    XOR", "    STA 939A",
        "    LDA 939B", "    LDB LX_FF", "    XOR", "    STA 939B",
        "    LDA 939A", "    LDB LX_ONE", "    ADD", "    STA 939A",
        "    JZ AVO_POW_NEG_ABS_HIGH", "    JMP AVO_POW_NEG_ABS_DONE",
        "AVO_POW_NEG_ABS_HIGH:", "    LDA 939B", "    LDB LX_ONE", "    ADD", "    STA 939B",
        "AVO_POW_NEG_ABS_DONE:",
        # |(-128.0)| cannot be represented as positive signed Q8.8; clamp to
        # the closest positive value for the logarithm.
        "    LDA 939B", "    LDB LX_SIGN", "    AND", "    JZ AVO_POW_LOG_CALL",
        "    LDA LX_FF", "    STA 939A", "    LDA LX_7F", "    STA 939B",
        "    JMP AVO_POW_LOG_CALL",
        "AVO_POW_ZERO_BASE:",
        "    LDA 939C", "    LDB 939D", "    OR", "    JZ AVO_POW_ONE",
        "    LDA 939D", "    LDB LX_SIGN", "    AND", "    JN AVO_POW_DOMAIN",
        "    LDA LX_ZERO", "    STA 9304", "    STA 9305", "    JMP AVO_POW_RETURN",
        "AVO_POW_ONE:",
        "    LDA LX_ZERO", "    STA 9304", "    LDA LX_ONE", "    STA 9305", "    JMP AVO_POW_RETURN",
        # log(abs(base)).
        "AVO_POW_LOG_CALL:",
        "    LDA 939A", "    STA 9300", "    LDA 939B", "    STA 9301",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_POW_LOG_RET_LO", "    STA 93F1",
        "    LDA LX_POW_LOG_RET_HI", "    STA 93F2", "AVO_POW_JUMP_LOG: JMP 0000",
        "LX_POW_LOG_CONT:",
        "    LDA 93EF", "    LDB LX_ZERO", "    SUB", "    JZ AVO_POW_LOG_OK",
        "    JMP AVO_POW_RETURN",
        "AVO_POW_LOG_OK:",
        "    LDA 9304", "    STA 939F", "    LDA 9305", "    STA 93A0",
        # Determine sign of log*exponent and take magnitudes.
        "    LDA 93A0", "    LDB LX_SIGN", "    AND", "    STA 93A7",
        "    LDA 939D", "    LDB LX_SIGN", "    AND", "    STA 93A8",
        "    LDA 93A7", "    LDB 93A8", "    XOR", "    JZ AVO_POW_PRODUCT_POSITIVE",
        "    LDA LX_ONE", "    STA 93A9", "    JMP AVO_POW_PRODUCT_SIGN_READY",
        "AVO_POW_PRODUCT_POSITIVE:",
        "    LDA LX_ZERO", "    STA 93A9",
        "AVO_POW_PRODUCT_SIGN_READY:",
        # abs(log) in 93A1/2.
        "    LDA 93A7", "    LDB LX_ZERO", "    SUB", "    JZ AVO_POW_LOG_ABS_POS",
        "    LDA 939F", "    LDB LX_FF", "    XOR", "    STA 93A1",
        "    LDA 93A0", "    LDB LX_FF", "    XOR", "    STA 93A2",
        "    LDA 93A1", "    LDB LX_ONE", "    ADD", "    STA 93A1",
        "    JZ AVO_POW_LOG_ABS_NEG_HIGH", "    JMP AVO_POW_LOG_ABS_READY",
        "AVO_POW_LOG_ABS_NEG_HIGH:", "    LDA 93A2", "    LDB LX_ONE", "    ADD", "    STA 93A2", "    JMP AVO_POW_LOG_ABS_READY",
        "AVO_POW_LOG_ABS_POS:", "    LDA 939F", "    STA 93A1", "    LDA 93A0", "    STA 93A2",
        "AVO_POW_LOG_ABS_READY:",
        # abs(exponent) in 93A3/4 (0x8000 remains unsigned 128).
        "    LDA 939D", "    LDB LX_SIGN", "    AND", "    JN AVO_POW_EXP_ABS_NEG",
        "    LDA 939C", "    STA 93A3", "    LDA 939D", "    STA 93A4", "    JMP AVO_POW_EXP_ABS_READY",
        "AVO_POW_EXP_ABS_NEG:",
        "    LDA 939C", "    LDB LX_FF", "    XOR", "    STA 93A3",
        "    LDA 939D", "    LDB LX_FF", "    XOR", "    STA 93A4",
        "    LDA 93A3", "    LDB LX_ONE", "    ADD", "    STA 93A3",
        "    JZ AVO_POW_EXP_ABS_NEG_HIGH", "    JMP AVO_POW_EXP_ABS_READY",
        "AVO_POW_EXP_ABS_NEG_HIGH:", "    LDA 93A4", "    LDB LX_ONE", "    ADD", "    STA 93A4",
        "AVO_POW_EXP_ABS_READY:",
        # If |log| is below 10/256 (positive product) or 12/256 (negative),
        # the largest representable exponent cannot reach the exp limit.
        "    LDA 93A2", "    LDB LX_ZERO", "    SUB", "    JZ AVO_POW_SMALL_LOG",
        "    JMP AVO_POW_BOUND_CHECK",
        "AVO_POW_SMALL_LOG:",
        "    LDA 93A9", "    LDB LX_ZERO", "    SUB", "    JZ AVO_POW_SMALL_POS",
        "    LDA 93A1", "    LDB LX_TWELVE", "    SUB", "    JN AVO_POW_PRODUCT_SAFE",
        "    JZ AVO_POW_PRODUCT_SAFE", "    JMP AVO_POW_BOUND_CHECK",
        "AVO_POW_SMALL_POS:",
        "    LDA 93A1", "    LDB LX_TEN", "    SUB", "    JN AVO_POW_PRODUCT_SAFE",
        "    JMP AVO_POW_BOUND_CHECK",
        "AVO_POW_BOUND_CHECK:",
        # bound = 4.8515625/abs(log) for positive products, 6/abs(log) for
        # negative products. qdiv returns a Q8.8 unsigned magnitude limit.
        "    LDA 93A9", "    LDB LX_ZERO", "    SUB", "    JZ AVO_POW_BOUND_POSITIVE",
        "    JMP AVO_POW_BOUND_SIX",
        "AVO_POW_BOUND_POSITIVE:",
        "    LDA LX_DA", "    STA 93A5", "    LDA LX_FF", "    STA 93A6", "    JMP AVO_POW_BOUND_CALL",
        "AVO_POW_BOUND_SIX:",
        "    LDA LX_ZERO", "    STA 93A5", "    LDA LX_SIX", "    STA 93A6",
        "AVO_POW_BOUND_CALL:",
        "    LDA 93A5", "    STA 9300", "    LDA 93A6", "    STA 9301",
        "    LDA 93A1", "    STA 9302", "    LDA 93A2", "    STA 9303",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_POW_BOUND_RET_LO", "    STA 93F1",
        "    LDA LX_POW_BOUND_RET_HI", "    STA 93F2", "AVO_POW_JUMP_QDIV_BOUND: JMP 0000",
        "LX_POW_BOUND_CONT:",
        "    LDA 9305", "    LDB LX_SIGN", "    AND", "    JN AVO_POW_PRODUCT_SAFE",
        # Reload the unmasked high byte: AND above is only a sign test.
        "    LDA 9305", "    STA 93A6", "    LDA 9304", "    STA 93A5",
        # Compare unsigned high bytes. A high byte of 0x80 means |exp|=128.
        "    LDA 93A4", "    LDB LX_SIGN", "    AND", "    JN AVO_POW_LIMIT_EXCEEDED",
        "    LDA 93A4", "    LDB 93A6", "    SUB", "    JN AVO_POW_PRODUCT_SAFE",
        "    JZ AVO_POW_COMPARE_LOW", "    JMP AVO_POW_LIMIT_EXCEEDED",
        "AVO_POW_COMPARE_LOW:",
        # Unsigned low-byte compare via sign-bit split.
        "    LDA 93A3", "    LDB LX_SIGN", "    AND", "    STA 93AA",
        "    LDA 93A5", "    LDB LX_SIGN", "    AND", "    STA 93AB",
        "    LDA 93AA", "    LDB 93AB", "    XOR", "    JZ AVO_POW_LOW_SAME_SIGN",
        "    LDA 93AA", "    LDB LX_ZERO", "    SUB", "    JZ AVO_POW_PRODUCT_SAFE", "    JMP AVO_POW_LIMIT_EXCEEDED",
        "AVO_POW_LOW_SAME_SIGN:",
        "    LDA 93A3", "    LDB LX_7F", "    AND", "    STA 93AA",
        "    LDA 93A5", "    LDB LX_7F", "    AND", "    STA 93AB",
        "    LDA 93AA", "    LDB 93AB", "    SUB", "    JN AVO_POW_PRODUCT_SAFE",
        "    JZ AVO_POW_PRODUCT_SAFE", "    JMP AVO_POW_LIMIT_EXCEEDED",
        "AVO_POW_LIMIT_EXCEEDED:",
        "    LDA 93A9", "    LDB LX_ZERO", "    SUB", "    JZ AVO_POW_OVERFLOW",
        "    LDA LX_ZERO", "    STA 9304", "    STA 9305", "    STA 93EF", "    JMP AVO_POW_RETURN",
        "AVO_POW_OVERFLOW:",
        "    LDA LX_FF", "    STA 9304", "    LDA LX_7F", "    STA 9305", "    LDA LX_THREE", "    STA 93EF",
        "    JMP AVO_POW_APPLY_SIGN",
        "AVO_POW_PRODUCT_SAFE:",
        # qmul(log(base), exponent), then exp(product).
        "    LDA 939F", "    STA 9300", "    LDA 93A0", "    STA 9301",
        "    LDA 939C", "    STA 9302", "    LDA 939D", "    STA 9303",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_POW_MUL_RET_LO", "    STA 93F1",
        "    LDA LX_POW_MUL_RET_HI", "    STA 93F2", "AVO_POW_JUMP_QMUL: JMP 0000",
        "LX_POW_MUL_CONT:",
        "    LDA 9304", "    STA 9300", "    LDA 9305", "    STA 9301",
        "    LDA LX_JMP", "    STA 93F0", "    LDA LX_POW_EXP_RET_LO", "    STA 93F1",
        "    LDA LX_POW_EXP_RET_HI", "    STA 93F2", "AVO_POW_JUMP_EXP: JMP 0000",
        "LX_POW_EXP_CONT:", "    JMP AVO_POW_APPLY_SIGN",
        "AVO_POW_APPLY_SIGN:",
        "    LDA 939E", "    LDB LX_ZERO", "    SUB", "    JZ AVO_POW_RETURN",
        # If magnitude overflowed, saturate to -128.0; otherwise negate result.
        "    LDA 93EF", "    LDB LX_THREE", "    SUB", "    JZ AVO_POW_NEG_OVERFLOW",
        "    LDA 9304", "    LDB LX_FF", "    XOR", "    STA 9304",
        "    LDA 9305", "    LDB LX_FF", "    XOR", "    STA 9305",
        "    LDA 9304", "    LDB LX_ONE", "    ADD", "    STA 9304",
        "    JZ AVO_POW_NEG_HIGH", "    JMP AVO_POW_RETURN",
        "AVO_POW_NEG_HIGH:", "    LDA 9305", "    LDB LX_ONE", "    ADD", "    STA 9305", "    JMP AVO_POW_RETURN",
        "AVO_POW_NEG_OVERFLOW:",
        "    LDA LX_ZERO", "    STA 9304", "    LDA LX_SIGN", "    STA 9305", "    JMP AVO_POW_RETURN",
        "AVO_POW_DOMAIN:",
        "    LDA LX_ZERO", "    STA 9304", "    STA 9305", "    LDA LX_TWO", "    STA 93EF",
        "    JMP AVO_POW_RETURN",
        "AVO_POW_RETURN:",
        "    LDA 9398", "    STA 93F1", "    LDA 9399", "    STA 93F2", "    JMP 93F0",
        "LX_POW_LOG_RET_LO: DB 00", "LX_POW_LOG_RET_HI: DB 00",
        "LX_POW_BOUND_RET_LO: DB 00", "LX_POW_BOUND_RET_HI: DB 00",
        "LX_POW_MUL_RET_LO: DB 00", "LX_POW_MUL_RET_HI: DB 00",
        "LX_POW_EXP_RET_LO: DB 00", "LX_POW_EXP_RET_HI: DB 00",
        "LX_TEN: DB 0A", "LX_TWELVE: DB 0C",
    ]
    return lines