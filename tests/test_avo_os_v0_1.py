#!/usr/bin/env python3
"""Functional smoke tests for AVO-OS v0.1 using the repository AVO-8 emulator."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from mycpu_assembler import assemble
from emu import CPU


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    source_path = ROOT / "firmware/avo_os_v0.1/AVO_OS_v0.1.asm"
    source = source_path.read_text(encoding="utf-8")
    memory, labels, variables, _initials, _listing = assemble(
        source, mode="rom", default_origin=0x0000, var_origin=0x9000,
        source_path=source_path,
    )
    check(min(memory) == 0 and len(memory) == max(memory) + 1,
          f"ROM image contains an unused address gap: min={min(memory):04X}, "
          f"max={max(memory):04X}, emitted={len(memory)} bytes")
    cpu = CPU(memory)
    idle = labels["INPUT_POLL"]

    def drain():
        result = cpu.run(start=cpu.pc, stop_on_idle=True, idle_pc=idle)
        check(result == "IDLE", f"emulator did not return to input idle state: {result}")
        data = bytes(cpu.output)
        cpu.output.clear()
        return data

    boot = drain_from_reset(cpu, idle)
    check(b"AVO-OS v0.1" in boot, f"boot banner missing; output={boot!r}; pc={cpu.pc:04X}; idle={idle:04X}")
    check(boot.endswith(b"> "), "boot prompt missing")
    check(cpu.m[0x9AE0] == 0x80 and cpu.m[0x9AE3] == 0xC0 and
          cpu.m[0x9AE4] == (labels["SYS_PRINT_BYTE"] & 0xFF) and
          cpu.m[0x9AE5] == (labels["SYS_PRINT_BYTE"] >> 8),
          "boot did not initialize the SYS_PRINT indirect-read trampoline")

    def send(payload):
        cpu.rx.extend(payload)
        data = drain()
        if cpu.m[0x9AB0] != 0x80 or cpu.m[0x9AB3] != 0xC0:
            raise AssertionError(
                f"editor trampoline changed after {payload!r}: "
                f"{bytes(cpu.m[0x9AB0:0x9AB6]).hex()}"
            )
        return data

    out = send(b"HELP\r\n")
    check(b"HELP VER CLS D R P W F C K S G TA TD TL TP TR TC TI" in out, f"HELP response missing; output={out!r}; pc={cpu.pc:04X}; A={cpu.a:02X}; B={cpu.b:02X}; len={cpu.m[0x9001]:02X}; buf={bytes(cpu.m[0x9002:0x9006])!r}; trampoline={bytes(cpu.m[0x9A10:0x9A16])!r}")
    check(out.count(b"> ") == 1, "CRLF produced duplicate prompt after HELP")

    out = send(b"H\r")
    check(b"HELP VER CLS D R P W F C K S G TA TD TL TP TR TC TI" in out, "H help alias failed")
    out = send(b"?\r")
    check(b"HELP VER CLS D R P W F C K S G TA TD TL TP TR TC TI" in out, "? help alias failed")

    out = send(b"VER\r\n")
    check(b"AVO-OS v0.1" in out, "VER response missing")
    check(out.count(b"> ") == 1, "CRLF produced duplicate prompt after VER")

    out = send(b"\x1b[A")
    hist_start = variables["HISTORY"]
    check(bytes(cpu.m[0x9002:0x9005]) == b"VER" and
          cpu.m[variables["LINE_LEN"]] == 3 and
          cpu.m[variables["CURSOR"]] == 3,
          f"Up did not recall previous command: line={bytes(cpu.m[0x9002:0x9006])!r}, len={cpu.m[variables['LINE_LEN']]}, cursor={cpu.m[variables['CURSOR']]}, hist_len={cpu.m[variables['HIST_LEN']]}, hist_count={cpu.m[variables['HIST_COUNT']]}, hist_slot={cpu.m[variables['HIST_SLOT']]}, task_cursor={cpu.m[variables['TASK_CURSOR']]!r}")
    check(b"> VER" in out, f"history redraw did not show recalled command: {out!r}")
    out = send(b"\r")
    check(b"AVO-OS v0.1" in out, f"executing recalled VER failed: {out!r}")

    out = send(b"CLS\r\n")
    check(b"\x1b[2J\x1b[H" in out, "CLS ANSI sequence missing")
    check(out.count(b"> ") == 1, "CRLF produced duplicate prompt after CLS")

    # Four-entry circular history: Up walks older commands, Down walks newer,
    # and Down past the newest entry clears the recalled line.
    send(b"VER\r")
    send(b"HELP\r")
    for expected in (b"HELP", b"VER", b"CLS", b"VER"):
        out = send(b"\x1b[A")
        check(bytes(cpu.m[0x9002:0x9002 + len(expected)]) == expected,
              f"Up history navigation expected {expected!r}, got {bytes(cpu.m[0x9002:0x902A])!r}")
        check(cpu.m[variables["LINE_LEN"]] == len(expected),
              f"Up history length mismatch for {expected!r}")
    for expected in (b"CLS", b"VER", b"HELP", b""):
        out = send(b"\x1b[B")
        check(bytes(cpu.m[0x9002:0x9002 + len(expected)]) == expected,
              f"Down history navigation expected {expected!r}, got {bytes(cpu.m[0x9002:0x902A])!r}")
        check(cpu.m[variables["LINE_LEN"]] == len(expected),
              f"Down history length mismatch for {expected!r}")

    out = send(b"HEXX\x08\x08LP\r")
    check(b"HELP VER CLS D R P W F C K S G TA TD TL TP TR TC TI" in out, "backspace editing did not restore HELP")
    check(out.count(b"> ") == 1, "CR-only Enter produced unexpected prompt count")

    send(b"ABCD")
    check(cpu.m[variables["CURSOR"]] == 4, "cursor did not follow typed characters")
    out = send(b"\x1b[D")
    check(cpu.m[variables["CURSOR"]] == 3 and b"\x1b[D" in out,
          f"left-arrow cursor navigation failed: cursor={cpu.m[variables['CURSOR']]}, output={out!r}")
    send(b"\x1b[H")
    check(cpu.m[variables["CURSOR"]] == 0, "Home did not move cursor to start")
    send(b"\x1b[F")
    check(cpu.m[variables["CURSOR"]] == 4, "End did not move cursor to end")
    out = send(b"X")
    check(bytes(cpu.m[0x9002:0x9007]) == b"ABCDX",
          f"typing after cursor navigation did not append safely: {bytes(cpu.m[0x9002:0x9007])!r}")
    send(b"\x7f")
    check(cpu.m[0x9001] == 4 and cpu.m[variables["CURSOR"]] == 4,
          "backspace did not keep line length and cursor synchronized")
    send(b"\r")

    send(b"ABCD")
    send(b"\x1b[D\x1b[D")
    send(b"X")
    check(bytes(cpu.m[0x9002:0x9007]) == b"ABXCD",
          f"middle insertion did not shift line tail: {bytes(cpu.m[0x9002:0x9007])!r}")
    check(cpu.m[variables["LINE_LEN"]] == 5 and cpu.m[variables["CURSOR"]] == 3,
          "middle insertion did not update line length/cursor")
    send(b"\x1b[3~")
    check(bytes(cpu.m[0x9002:0x9006]) == b"ABXD",
          f"Delete did not remove character at cursor: {bytes(cpu.m[0x9002:0x9006])!r}")
    check(cpu.m[variables["LINE_LEN"]] == 4 and cpu.m[variables["CURSOR"]] == 3,
          "Delete did not update line length/cursor")
    send(b"\r")

    out = send(b"P 8000 FF\r")
    check(b"OK" in out, f"POKE response missing: {out!r}; vars={bytes(cpu.m[0x902B:0x9031])!r}; buf={bytes(cpu.m[0x9002:0x900B])!r}; A={cpu.a:02X}; B={cpu.b:02X}")
    check(cpu.m[0x8000] == 0xFF, f"POKE did not write RAM: {cpu.m[0x8000]:02X}")

    out = send(b"R 8000\r")
    check(b"FF" in out, f"READ command returned wrong byte: {out!r}")

    cpu.m[0x8060:0x8064] = [0x00, 0x7F, 0x80, 0xFF]
    out = send(b"D 8060 04\r")
    check(b"00 7F 80 FF " in out, f"DUMP did not print the requested bytes: {out!r}")
    check(cpu.m[0x8064] == 0x00, "DUMP unexpectedly modified memory")
    out = send(b"D 8060 GG\r")
    check(b"Err" in out, f"DUMP accepted an invalid count: {out!r}")

    # Cooperative scheduler: a task increments a RAM counter then yields.
    task_yield = labels["TASK_YIELD"]
    demo = (ROOT / "examples/avo_os_two_tasks.asm").read_text(encoding="utf-8")
    yield_bytes = f"{task_yield & 0xFF:02X} {(task_yield >> 8) & 0xFF:02X}"
    check(demo.count(yield_bytes) == 2,
          f"two-task demo jump operands do not match TASK_YIELD={task_yield:04X}: {yield_bytes!r}")
    exit_demo = (ROOT / "examples/avo_os_task_exit.asm").read_text(encoding="utf-8")
    exit_bytes = f"{labels['TASK_EXIT'] & 0xFF:02X} {(labels['TASK_EXIT'] >> 8) & 0xFF:02X}"
    check(exit_demo.count(exit_bytes) == 1,
          f"one-shot task demo jump operand does not match TASK_EXIT={labels['TASK_EXIT']:04X}: {exit_bytes!r}")
    cpu.m[0x8200] = 0
    cpu.m[0x8100:0x810A] = [
        0x80, 0x00, 0x82,  # LDA 8200
        0xA0,              # INC A
        0x60, 0x00, 0x82,  # STA 8200
        0xC0, task_yield & 0xFF, (task_yield >> 8) & 0xFF,
    ]
    try:
        out = send(b"TA 0 8100\r")
    except Exception as exc:
        raise AssertionError(
            f"TA execution failed: {exc}; pc={cpu.pc:04X}; "
            f"9AB0={bytes(cpu.m[0x9AB0:0x9AB6]).hex()}; "
            f"9AD0={bytes(cpu.m[0x9AD0:0x9AD3]).hex()}; "
            f"task_state={bytes(cpu.m[variables['TASK_CURSOR']:variables['TASK3_YIELDS']+1]).hex()}"
        ) from exc
    check(b"OK" in out, f"TA failed to register task 0: {out!r}")
    check(cpu.m[variables["TASK0_ACTIVE"]] == 1, "TA did not activate task slot 0")
    check(cpu.m[variables["TASK0_RUNS"]] == 0,
          "TA did not reset the registered task's dispatch count")
    check(cpu.m[variables["TASK0_YIELDS"]] == 0,
          "TA did not reset the registered task's yield count")
    check(cpu.m[variables["TASK0_LO"]] == 0x00 and
          cpu.m[variables["TASK0_HI"]] == 0x81,
          "TA stored an incorrect task entry address")

    out = send(b"TL\r")
    check(b"0 ON 8100 R=00" in out,
          f"TL did not show active slot 0, address and zero dispatch count: {out!r}")
    check(b"1 OFF 0000 R=00" in out and b"2 OFF 0000 R=00" in out and
          b"3 OFF 0000 R=00" in out,
          f"TL did not show inactive slots and their zero dispatch counts: {out!r}")
    out = send(b"TI 0\r")
    check(b"0 ON 8100 R=00 Y=00" in out,
          f"TI did not show detailed slot 0 information: {out!r}")
    out = send(b"TI 3\r")
    check(b"3 OFF 0000 R=00 Y=00" in out,
          f"TI did not show detailed information for inactive slot 3: {out!r}")
    out = send(b"TI 4\r")
    check(b"Err" in out, f"TI accepted invalid slot 4: {out!r}")
    out = send(b"TI 00\r")
    check(b"Err" in out, f"TI accepted an extra slot digit: {out!r}")
    out = send(b"TI X\r")
    check(b"Err" in out, f"TI accepted a non-hex slot argument: {out!r}")

    result = cpu.run(start=cpu.pc, stop=0x8100)
    check(result == "STOP" and cpu.pc == 0x8100,
          f"scheduler did not dispatch task 0: result={result}, pc={cpu.pc:04X}")
    result = cpu.run(start=cpu.pc, stop=task_yield)
    check(result == "STOP" and cpu.m[0x8200] == 1,
          f"task 0 did not complete its first step: result={result}, counter={cpu.m[0x8200]}")
    check(cpu.m[variables["TASK0_RUNS"]] == 1,
          "scheduler did not count the first dispatch of task 0")
    result = cpu.run(start=cpu.pc, stop=labels["INPUT_POLL"])
    check(result == "STOP", "TASK_YIELD did not return to the UART input loop")
    check(cpu.m[variables["TASK0_YIELDS"]] == 1,
          "TASK_YIELD did not increment slot 0 yield counter")
    out = send(b"TI 0\r")
    check(b"0 ON 8100 R=01 Y=01" in out,
          f"TI did not report first task launch and yield: {out!r}")
    result = cpu.run(start=cpu.pc, stop=0x8100)
    check(result == "STOP" and cpu.pc == 0x8100,
          f"scheduler did not revisit task 0 after a round-robin scan: result={result}, pc={cpu.pc:04X}")
    result = cpu.run(start=cpu.pc, stop=task_yield)
    check(result == "STOP" and cpu.m[0x8200] == 2,
          f"task 0 did not complete its second step: counter={cpu.m[0x8200]}")
    check(cpu.m[variables["TASK0_RUNS"]] == 2,
          "scheduler did not count the second dispatch of task 0")
    result = cpu.run(start=cpu.pc, stop=labels["INPUT_POLL"])
    check(result == "STOP", "second task 0 step did not yield to input loop")
    check(cpu.m[variables["TASK0_YIELDS"]] == 2,
          "second TASK_YIELD did not increment slot 0 yield counter")
    out = send(b"TI 0\r")
    check(b"0 ON 8100 R=02 Y=02" in out,
          f"TI did not report second task launch and yield: {out!r}")

    # Dispatch count is an 8-bit value and wraps naturally from FF to 00.
    cpu.m[variables["TASK0_RUNS"]] = 0xFF
    cpu.m[variables["TASK_CURSOR"]] = 0
    result = cpu.run(start=labels["SCHED_POLL"], stop=0x8100)
    check(result == "STOP" and cpu.pc == 0x8100,
          f"scheduler did not dispatch task 0 for wraparound test: {result}")
    check(cpu.m[variables["TASK0_RUNS"]] == 0,
          "dispatch count did not wrap from FF to 00")
    result = cpu.run(start=cpu.pc, stop=task_yield)
    check(result == "STOP", "task 0 did not run during dispatch-count wraparound test")
    result = cpu.run(start=cpu.pc, stop=labels["INPUT_POLL"])
    check(result == "STOP", "wraparound test task did not yield to input loop")
    check(cpu.m[variables["TASK0_YIELDS"]] == 3,
          "wraparound task yield did not increment slot 0 yield counter")

    out = send(b"TD 0\r")
    check(b"OK" in out, f"TD failed to disable task 0: {out!r}")
    check(cpu.m[variables["TASK0_ACTIVE"]] == 0, "TD did not clear task slot 0")
    check(cpu.m[variables["TASK0_RUNS"]] == 0,
          "TD unexpectedly changed the accumulated dispatch count")
    check(cpu.m[variables["TASK0_YIELDS"]] == 3,
          "TD unexpectedly changed the accumulated yield count")
    # Two independent tasks must both make progress during round-robin dispatch.
    cpu.m[0x8200] = 0
    cpu.m[0x8201] = 0
    cpu.m[0x8100:0x810A] = [
        0x80, 0x00, 0x82, 0xA0, 0x60, 0x00, 0x82,
        0xC0, task_yield & 0xFF, (task_yield >> 8) & 0xFF,
    ]
    cpu.m[0x8110:0x811A] = [
        0x80, 0x01, 0x82, 0xA0, 0x60, 0x01, 0x82,
        0xC0, task_yield & 0xFF, (task_yield >> 8) & 0xFF,
    ]
    out = send(b"TA 0 8100\r")
    check(b"OK" in out, f"TA failed to register task 0 in two-task test: {out!r}")
    check(cpu.m[variables["TASK0_RUNS"]] == 0,
          "TA replacement did not reset task 0 dispatch count")
    check(cpu.m[variables["TASK0_YIELDS"]] == 0,
          "TA replacement did not reset task 0 yield count")
    out = send(b"TA 1 8110\r")
    check(b"OK" in out, f"TA failed to register task 1 in two-task test: {out!r}")
    check(cpu.m[variables["TASK1_RUNS"]] == 0,
          "TA registration did not initialize task 1 dispatch count")
    check(cpu.m[variables["TASK1_YIELDS"]] == 0,
          "TA registration did not initialize task 1 yield count")
    cpu.m[variables["TASK_CURSOR"]] = 0
    out = send(b"TL\r")
    check(b"0 ON 8100 R=00" in out and b"1 ON 8110 R=00" in out,
          f"TL did not show both registered tasks and zero dispatch counts: {out!r}")
    # The scheduler's cursor starts at slot 0. Each task yields back to INPUT_POLL.
    for slot, address, counter_addr in ((0, 0x8100, 0x8200), (1, 0x8110, 0x8201)):
        result = cpu.run(start=cpu.pc, stop=address)
        check(result == "STOP" and cpu.pc == address,
              f"scheduler did not dispatch task {slot}: result={result}, pc={cpu.pc:04X}")
        result = cpu.run(start=cpu.pc, stop=task_yield)
        check(result == "STOP" and cpu.m[counter_addr] == 1,
              f"task {slot} did not increment its own counter: {cpu.m[counter_addr]}")
        run_var = variables[f"TASK{slot}_RUNS"]
        yield_var = variables[f"TASK{slot}_YIELDS"]
        check(cpu.m[run_var] == 1,
              f"scheduler did not count the dispatch of task {slot}")
        result = cpu.run(start=cpu.pc, stop=labels["INPUT_POLL"])
        check(result == "STOP", f"task {slot} did not yield to input loop")
        check(cpu.m[yield_var] == 1,
              f"scheduler did not count TASK_YIELD for task {slot}")
    check(cpu.m[0x8200] == 1 and cpu.m[0x8201] == 1,
          "two-task round-robin did not update both independent counters")
    out = send(b"TL\r")
    check(b"0 ON 8100 R=01" in out and b"1 ON 8110 R=01" in out,
          f"TL did not show incremented dispatch counts: {out!r}")
    out = send(b"TI 1\r")
    check(b"1 ON 8110 R=01 Y=01" in out,
          f"TI did not show slot 1 launch and yield counts: {out!r}")

    # TP pauses only ON; the scheduler skips the slot until TR resumes it.
    out = send(b"TP 1\r")
    check(b"OK" in out and cpu.m[variables["TASK1_ACTIVE"]] == 3,
          f"TP did not change slot 1 to PAUSE: {out!r}")
    out = send(b"TL\r")
    check(b"1 PAUSE 8110 R=01" in out,
          f"TL did not display PAUSE state: {out!r}")
    out = send(b"TI 1\r")
    check(b"1 PAUSE 8110 R=01 Y=01" in out,
          f"TI did not preserve paused task diagnostics: {out!r}")
    out = send(b"TP 1\r")
    check(b"Err" in out, f"TP accepted an already paused task: {out!r}")
    cpu.m[variables["TASK_CURSOR"]] = 1
    result = cpu.run(start=labels["SCHED_POLL"], stop=labels["INPUT_POLL"])
    check(result == "STOP" and cpu.m[variables["TASK1_RUNS"]] == 1 and
          cpu.m[0x8201] == 1,
          "scheduler dispatched a paused task")
    out = send(b"TR 1\r")
    check(b"OK" in out and cpu.m[variables["TASK1_ACTIVE"]] == 1,
          f"TR did not resume slot 1: {out!r}")
    check(cpu.m[variables["TASK1_RUNS"]] == 1 and
          cpu.m[variables["TASK1_YIELDS"]] == 1,
          "TR did not preserve paused task counters")
    out = send(b"TR 1\r")
    check(b"Err" in out, f"TR accepted a task that was already ON: {out!r}")
    cpu.m[variables["TASK_CURSOR"]] = 1
    result = cpu.run(start=labels["SCHED_POLL"], stop=0x8110)
    check(result == "STOP" and cpu.pc == 0x8110,
          f"scheduler did not dispatch resumed task: {result}, pc={cpu.pc:04X}")
    result = cpu.run(start=cpu.pc, stop=task_yield)
    check(result == "STOP" and cpu.m[0x8201] == 2,
          f"resumed task did not continue from its entry: {result}")
    result = cpu.run(start=cpu.pc, stop=labels["INPUT_POLL"])
    check(result == "STOP" and cpu.m[variables["TASK1_RUNS"]] == 2 and
          cpu.m[variables["TASK1_YIELDS"]] == 2,
          "resumed task did not update dispatch/yield counters")

    out = send(b"TD 1\r")
    check(b"OK" in out and cpu.m[variables["TASK1_ACTIVE"]] == 0,
          f"TD did not disable second task: {out!r}")
    check(cpu.m[variables["TASK1_RUNS"]] == 2,
          "TD did not preserve the disabled task's dispatch count")
    check(cpu.m[variables["TASK1_YIELDS"]] == 2,
          "TD did not preserve the disabled task's yield count")
    out = send(b"TR 1\r")
    check(b"Err" in out, f"TR resumed an OFF slot: {out!r}")
    out = send(b"TP 1\r")
    check(b"Err" in out, f"TP accepted an OFF slot: {out!r}")
    out = send(b"TA 1 8110\r")
    check(b"OK" in out and cpu.m[variables["TASK1_RUNS"]] == 0,
          "re-registering a task did not reset its dispatch count")
    check(cpu.m[variables["TASK1_YIELDS"]] == 0,
          "re-registering a task did not reset its yield count")

    # TASK_EXIT permanently completes the current slot without counting a yield.
    task_exit = labels["TASK_EXIT"]
    cpu.m[0x8202] = 0
    cpu.m[0x8120:0x812A] = [
        0x80, 0x02, 0x82,  # LDA 8202
        0xA0,              # INC A
        0x60, 0x02, 0x82,  # STA 8202
        0xC0, task_exit & 0xFF, (task_exit >> 8) & 0xFF,
    ]
    out = send(b"TA 2 8120\r")
    check(b"OK" in out and cpu.m[variables["TASK2_ACTIVE"]] == 1,
          f"TA did not activate one-shot task 2: {out!r}")
    cpu.m[variables["TASK_CURSOR"]] = 2
    result = cpu.run(start=labels["SCHED_POLL"], stop=0x8120)
    check(result == "STOP" and cpu.pc == 0x8120,
          f"scheduler did not dispatch one-shot task: {result}, pc={cpu.pc:04X}")
    result = cpu.run(start=cpu.pc, stop=task_exit)
    check(result == "STOP" and cpu.m[0x8202] == 1,
          f"one-shot task did not reach TASK_EXIT after its work: {result}")
    result = cpu.run(start=cpu.pc, stop=labels["INPUT_POLL"])
    check(result == "STOP", f"TASK_EXIT did not return to input loop: {result}")
    check(cpu.m[variables["TASK2_ACTIVE"]] == 2,
          "TASK_EXIT did not mark slot 2 DONE")
    check(cpu.m[variables["TASK2_RUNS"]] == 1,
          "TASK_EXIT changed or lost the dispatch count")
    check(cpu.m[variables["TASK2_YIELDS"]] == 0,
          "TASK_EXIT incorrectly incremented the yield count")
    out = send(b"TL\r")
    check(b"2 DONE 8120 R=01" in out,
          f"TL did not show a completed task: {out!r}")
    out = send(b"TI 2\r")
    check(b"2 DONE 8120 R=01 Y=00" in out,
          f"TI did not preserve completed task details: {out!r}")
    out = send(b"TR 2\r")
    check(b"Err" in out, f"TR resumed a DONE slot: {out!r}")
    out = send(b"TP 2\r")
    check(b"Err" in out, f"TP accepted a DONE slot: {out!r}")

    # A DONE slot is skipped even if the round-robin cursor reaches it again; it is not implicitly restarted.
    cpu.m[variables["TASK_CURSOR"]] = 2
    result = cpu.run(start=labels["SCHED_POLL"], stop=labels["INPUT_POLL"])
    check(result == "STOP" and cpu.m[variables["TASK2_RUNS"]] == 1 and
          cpu.m[0x8202] == 1,
          "scheduler dispatched a DONE task again")

    out = send(b"TD 2\r")
    check(b"OK" in out and cpu.m[variables["TASK2_ACTIVE"]] == 0,
          f"TD did not change DONE to OFF: {out!r}")
    check(cpu.m[variables["TASK2_RUNS"]] == 1 and
          cpu.m[variables["TASK2_YIELDS"]] == 0,
          "TD unexpectedly changed completed task counters")
    out = send(b"TA 2 8120\r")
    check(b"OK" in out and cpu.m[variables["TASK2_ACTIVE"]] == 1 and
          cpu.m[variables["TASK2_RUNS"]] == 0 and
          cpu.m[variables["TASK2_YIELDS"]] == 0,
          "TA did not re-arm a completed task with fresh counters")

    out = send(b"TC 0\r")
    check(b"Err" in out, f"TC accepted an unexpected argument: {out!r}")
    # Seed every slot with a runnable, yielding task, then verify TC clears
    # state, entry addresses and the round-robin cursor.
    slot_vars = (
        ("TASK0_ACTIVE", "TASK0_LO", "TASK0_HI", "TASK0_RUNS", "TASK0_YIELDS"),
        ("TASK1_ACTIVE", "TASK1_LO", "TASK1_HI", "TASK1_RUNS", "TASK1_YIELDS"),
        ("TASK2_ACTIVE", "TASK2_LO", "TASK2_HI", "TASK2_RUNS", "TASK2_YIELDS"),
        ("TASK3_ACTIVE", "TASK3_LO", "TASK3_HI", "TASK3_RUNS", "TASK3_YIELDS"),
    )
    for slot, (active_var, lo_var, hi_var, runs_var, yields_var) in enumerate(slot_vars):
        address = 0x8100 + slot * 0x10
        cpu.m[address:address + 3] = [
            0xC0, task_yield & 0xFF, (task_yield >> 8) & 0xFF
        ]
        cpu.m[variables[active_var]] = 1
        cpu.m[variables[lo_var]] = address & 0xFF
        cpu.m[variables[hi_var]] = address >> 8
        cpu.m[variables[runs_var]] = slot + 0x20
        cpu.m[variables[yields_var]] = slot + 0x10
    cpu.m[variables["TASK_CURSOR"]] = 3
    out = send(b"TC\r")
    check(b"OK" in out, f"TC did not report success: {out!r}")
    check(cpu.m[variables["TASK_CURSOR"]] == 0,
          "TC did not reset the round-robin cursor")
    for active_var, lo_var, hi_var, runs_var, yields_var in slot_vars:
        check(cpu.m[variables[active_var]] == 0,
              f"TC left {active_var} enabled")
        check(cpu.m[variables[lo_var]] == 0 and cpu.m[variables[hi_var]] == 0,
              f"TC did not clear {lo_var}/{hi_var}")
        check(cpu.m[variables[runs_var]] == 0,
              f"TC did not clear dispatch counter {runs_var}")
        check(cpu.m[variables[yields_var]] == 0,
              f"TC did not clear yield counter {yields_var}")

    out = send(b"TA 4 8100\r")
    check(b"Err" in out, f"TA accepted out-of-range slot 4: {out!r}")
    out = send(b"TA 0 7FFF\r")
    check(b"Err" in out, f"TA accepted a non-RAM entry point: {out!r}")
    out = send(b"TA 0 9000\r")
    check(b"Err" in out, f"TA accepted an OS-reserved SRAM entry point: {out!r}")
    out = send(b"TA 0 9FFD\r")
    check(b"Err" in out, f"TA accepted the UART/MMIO address range: {out!r}")

    for value in (b"80", b"7F", b"00"):
        send(b"P 8000 " + value + b"\r")
        out = send(b"R 8000\r")
        check(value in out, f"READ failed for boundary value {value!r}: {out!r}")

    out = send(b"W 8030 04 11 22 33 44\r")
    check(b"OK" in out, f"WRITE block response missing: {out!r}")
    check(bytes(cpu.m[0x8030:0x8034]) == bytes([0x11, 0x22, 0x33, 0x44]),
          f"WRITE block data mismatch: {bytes(cpu.m[0x8030:0x8034])!r}")
    check(cpu.m[0x8034] == 0x00, "WRITE block modified byte after requested count")

    max_payload = b"W 8040 0A " + b" ".join(f"{n:02X}".encode("ascii") for n in range(10)) + b"\r"
    out = send(max_payload)
    check(b"OK" in out, f"maximum 10-byte WRITE failed: {out!r}")
    check(bytes(cpu.m[0x8040:0x804A]) == bytes(range(10)),
          f"maximum WRITE data mismatch: {bytes(cpu.m[0x8040:0x804A])!r}")
    check(cpu.m[0x804A] == 0x00, "maximum WRITE modified byte after requested count")

    out = send(b"W 8050 02 AA\r")
    check(b"Err" in out, f"short WRITE data was not rejected: {out!r}")
    check(bytes(cpu.m[0x8050:0x8052]) == b"\x00\x00",
          "short WRITE unexpectedly modified memory")

    out = send(b"W 8050 01 G0\r")
    check(b"Err" in out, f"invalid WRITE hex was not rejected: {out!r}")
    check(cpu.m[0x8050] == 0x00, "invalid WRITE unexpectedly modified memory")

    out = send(b"W 8050 0B 00 00 00 00 00 00 00 00 00 00\r")
    check(b"Err" in out, f"WRITE count above 10 was not rejected: {out!r}")
    check(cpu.m[0x8050] == 0x00, "oversized WRITE unexpectedly modified memory")

    prompt = labels["PROMPT"]
    cpu.m[0x8100:0x8108] = [
        0x81, ord("X"), 0x60, 0xFF, 0x9F, 0xC0,
        prompt & 0xFF, (prompt >> 8) & 0xFF,
    ]
    out = send(b"G 8100\r")
    check(b"X" in out and out.endswith(b"X\r\n> "),
          f"G did not execute RAM program and return on a fresh terminal line: {out!r}")

    out = send(b"F 8010 04 AA\r")
    check(b"OK" in out, f"FILL response missing: {out!r}")
    check(bytes(cpu.m[0x8010:0x8014]) == bytes([0xAA] * 4),
          f"FILL wrote incorrect range: {bytes(cpu.m[0x8010:0x8014])!r}")
    check(cpu.m[0x8014] == 0x00, "FILL wrote beyond requested count")

    out = send(b"C 8010 8020 04\r")
    check(b"OK" in out, f"COPY response missing: {out!r}")
    check(bytes(cpu.m[0x8020:0x8024]) == bytes([0xAA] * 4),
          f"COPY wrote incorrect range: {bytes(cpu.m[0x8020:0x8024])!r}")
    check(cpu.m[0x8024] == 0x00, "COPY wrote beyond requested count")

    out = send(b"K 8020 04\r")
    check(b"A8" in out, f"CHECKSUM returned wrong value for four AA bytes: {out!r}")

    out = send(b"S 8020 04 AA\r")
    check(b"Found 8020" in out, f"SEARCH did not report matching address: {out!r}")
    out = send(b"S 8020 04 BB\r")
    check(b"Not found" in out, f"SEARCH miss was not reported: {out!r}")

    out = send(b"P 8001 G0\r")
    check(b"Err" in out, f"invalid POKE hex was not rejected: {out!r}")
    check(cpu.m[0x8001] == 0x00, "invalid POKE unexpectedly modified RAM")

    out = send(b"NOPE\n")
    check(b"Unknown" in out, "unknown command response missing")
    check(out.count(b"> ") == 1, "LF-only Enter produced unexpected prompt count")

    test_system_api(source, source_path)
    test_system_api_v0_2(source, source_path)
    test_system_api_print(source, source_path)
    test_system_api_getc(source, source_path)
    test_optional_watchdog(source, source_path)

    print("PASS: boot banner and prompt")
    print("PASS: HELP / H / ? / VER / CLS / DUMP / memory commands")
    print("PASS: cooperative four-slot scheduler / TA / TD / TP / TR / TL / TI / TC / TASK_YIELD / TASK_EXIT / DONE / PAUSE")
    print("PASS: system API / SYS_PUTC / SYS_TASK_ID / SYS_YIELD / SYS_EXIT")
    print("PASS: CRLF is treated as one Enter")
    print("PASS: four-entry Up/Down command history")
    print("PASS: CR-only and LF-only Enter")
    print("PASS: backspace, middle insertion and Delete editing")
    print("PASS: hexadecimal POKE / READ / W / G / FILL / COPY / CHECKSUM / SEARCH and invalid-digit rejection")
    print("PASS: unknown command")
    print("PASS: optional hardware watchdog / CPU reset / culprit-slot report")
    print("AVO-OS v0.1 emulator smoke tests: 8/8 passed")


def test_system_api(source, source_path):
    memory, labels, variables, _initials, _listing = assemble(
        source, mode="rom", default_origin=0x0000, var_origin=0x9000,
        source_path=source_path,
    )
    cpu = CPU(memory)
    # The boot routine normally installs this RAM indirect-JMP trampoline.
    cpu.m[0x9AD0] = 0xC0

    # Returning API calls use the shared RAM trampoline at 9AD0:
    # JMP [9AD1:9AD2]. Verify PUTC returns to the caller's continuation.
    cpu.m[0x9AD1] = 0x00
    cpu.m[0x9AD2] = 0x82
    cpu.a = ord("Z")
    result = cpu.run(start=labels["SYS_PUTC"], stop=0x8200)
    check(result == "STOP" and cpu.pc == 0x8200,
          f"SYS_PUTC did not return through the system trampoline: {result}")
    check(bytes(cpu.output).endswith(b"Z"),
          f"SYS_PUTC did not transmit A: {bytes(cpu.output)!r}")
    check(cpu.a == ord("Z"), "SYS_PUTC unexpectedly changed register A")

    # SYS_TASK_ID returns the current round-robin slot in A.
    cpu.m[variables["TASK_CURSOR"]] = 3
    cpu.m[0x9AD1] = 0x01
    cpu.m[0x9AD2] = 0x82
    result = cpu.run(start=labels["SYS_TASK_ID"], stop=0x8201)
    check(result == "STOP" and cpu.a == 3,
          f"SYS_TASK_ID returned the wrong slot: result={result}, A={cpu.a:02X}")

    # SYS_YIELD is a non-returning service and accounts a normal yield.
    cpu.m[variables["TASK_CURSOR"]] = 1
    result = cpu.run(start=labels["SYS_YIELD"], stop=labels["INPUT_POLL"])
    check(result == "STOP" and cpu.m[variables["TASK1_YIELDS"]] == 1,
          "SYS_YIELD did not enter the scheduler and increment the yield counter")

    # SYS_EXIT is non-returning and marks the active slot DONE.
    cpu.m[variables["TASK_CURSOR"]] = 2
    result = cpu.run(start=labels["SYS_EXIT"], stop=labels["INPUT_POLL"])
    check(result == "STOP" and cpu.m[variables["TASK2_ACTIVE"]] == 2,
          "SYS_EXIT did not mark the current task DONE")


def test_system_api_v0_2(source, source_path):
    memory, labels, variables, _initials, _listing = assemble(
        source, mode="rom", default_origin=0x0000, var_origin=0x9000,
        source_path=source_path,
    )
    cpu = CPU(memory)
    cpu.m[0x9AD0] = 0xC0

    # SYS_CALL service 1: transmit SYS_ARG0 and return to the caller.
    cpu.m[variables["SYS_ARG0"]] = ord("Q")
    cpu.a = 1
    cpu.m[0x9AD1:0x9AD3] = [0x00, 0x82]
    result = cpu.run(start=labels["SYS_CALL"], stop=0x8200)
    check(result == "STOP" and cpu.pc == 0x8200,
          f"SYS_CALL/PUTC did not return: {result}, pc={cpu.pc:04X}")
    check(bytes(cpu.output).endswith(b"Q"), "SYS_CALL/PUTC transmitted wrong byte")
    check(cpu.m[variables["SYS_RESULT"]] == 0 and
          cpu.m[variables["SYS_ERROR"]] == 0,
          "SYS_CALL/PUTC did not clear result/error")

    # Service 2 returns the currently selected task slot in SYS_RESULT.
    cpu.m[variables["TASK_CURSOR"]] = 2
    cpu.m[0x9AD1:0x9AD3] = [0x01, 0x82]
    cpu.a = 2
    result = cpu.run(start=labels["SYS_CALL"], stop=0x8201)
    check(result == "STOP" and cpu.m[variables["SYS_RESULT"]] == 2,
          "SYS_CALL/TASK_ID returned wrong slot")

    # Unknown service returns error 1 without jumping to an invalid target.
    cpu.m[0x9AD1:0x9AD3] = [0x02, 0x82]
    cpu.a = 0xFE
    result = cpu.run(start=labels["SYS_CALL"], stop=0x8202)
    check(result == "STOP" and cpu.pc == 0x8202 and
          cpu.m[variables["SYS_ERROR"]] == 1 and
          cpu.m[variables["SYS_RESULT"]] == 1,
          "SYS_CALL did not report unknown service")

    # Non-returning service IDs preserve the v0.1 scheduler semantics.
    cpu.m[variables["TASK_CURSOR"]] = 1
    cpu.a = 3
    result = cpu.run(start=labels["SYS_CALL"], stop=labels["INPUT_POLL"])
    check(result == "STOP" and cpu.m[variables["TASK1_YIELDS"]] == 1,
          "SYS_CALL/YIELD did not enter scheduler")
    cpu.m[variables["TASK_CURSOR"]] = 3
    cpu.a = 4
    result = cpu.run(start=labels["SYS_CALL"], stop=labels["INPUT_POLL"])
    check(result == "STOP" and cpu.m[variables["TASK3_ACTIVE"]] == 2,
          "SYS_CALL/EXIT did not mark task DONE")


def test_system_api_print(source, source_path):
    memory, labels, variables, _initials, _listing = assemble(
        source, mode="rom", default_origin=0x0000, var_origin=0x9000,
        source_path=source_path,
    )
    cpu = CPU(memory)
    cpu.m[0x9AD0] = 0xC0
    # The boot-installed byte reader is reproduced for this isolated test.
    cpu.m[0x9AE0:0x9AE6] = [0x80, 0x00, 0x83, 0xC0, 0x00, 0x82]

    def invoke(service, pointer, length, stop):
        cpu.m[variables["SYS_ARG0"]] = pointer & 0xFF
        cpu.m[variables["SYS_ARG1"]] = pointer >> 8
        cpu.m[variables["SYS_LENGTH"]] = length
        cpu.a = service
        cpu.m[0x9AD1:0x9AD3] = [stop & 0xFF, stop >> 8]
        result = cpu.run(start=labels["SYS_CALL"], stop=stop)
        check(result == "STOP" and cpu.pc == stop,
              f"SYS_PRINT service {service} did not return: {result}, pc={cpu.pc:04X}")

    cpu.m[0x8300:0x8303] = b"ABC"
    invoke(5, 0x8300, 3, 0x8200)
    check(bytes(cpu.output).endswith(b"ABC"),
          f"SYS_PRINT output mismatch: {bytes(cpu.output)!r}")
    check(cpu.m[variables["SYS_LENGTH"]] == 0,
          "SYS_PRINT did not consume the requested length")
    check(cpu.m[variables["SYS_RESULT"]] == 0 and
          cpu.m[variables["SYS_ERROR"]] == 0,
          "SYS_PRINT result/error mismatch")

    cpu.output.clear()
    cpu.m[0x83FF] = ord("X")
    cpu.m[0x8400] = ord("Y")
    invoke(6, 0x83FF, 2, 0x8201)
    check(bytes(cpu.output) == b"XY\r\n",
          f"SYS_PRINTLN failed across a page boundary: {bytes(cpu.output)!r}")

    cpu.output.clear()
    cpu.m[variables["SYS_LENGTH"]] = 0
    invoke(5, 0x8300, 0, 0x8202)
    check(bytes(cpu.output) == b"", "zero-length SYS_PRINT emitted data")
    invoke(6, 0x8300, 0, 0x8203)
    check(bytes(cpu.output) == b"\r\n", "zero-length SYS_PRINTLN did not emit CRLF")



def test_system_api_getc(source, source_path):
    memory, labels, variables, _initials, _listing = assemble(
        source, mode="rom", default_origin=0x0000, var_origin=0x9000,
        source_path=source_path,
    )
    cpu = CPU(memory)
    cpu.m[0x9AD0] = 0xC0
    stop = 0x8200
    cpu.m[0x9AD1:0x9AD3] = [stop & 0xFF, stop >> 8]

    # Empty RX must return immediately with a distinct no-data status.
    cpu.a = 7
    result = cpu.run(start=labels["SYS_CALL"], stop=stop)
    check(result == "STOP" and cpu.pc == stop,
          f"SYS_GETC empty path did not return: {result}, pc={cpu.pc:04X}")
    check(cpu.m[variables["SYS_RESULT"]] == 0 and
          cpu.m[variables["SYS_ERROR"]] == 2,
          "SYS_GETC empty path did not report SYS_ERROR=2")

    # A received byte is consumed exactly once and returned unchanged.
    cpu.rx.extend([0x41])
    cpu.m[0x9AD1:0x9AD3] = [0x01, 0x82]
    cpu.a = 7
    result = cpu.run(start=labels["SYS_CALL"], stop=0x8201)
    check(result == "STOP" and cpu.pc == 0x8201 and
          cpu.m[variables["SYS_RESULT"]] == 0x41 and
          cpu.m[variables["SYS_ERROR"]] == 0,
          "SYS_GETC did not return the received byte with success status")
    check(not cpu.rx, "SYS_GETC did not consume exactly one RX byte")

    # The RX hardware uses zero as its empty sentinel; document/test that limit.
    cpu.rx.extend([0x42, 0x43])
    cpu.m[0x9AD1:0x9AD3] = [0x02, 0x82]
    cpu.a = 7
    result = cpu.run(start=labels["SYS_CALL"], stop=0x8202)
    check(result == "STOP" and cpu.m[variables["SYS_RESULT"]] == 0x42 and
          len(cpu.rx) == 1,
          "SYS_GETC did not consume exactly one byte from a nonempty RX queue")


def test_optional_watchdog(source, source_path):
    # The normal ROM remains compatible with boards without the watchdog
    # circuit. Build a second test image with the optional feature enabled.
    marker = "WATCHDOG_HW EQU 0"
    check(source.count(marker) == 1, "watchdog build switch missing or duplicated")
    watchdog_source = source.replace(marker, "WATCHDOG_HW EQU 1")
    memory, labels, variables, _initials, _listing = assemble(
        watchdog_source, mode="rom", default_origin=0x0000, var_origin=0x9000,
        source_path=source_path,
    )
    cpu = CPU(memory, watchdog_timeout_steps=80)
    idle = labels["INPUT_POLL"]

    boot = drain_from_reset(cpu, idle)
    check(b"> " in boot and b"WDT RESET SLOT" not in boot,
          f"cold boot reported a false watchdog reset: {boot!r}")
    check(cpu.read_mem(0x9FFE) == 0xA0,
          f"watchdog did not boot disarmed with a clear cause: {cpu.read_mem(0x9FFE):02X}")

    task_yield = labels["TASK_YIELD"]

    def send(payload):
        cpu.rx.extend(payload)
        result = cpu.run(start=cpu.pc, stop_on_idle=True, idle_pc=idle)
        check(result == "IDLE", f"watchdog test command did not return to prompt: {result}")
        output = bytes(cpu.output)
        cpu.output.clear()
        return output

    # A task that immediately yields must disarm the watchdog cleanly.
    cpu.m[0x8100:0x8103] = [
        0xC0, task_yield & 0xFF, (task_yield >> 8) & 0xFF
    ]
    out = send(b"TA 0 8100\r")
    check(b"OK" in out, f"watchdog test task registration failed: {out!r}")
    result = cpu.run(start=labels["SCHED_POLL"], stop_on_idle=True, idle_pc=idle)
    check(result == "IDLE", f"yielding task unexpectedly tripped watchdog: {result}")
    check(not cpu.watchdog_armed and not cpu.watchdog_reset_cause,
          "TASK_YIELD did not disarm the watchdog without setting reset cause")
    check(cpu.m[variables["TASK0_RUNS"]] == 1 and
          cpu.m[variables["TASK0_YIELDS"]] == 1,
          "watchdog-enabled yielding task did not update scheduler counters")

    # Replace the task with a tight self-loop. The external watchdog must
    # reset the CPU, while SRAM retains TASK_CURSOR for post-reset diagnosis.
    cpu.m[0x8100:0x8103] = [0xC0, 0x00, 0x81]
    out = send(b"TA 0 8100\r")
    check(b"OK" in out, f"watchdog hang-test task registration failed: {out!r}")
    cpu.m[variables["TASK_CURSOR"]] = 0
    result = cpu.run(start=labels["SCHED_POLL"], max_steps=50000)
    check(result == "WATCHDOG_RESET",
          f"non-yielding task was not reset by watchdog: {result}")
    check(cpu.watchdog_reset_cause and not cpu.watchdog_armed and
          cpu.watchdog_resets == 1,
          "watchdog timeout did not latch cause and disarm after reset")
    check(cpu.m[variables["TASK_CURSOR"]] == 0,
          "watchdog reset did not preserve the active task slot in SRAM")

    cpu.output.clear()
    boot = drain_from_reset(cpu, idle)
    check(b"WDT RESET SLOT=00" in boot,
          f"boot did not identify slot 0 after watchdog reset: {boot!r}")
    check(not cpu.watchdog_reset_cause and cpu.read_mem(0x9FFE) == 0xA0,
          "boot did not clear the sticky watchdog reset cause")
    check(cpu.m[variables["TASK0_ACTIVE"]] == 0,
          "boot left the pre-reset task registered")


def drain_from_reset(cpu, idle):
    result = cpu.run(start=0x0000, stop_on_idle=True, idle_pc=idle)
    if result != "IDLE":
        raise AssertionError(f"boot did not reach input loop: {result}")
    data = bytes(cpu.output)
    cpu.output.clear()
    return data


if __name__ == "__main__":
    main()
