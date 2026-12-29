#!/usr/bin/env python3
"""
AVO-8 assembler / macroassembler for the user's 8-bit CPU.

Supported instructions (41 opcode encodings):
  NOP, MOV A,B, MOV B,A
  LDA address, LDB address, STA address
  LDI A, byte / LDI B, byte (immediate; two bytes total)
  JMP address, JZ address, JN address
  Full 74181 ALU opcode range A0-BF (32 one-byte operations)

CLR is encoded as arithmetic-mode A3; CLR_LOGIC / CLR_M1 selects the
logically-modeled duplicate clear encoding B3. Both produce zero.

Directives:
  ORG address
  DB byte, byte, "ASCII text"; DW word, word (little-endian)
  VAR name [= value] (one-byte RAM variable)
  ARRAY name, count [, BYTE|WORD] (RAM array)
  RESB count / RESW count (zero-filled storage at current address)
  EQU name, value (constant)
  ALIGN boundary (advance address to boundary)
  INCLUDE "file.asm" (nested source inclusion; CLI also accepts -I dirs)
  MACRO name [, params] ... ENDM (parameterized macros; %%local labels)

Structured control blocks (expanded to existing JZ/JN/JMP instructions):
  IFZ / IFN ... [ELSE ...] ENDIF
  WHILEZ / WHILEN ... ENDW
  FOR counter, start, end ... ENDFOR (inclusive ascending byte range)

IFZ/IFN test the current latched Z/N flags; they do not compare operands.
WHILEZ/WHILEN test on entry and at ENDW. The loop body must update the
relevant flags before ENDW if the condition should change. FOR uses an existing VAR counter, iterates inclusively upward, and leaves
the counter at its final value. Its generated code clobbers A and B. FOR
start/end operands must be byte constants (00-FF). Generated labels and
helper variables use the reserved __MACRO_ prefix.

Addresses in 16-bit operands are emitted LOW byte first, HIGH byte second.
Intel HEX output uses the actual 16-bit CPU addresses.
"""

import argparse
import re
import sys
from pathlib import Path

# Full AVO-8 opcode map. The original five ALU mnemonics retain their exact
# encodings; the remaining 27 ALU encodings are now directly available too.
ONE_BYTE = {
    "NOP": 0x00,
    "MOV A,B": 0x3A,
    "MOV B,A": 0x3F,

    # 74181 arithmetic mode (M=0).
    "INC": 0xA0,
    "ADD1": 0xA1,
    "SUB_ALT": 0xA2,
    "CLR": 0xA3,
    "ALU_A4": 0xA4,
    "ALU_A5": 0xA5,
    "SUB": 0xA6,
    "ANDN": 0xA7,
    "ALU_A8": 0xA8,
    "ADD": 0xA9,
    "ALU_AA": 0xAA,
    "ALU_AB": 0xAB,
    "SHL": 0xAC,
    "ALU_AD": 0xAD,
    "ALU_AE": 0xAE,
    "DEC": 0xAF,

    # 74181 logical mode (M=1).
    "NOTA": 0xB0,
    "NAND": 0xB1,
    "ANB": 0xB2,
    "CLR_LOGIC": 0xB3,
    "NOR": 0xB4,
    "NOTB": 0xB5,
    "XOR": 0xB6,
    "ANDNB": 0xB7,
    "IMPL": 0xB8,
    "XNOR": 0xB9,
    "PASSB": 0xBA,
    "AND": 0xBB,
    "SET": 0xBC,
    "ORNB": 0xBD,
    "OR": 0xBE,
    "PASSA": 0xBF,
}

# Explicit aliases for the second physical encoding of CLR.
ONE_BYTE["CLR_M1"] = 0xB3
ONE_BYTE["CLR_B3"] = 0xB3

IMMEDIATE_OPS = {
    "LDI A": 0x81,
    "LDI B": 0x41,
}

ADDRESS_OPS = {
    "LDB": 0x40,
    "STA": 0x60,
    "LDA": 0x80,
    "JMP": 0xC0,
    "JZ":  0xE1,
    "JN":  0xE4,
}

def number(token, labels=None, line_no=None):
    """Parse a hexadecimal number or a simple SYMBOL +/- constant expression."""
    token = token.strip()
    labels = labels or {}
    def atom(part):
        part = part.strip()
        key = part.upper()
        if key in labels:
            return labels[key]
        if part.endswith("d") and part[:-1].isdigit():
            return int(part[:-1], 10)
        return int(part, 0) if part.lower().startswith("0x") else int(part, 16)
    try:
        m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*|(?:0x)?[0-9A-Fa-f]+|[0-9]+d)\s*([+-])\s*(.+)", token)
        if m:
            left, sign, right = m.groups()
            a, b = atom(left), atom(right)
            return a + b if sign == "+" else a - b
        return atom(token)
    except (ValueError, TypeError):
        where = f" on line {line_no}" if line_no else ""
        raise ValueError(f"unknown number or expression '{token}'{where}")

def strip_comment(line):
    # Semicolon and # begin comments; quoted strings are preserved for DB.
    in_quote = False
    quote = None
    for i, ch in enumerate(line):
        if ch in ("'", '"'):
            if not in_quote:
                in_quote, quote = True, ch
            elif quote == ch:
                in_quote, quote = False, None
        elif not in_quote and ch in (";", "#"):
            return line[:i]
    return line

def split_args(text):
    parts, current = [], []
    in_quote, quote = False, None
    for ch in text:
        if ch in ("'", '"'):
            if not in_quote:
                in_quote, quote = True, ch
            elif quote == ch:
                in_quote, quote = False, None
            current.append(ch)
        elif ch == "," and not in_quote:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    if current or text.strip():
        parts.append("".join(current).strip())
    return parts



def expand_includes(source, source_path=None, include_dirs=None, _stack=None):
    """Expand INCLUDE directives relative to the including file and -I paths."""
    include_dirs = [Path(x).resolve() for x in (include_dirs or [])]
    stack = list(_stack or [])
    current = Path(source_path).resolve() if source_path else None
    if current and current in stack:
        chain = " -> ".join(str(x) for x in stack + [current])
        raise ValueError(f"cyclic INCLUDE detected: {chain}")
    if current:
        stack.append(current)
    out = []
    for line_no, raw in enumerate(source.splitlines(), 1):
        clean = strip_comment(raw).strip()
        m = re.fullmatch(r'(?i)INCLUDE\s+([\"\'])(.+?)\1', clean)
        if not m:
            if re.match(r'(?i)^INCLUDE\b', clean):
                raise ValueError(f'INCLUDE syntax: INCLUDE "file.asm" (line {line_no})')
            out.append(raw)
            continue
        if current is None:
            raise ValueError(f'INCLUDE on line {line_no} requires a source file path')
        name = m.group(2)
        candidates = [current.parent / name] + [d / name for d in include_dirs]
        target = next((x.resolve() for x in candidates if x.is_file()), None)
        if target is None:
            searched = ', '.join(str(x) for x in candidates)
            raise ValueError(f'INCLUDE file not found: {name} (searched: {searched})')
        try:
            child = target.read_text(encoding='utf-8')
        except OSError as exc:
            raise ValueError(f'cannot read INCLUDE file {target}: {exc}')
        out.append(f'; BEGIN INCLUDE {target.name}')
        out.append(expand_includes(child, target, include_dirs, stack))
        out.append(f'; END INCLUDE {target.name}')
    return '\n'.join(out) + ('\n' if source.endswith('\n') else '')


def preprocess_macros(source, max_depth=32, max_expansions=10000):
    """Collect MACRO definitions and expand invocations with parameters.

    Parameters are referenced as \\NAME or ${NAME}; %%label creates a
    unique label local to each invocation. Macro calls may be nested.
    """
    macros = {}
    plain = []
    lines = source.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        clean = strip_comment(raw).strip()
        m = re.fullmatch(r'(?i)MACRO\s+([A-Za-z_][A-Za-z0-9_]*)(.*)', clean)
        if not m:
            if re.match(r'(?i)^MACRO\b', clean):
                raise ValueError(f'MACRO syntax: MACRO name [param, ...] (line {i+1})')
            plain.append(raw)
            i += 1
            continue
        name = m.group(1).upper()
        param_text = (m.group(2) or '').strip()
        if param_text.startswith(','):
            param_text = param_text[1:].strip()
        params = [x.strip().upper() for x in split_args(param_text) if x.strip()]
        if len(set(params)) != len(params) or any(not re.fullmatch(r'[A-Z_][A-Z0-9_]*', x) for x in params):
            raise ValueError(f'invalid or duplicate parameter in MACRO {name} (line {i+1})')
        if name in macros:
            raise ValueError(f'duplicate MACRO definition: {name} (line {i+1})')
        body = []
        start = i + 1
        i += 1
        while i < len(lines) and strip_comment(lines[i]).strip().upper() != 'ENDM':
            if re.match(r'(?i)^\s*MACRO\b', strip_comment(lines[i])):
                raise ValueError(f'nested MACRO definitions are not supported (line {i+1})')
            body.append(lines[i])
            i += 1
        if i >= len(lines):
            raise ValueError(f'unclosed MACRO {name} from line {start}; expected ENDM')
        macros[name] = (params, body, start)
        i += 1

    serial = 0
    expansion_count = 0

    def expand(items, active=(), depth=0):
        nonlocal serial, expansion_count
        if depth > max_depth:
            raise ValueError(f'macro expansion depth exceeds {max_depth}: {" -> ".join(active)}')
        out = []
        for raw in items:
            clean = strip_comment(raw).strip()
            if not clean:
                out.append(raw)
                continue
            # A label may prefix a macro invocation; attach it to the first
            # expanded source line rather than losing it.
            label = ''
            body = clean
            lm = re.match(r'^([A-Za-z_][A-Za-z0-9_]*:)\s*(.*)$', body)
            if lm:
                label, body = lm.group(1), lm.group(2).strip()
                if not body:
                    out.append(raw)
                    continue
            head_parts = body.split(None, 1)
            head = head_parts[0].upper()
            if head not in macros:
                out.append(raw)
                continue
            if head in active:
                raise ValueError(f'recursive macro expansion: {" -> ".join(active + (head,))}')
            params, macro_body, def_line = macros[head]
            args = split_args(head_parts[1] if len(head_parts) > 1 else '')
            if len(args) != len(params):
                raise ValueError(f'MACRO {head} expects {len(params)} argument(s), got {len(args)}')
            serial += 1
            expansion_count += 1
            if expansion_count > max_expansions:
                raise ValueError(f'macro expansion count exceeds {max_expansions}')
            invocation = serial
            replacements = dict(zip(params, args))
            unique_prefix = f'__M_{head}_{invocation:05d}_'
            expanded_body = []
            for macro_line in macro_body:
                line = macro_line
                for param, value in replacements.items():
                    line = re.sub(r'\$\{' + re.escape(param) + r'\}', lambda _m, v=value: v, line, flags=re.I)
                    line = re.sub(r'\\' + re.escape(param) + r'\b', lambda _m, v=value: v, line, flags=re.I)
                line = re.sub(r'%%([A-Za-z_][A-Za-z0-9_]*)', lambda m: unique_prefix + m.group(1).upper(), line)
                expanded_body.append(line)
            nested = expand(expanded_body, active + (head,), depth + 1)
            if label:
                first = next((j for j, x in enumerate(nested) if strip_comment(x).strip()), None)
                if first is None:
                    out.append(label)
                else:
                    nested[first] = label + ' ' + nested[first].lstrip()
            out.extend(nested)
        return out

    return '\n'.join(expand(plain)) + ('\n' if source.endswith('\n') else '')


def preprocess_control_blocks(source):
    """Expand structured flag-controlled blocks into native JZ/JN/JMP labels.

    IFZ/IFN test the flags as they exist at the directive. WHILEZ/WHILEN
    test on entry and again at ENDW; loop bodies must refresh the flags before
    ENDW when the condition is expected to change.
    """
    output = []
    stack = []
    helper_vars = []
    serial = 0

    def fresh(prefix):
        nonlocal serial
        serial += 1
        return f"__MACRO_{prefix}_{serial:04d}"

    for line_no, raw in enumerate(source.splitlines(), 1):
        clean = strip_comment(raw).strip()
        if not clean:
            output.append(raw)
            continue

        # Permit a normal source label before a control directive.
        prefix = ""
        body = clean
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*:)\s*(.*)$", body)
        if m:
            prefix, body = m.group(1), m.group(2).strip()
            if not body:
                output.append(prefix)
                continue

        parts = body.split(None, 1)
        op = parts[0].upper()
        tail = parts[1].strip() if len(parts) > 1 else ""

        if op in ("IFZ", "IFN"):
            if tail:
                raise ValueError(f"{op} takes no operand (line {line_no})")
            true_label, false_label, end_label = fresh("IF_TRUE"), fresh("IF_FALSE"), fresh("IF_END")
            branch = "JZ" if op == "IFZ" else "JN"
            output.extend([f"{prefix}{branch} {true_label}", f"JMP {false_label}", f"{true_label}:"])
            stack.append({"kind":"IF", "else":False, "false":false_label, "end":end_label, "line":line_no})
            continue

        if op == "ELSE":
            if tail:
                raise ValueError(f"ELSE takes no operand (line {line_no})")
            if not stack or stack[-1]["kind"] != "IF":
                raise ValueError(f"ELSE without matching IFZ/IFN (line {line_no})")
            frame = stack[-1]
            if frame["else"]:
                raise ValueError(f"duplicate ELSE for IF block (line {line_no})")
            output.extend([f"{prefix}JMP {frame['end']}", f"{frame['false']}:"])
            frame["else"] = True
            continue

        if op == "ENDIF":
            if tail:
                raise ValueError(f"ENDIF takes no operand (line {line_no})")
            if not stack or stack[-1]["kind"] != "IF":
                raise ValueError(f"ENDIF without matching IFZ/IFN (line {line_no})")
            frame = stack.pop()
            if frame["else"]:
                output.append(f"{frame['end']}:")
            else:
                output.append(f"{frame['false']}:")
            continue

        if op in ("WHILEZ", "WHILEN"):
            if tail:
                raise ValueError(f"{op} takes no operand (line {line_no})")
            body_label, end_label = fresh("WHILE_BODY"), fresh("WHILE_END")
            branch = "JZ" if op == "WHILEZ" else "JN"
            output.extend([f"{prefix}{branch} {body_label}", f"JMP {end_label}", f"{body_label}:"])
            stack.append({"kind":"WHILE", "body":body_label, "end":end_label, "branch":branch, "line":line_no})
            continue

        if op == "ENDW":
            if tail:
                raise ValueError(f"ENDW takes no operand (line {line_no})")
            if not stack or stack[-1]["kind"] != "WHILE":
                raise ValueError(f"ENDW without matching WHILEZ/WHILEN (line {line_no})")
            frame = stack.pop()
            output.extend([f"{prefix}{frame['branch']} {frame['body']}", f"{frame['end']}:" ])
            continue

        if op == "FOR":
            args = split_args(tail)
            if len(args) != 3:
                raise ValueError(f"FOR syntax: FOR counter, start, end (line {line_no})")
            counter = args[0].upper()
            if not re.fullmatch(r"[A-Z_][A-Z0-9_]*", counter):
                raise ValueError(f"invalid FOR counter '{args[0]}' (line {line_no})")
            try:
                start_value = number(args[1])
                end_value = number(args[2])
            except ValueError as exc:
                raise ValueError(f"FOR bounds must be byte constants (line {line_no}): {exc}")
            if not (0 <= start_value <= 0xFF and 0 <= end_value <= 0xFF):
                raise ValueError(f"FOR bounds must be in range 00-FF (line {line_no})")
            if start_value > end_value:
                raise ValueError(f"FOR start ({start_value:02X}) must be <= end ({end_value:02X}) (line {line_no})")
            init_name = fresh("FOR_START")
            end_name = fresh("FOR_END_VALUE")
            body_label = fresh("FOR_BODY")
            end_label = fresh("FOR_END")
            helper_vars.extend([f"VAR {init_name} = {start_value:02X}", f"VAR {end_name} = {end_value:02X}"])
            output.extend([
                f"{prefix}LDA {init_name}", f"STA {counter}",
                f"{body_label}:",
            ])
            stack.append({"kind":"FOR", "counter":counter, "end_value":end_name,
                          "body":body_label, "end":end_label, "line":line_no})
            continue

        if op == "ENDFOR":
            if tail:
                raise ValueError(f"ENDFOR takes no operand (line {line_no})")
            if not stack or stack[-1]["kind"] != "FOR":
                raise ValueError(f"ENDFOR without matching FOR (line {line_no})")
            frame = stack.pop()
            output.extend([
                f"{prefix}LDA {frame['counter']}",
                f"LDB {frame['end_value']}",
                "SUB",
                f"JZ {frame['end']}",
                f"LDA {frame['counter']}",
                "INC",
                f"STA {frame['counter']}",
                f"JMP {frame['body']}",
                f"{frame['end']}:"
            ])
            continue

        output.append(raw)

    if stack:
        frame = stack[-1]
        opener = {"IF":"IFZ/IFN", "WHILE":"WHILEZ/WHILEN", "FOR":"FOR"}[frame["kind"]]
        closer = {"IF":"ENDIF", "WHILE":"ENDW", "FOR":"ENDFOR"}[frame["kind"]]
        raise ValueError(f"unclosed {opener} block from line {frame['line']}; expected {closer}")

    expanded = "\n".join(output)
    if helper_vars:
        expanded += "\n\n; FOR-generated helper variables\n" + "\n".join(helper_vars)
    return expanded + ("\n" if source.endswith("\n") or helper_vars else "")


def parse_source(source, var_origin=0x9000):
    """First pass: collect labels/constants, allocate RAM objects and size statements."""
    labels, variables, variable_initials = {}, {}, {}
    statements=[]; pc=None; next_var=var_origin
    if not 0x8000 <= var_origin <= 0x9FFF:
        raise ValueError("variable start address must be in RAM range 8000-9FFF")
    def exists(name): return name in labels or name in variables
    for line_no, raw in enumerate(source.splitlines(),1):
        line=strip_comment(raw).strip()
        if not line: continue
        if ":" in line:
            label,rest=line.split(":",1); label=label.strip().upper()
            if not re.fullmatch(r"[A-Z_][A-Z0-9_]*",label): raise ValueError(f"invalid label '{label}' on line {line_no}")
            if pc is None: raise ValueError(f"ORG must appear before label '{label}' (line {line_no})")
            if exists(label): raise ValueError(f"duplicate symbol '{label}' on line {line_no}")
            labels[label]=pc; line=rest.strip()
            if not line: continue
        # Accept both "EQU NAME, value" and the conventional "NAME EQU value".
        equ_match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\s+EQU\s+(.+)", line, re.I)
        if equ_match:
            name=equ_match.group(1).upper()
            if exists(name): raise ValueError(f"duplicate symbol '{name}' on line {line_no}")
            labels[name]=number(equ_match.group(2),{**labels,**variables},line_no)
            statements.append((line_no,pc or 0,"EQU",equ_match.group(2)))
            continue
        parts=line.split(None,1); head=parts[0]; tail=parts[1].strip() if len(parts)>1 else ""; op=head.upper()
        if op=="EQU":
            m=re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\s*[, ]\s*(.+)",tail)
            if not m: raise ValueError(f"EQU syntax: EQU name, value (line {line_no})")
            name=m.group(1).upper()
            if exists(name): raise ValueError(f"duplicate symbol '{name}' on line {line_no}")
            labels[name]=number(m.group(2),{**labels,**variables},line_no)
            statements.append((line_no,pc or 0,"EQU",tail)); continue
        if op=="ORG":
            if not tail: raise ValueError(f"ORG needs an address on line {line_no}")
            pc=number(tail,{**labels,**variables},line_no)
            if not 0<=pc<=0xFFFF: raise ValueError(f"ORG out of range on line {line_no}")
            statements.append((line_no,pc,"ORG",tail)); continue
        if pc is None: raise ValueError(f"first statement must be ORG (line {line_no})")
        if op in ("VAR","ARRAY"):
            if op=="VAR":
                m=re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)(?:\s*=\s*(.+))?",tail)
                if not m: raise ValueError(f"VAR syntax is VAR name [= value] (line {line_no})")
                name=m.group(1).upper(); count=1; width=1; init=m.group(2)
            else:
                args=split_args(tail)
                if len(args) not in (2,3): raise ValueError(f"ARRAY syntax: ARRAY name, count [, BYTE|WORD] (line {line_no})")
                name=args[0].upper()
                if not re.fullmatch(r"[A-Z_][A-Z0-9_]*",name): raise ValueError(f"invalid array name on line {line_no}")
                count=number(args[1],{**labels,**variables},line_no)
                kind=args[2].upper() if len(args)==3 else "BYTE"
                if kind not in ("BYTE","WORD"): raise ValueError(f"ARRAY type must be BYTE or WORD (line {line_no})")
                width=1 if kind=="BYTE" else 2; init=None
            if exists(name): raise ValueError(f"duplicate symbol '{name}' on line {line_no}")
            if count<=0: raise ValueError(f"{op} size must be positive (line {line_no})")
            size=count*width
            if next_var+size-1>0x9FFF: raise ValueError(f"no RAM left for '{name}' (line {line_no})")
            variables[name]=next_var
            if init is not None:
                value=number(init,{**labels,**variables},line_no)
                if not 0<=value<=0xFF: raise ValueError(f"initial value for '{name}' must be a byte (line {line_no})")
                variable_initials[name]=value
            statements.append((line_no,next_var,op,tail)); next_var+=size; continue
        if op in ("RESB","RESW"):
            count=number(tail,{**labels,**variables},line_no); width=1 if op=="RESB" else 2
            if count<0: raise ValueError(f"{op} count cannot be negative (line {line_no})")
            size=count*width
        elif op=="ALIGN":
            boundary=number(tail,{**labels,**variables},line_no)
            if boundary<=0: raise ValueError(f"ALIGN boundary must be positive (line {line_no})")
            size=(-pc)%boundary
        elif op in ("DB","BYTE","DW","WORD"):
            args=split_args(tail)
            if not args: raise ValueError(f"{op} needs at least one value (line {line_no})")
            size=0
            for arg in args:
                if op in ("DB","BYTE") and len(arg)>=2 and arg[0]==arg[-1] and arg[0] in ("'",'"'):
                    size+=len(arg[1:-1].encode("ascii"))
                else: size+=1 if op in ("DB","BYTE") else 2
        elif op=="MOV":
            normalized=re.sub(r"\s+","",tail).upper(); key=f"MOV {normalized[0]},{normalized[-1]}" if len(normalized)==3 and "," in normalized else ""
            if key not in ONE_BYTE: raise ValueError(f"unsupported MOV form '{tail}' on line {line_no}; use MOV A,B or MOV B,A")
            op,tail,size=key,"",1
        elif op=="LDI":
            match=re.fullmatch(r"(?i)([AB])\s*,?\s*(.+)",tail)
            if not match: raise ValueError(f"LDI syntax: LDI A, byte or LDI B, byte (line {line_no})")
            register,value=match.groups()
            op=f"LDI {register.upper()}"
            parsed=number(value,{**labels,**variables},line_no)
            if not 0 <= parsed <= 0xFF: raise ValueError(f"LDI value '{value}' must be a byte (00-FF) on line {line_no}")
            tail=f"{parsed:02X}"; size=2
        elif op in ONE_BYTE:
            if tail: raise ValueError(f"{op} takes no operand (line {line_no})")
            size=1
        elif op in ADDRESS_OPS:
            if not tail: raise ValueError(f"{op} needs an address (line {line_no})")
            size=3
        else: raise ValueError(f"unknown instruction/directive '{head}' on line {line_no}")
        statements.append((line_no,pc,op,tail)); pc+=size
        if pc>0x10000: raise ValueError(f"program exceeds 16-bit address space near line {line_no}")
    return labels,variables,variable_initials,statements

def statement_size(op, operand, line_no):
    if op in ("ORG","VAR","ARRAY","EQU"): return 0
    if op in ONE_BYTE: return 1
    if op in IMMEDIATE_OPS: return 2
    if op in ADDRESS_OPS: return 3
    if op in ("RESB","RESW"): return number(operand)* (1 if op=="RESB" else 2)
    if op=="ALIGN": return 0
    if op in ("DB","BYTE","DW","WORD"):
        total=0
        for arg in split_args(operand):
            if op in ("DB","BYTE") and len(arg)>=2 and arg[0]==arg[-1] and arg[0] in ("'",'"'):
                total+=len(arg[1:-1].encode("ascii"))
            else: total+=1 if op in ("DB","BYTE") else 2
        return total
    raise ValueError(f"cannot determine size of '{op}' on line {line_no}")

def assemble(source, mode, default_origin, var_origin=0x9000, source_path=None, include_dirs=None):
    # Preprocess includes, user macros, then structured control blocks before
    # symbol collection and sizing. The compiler can use the same API on its
    # generated in-memory assembly; INCLUDE is available when source_path is set.
    source = expand_includes(source, source_path=source_path, include_dirs=include_dirs)
    source = preprocess_macros(source)
    source = preprocess_control_blocks(source)

    # Insert default ORG only when the source doesn't start with one.
    first_code_line = next(
        (strip_comment(line).strip() for line in source.splitlines()
         if strip_comment(line).strip()),
        "",
    )
    if not re.match(r"(?i)^ORG\b", first_code_line):
        source = f"ORG {default_origin:04X}\n" + source

    # Read initialized VAR declarations before injecting the startup routine.
    initializers = []
    for line_no, raw in enumerate(source.splitlines(), 1):
        line = strip_comment(raw).strip()
        match = re.fullmatch(r"(?i)VAR\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)", line)
        if match:
            name = match.group(1).upper()
            value = number(match.group(2), line_no=line_no)
            if not 0 <= value <= 0xFF:
                raise ValueError(f"initial value for variable '{name}' must be a byte (00-FF) on line {line_no}")
            initializers.append((name, value))

    if initializers:
        # Insert a tiny startup routine immediately after the first ORG.
        # It loads each constant from the code image and stores it in its RAM variable.
        lines = source.splitlines()
        first_statement_index = next((i for i, raw in enumerate(lines) if strip_comment(raw).strip()), None)
        if first_statement_index is None or not re.match(r"(?i)^ORG\b", strip_comment(lines[first_statement_index]).strip()):
            raise ValueError("internal error: expected ORG at beginning of source")
        generated = []
        for name, _ in initializers:
            generated.extend([f"    LDA __ASM_INIT_{name}", f"    STA {name}"])
        generated.append("    JMP __ASM_USER_ENTRY")
        generated.append("__ASM_USER_ENTRY:")
        lines[first_statement_index + 1:first_statement_index + 1] = generated
        source = "\n".join(lines) + "\n"

        # Determine the first free code-image address, then append constant bytes there.
        _, _, _, preliminary_statements = parse_source(source, var_origin)
        image_end = None
        for line_no, address, op, operand in preliminary_statements:
            size = statement_size(op, operand, line_no)
            if size:
                end = address + size
                image_end = end if image_end is None else max(image_end, end)
        if image_end is None or image_end > 0xFFFF:
            raise ValueError("cannot place variable initializer constants in address space")
        pool_lines = [f"ORG {image_end:04X}"]
        for name, value in initializers:
            pool_lines.extend([f"__ASM_INIT_{name}:", f"    DB {value:02X}"])
        source += "\n" + "\n".join(pool_lines) + "\n"

    labels, variables, variable_initials, statements = parse_source(source, var_origin)
    symbols = {**labels, **variables}
    output = {}
    listing = []

    for line_no, address, op, operand in statements:
        if op == "ORG":
            origin = number(operand, symbols, line_no)
            listing.append(f"{origin:04X}              ORG {operand}")
            continue
        if op in ("VAR", "ARRAY", "EQU"):
            listing.append(f"{address:04X}              {op} {operand}  ; allocated/constant")
            continue

        emitted = []
        if op in ONE_BYTE:
            emitted = [ONE_BYTE[op]]
        elif op in IMMEDIATE_OPS:
            value = number(operand, symbols, line_no)
            if not 0 <= value <= 0xFF:
                raise ValueError(f"LDI value '{operand}' out of byte range on line {line_no}")
            emitted = [IMMEDIATE_OPS[op], value]
        elif op in ADDRESS_OPS:
            target = number(operand, symbols, line_no)
            if not 0 <= target <= 0xFFFF:
                raise ValueError(f"address '{operand}' out of 16-bit range on line {line_no}")
            emitted = [ADDRESS_OPS[op], target & 0xFF, (target >> 8) & 0xFF]
        elif op in ("DB", "BYTE", "DW", "WORD"):
            for arg in split_args(operand):
                if op in ("DB", "BYTE") and len(arg) >= 2 and arg[0] == arg[-1] and arg[0] in ("'", '"'):
                    try: emitted.extend(arg[1:-1].encode("ascii"))
                    except UnicodeEncodeError: raise ValueError(f"DB strings must be ASCII (line {line_no})")
                else:
                    value = number(arg, symbols, line_no)
                    max_value = 0xFF if op in ("DB", "BYTE") else 0xFFFF
                    if not 0 <= value <= max_value: raise ValueError(f"{op} value '{arg}' out of range on line {line_no}")
                    emitted.append(value & 0xFF)
                    if op in ("DW", "WORD"): emitted.append((value >> 8) & 0xFF)
        elif op in ("RESB", "RESW"):
            count = number(operand, symbols, line_no) * (1 if op == "RESB" else 2)
            if count < 0: raise ValueError(f"negative reservation on line {line_no}")
            emitted = [0] * count
        elif op == "ALIGN":
            boundary = number(operand, symbols, line_no)
            emitted = [0] * ((-address) % boundary)

        for offset, byte in enumerate(emitted):
            addr = address + offset
            if addr in output:
                raise ValueError(f"address {addr:04X} written more than once (line {line_no})")
            output[addr] = byte

        byte_text = " ".join(f"{b:02X}" for b in emitted)
        listing.append(f"{address:04X}  {byte_text:<9}  {op}{(' ' + operand) if operand else ''}")

    if not output:
        raise ValueError("program contains no bytes")

    low, high = min(output), max(output)
    if mode == "rom" and (low < 0x0000 or high > 0x7FFF):
        raise ValueError(f"ROM image range {low:04X}-{high:04X} is outside 0000-7FFF")
    if mode == "ram" and (low < 0x8000 or high > 0x9FFF):
        raise ValueError(f"RAM image range {low:04X}-{high:04X} is outside 8000-9FFF")

    # Variables occupy RAM; initializer constants are emitted in the program image.
    if mode == "ram":
        occupied = set(output)
        for line_no, address, op, operand in statements:
            if op == "VAR":
                name = operand.upper(); size = 1
            elif op == "ARRAY":
                args = split_args(operand)
                name = args[0].upper()
                count = number(args[1], symbols, line_no)
                kind = args[2].upper() if len(args) == 3 else "BYTE"
                size = count * (2 if kind == "WORD" else 1)
            else:
                continue
            overlap = next((a for a in range(address, address + size) if a in occupied), None)
            if overlap is not None:
                raise ValueError(f"RAM object '{name}' ({address:04X}-{address+size-1:04X}) overlaps program/data at {overlap:04X}")

    return output, labels, variables, variable_initials, listing

def intel_hex(memory):
    addresses = sorted(memory)
    lines = []
    i = 0
    while i < len(addresses):
        start = addresses[i]
        chunk = [memory[start]]
        i += 1
        while i < len(addresses) and addresses[i] == start + len(chunk) and len(chunk) < 16:
            chunk.append(memory[addresses[i]])
            i += 1
        record = [len(chunk), (start >> 8) & 0xFF, start & 0xFF, 0x00] + chunk
        checksum = (-sum(record)) & 0xFF
        lines.append(":" + "".join(f"{b:02X}" for b in record + [checksum]))
    lines.append(":00000001FF")
    return "\n".join(lines) + "\n"

def build_ram_rom_image(ram_image, ram_entry, rom_origin=0x0000, preferred_data_origin=0x0400):
    """Build a ROM-resident loader plus a packed copy of a RAM-target image.

    The generated loader performs, for each byte in the RAM image:
        LDA <ROM source address>
        STA <RAM destination address>
    and finally JMPs to the first ORG address of the RAM program.
    """
    if not 0x0000 <= rom_origin <= 0x7FFF:
        raise ValueError("ROM loader origin must be in range 0000-7FFF")
    if not ram_image:
        raise ValueError("RAM program image is empty")

    ordered_items = sorted(ram_image.items())
    loader_size = len(ordered_items) * 6 + 3  # LDA abs + STA abs for every byte, then JMP
    loader_end = rom_origin + loader_size
    payload_origin = max(preferred_data_origin, loader_end)
    payload_end = payload_origin + len(ordered_items)

    if loader_end > 0x8000:
        raise ValueError("generated ROM loader does not fit in ROM 0000-7FFF")
    if payload_end > 0x8000:
        raise ValueError(
            f"RAM program image does not fit in ROM: packed data would end at {payload_end - 1:04X}"
        )
    if not 0x8000 <= ram_entry <= 0x9FFF:
        raise ValueError(f"RAM entry address {ram_entry:04X} is outside RAM 8000-9FFF")

    rom_image = {}
    loader_listing = ["; ROM bootstrap: copy the image into RAM, then start it"]
    pc = rom_origin
    for index, (ram_address, byte_value) in enumerate(ordered_items):
        source_address = payload_origin + index
        instructions = [
            0x80, source_address & 0xFF, (source_address >> 8) & 0xFF,  # LDA source in ROM
            0x60, ram_address & 0xFF, (ram_address >> 8) & 0xFF,      # STA destination in RAM
        ]
        for byte in instructions:
            if pc in rom_image:
                raise ValueError(f"ROM loader overlaps itself at {pc:04X}")
            rom_image[pc] = byte
            pc += 1
        loader_listing.append(
            f"{pc - 6:04X}  80 {source_address & 0xFF:02X} {source_address >> 8:02X} "
            f"60 {ram_address & 0xFF:02X} {ram_address >> 8:02X}  ; copy {byte_value:02X} -> {ram_address:04X}"
        )

    jump = [0xC0, ram_entry & 0xFF, (ram_entry >> 8) & 0xFF]
    for byte in jump:
        rom_image[pc] = byte
        pc += 1
    loader_listing.append(f"{pc - 3:04X}  C0 {ram_entry & 0xFF:02X} {ram_entry >> 8:02X}  ; JMP RAM entry")

    for index, (_, byte_value) in enumerate(ordered_items):
        rom_image[payload_origin + index] = byte_value

    loader_listing.append("")
    loader_listing.append(f"; Packed RAM image in ROM at {payload_origin:04X}-{payload_end - 1:04X}")
    loader_listing.append(f"; Destination RAM range: {ordered_items[0][0]:04X}-{ordered_items[-1][0]:04X}")
    loader_listing.append(f"; First instruction in RAM: {ram_entry:04X}")
    return rom_image, loader_listing, payload_origin


def main():
    parser = argparse.ArgumentParser(description="Assembler for the custom 8-bit CPU")
    parser.add_argument("source", help="input .asm file")
    parser.add_argument("-m", "--mode", choices=("rom", "ram"), default="rom",
                        help="rom: execute in ROM; ram: package RAM program into a ROM image with an auto-copy loader (default: rom)")
    parser.add_argument("-o", "--output", help="output Intel HEX file")
    parser.add_argument("--origin", help="default origin in hex; default 0000 for ROM, 8000 for RAM")
    parser.add_argument("--listing", help="optional listing file")
    parser.add_argument("-I", "--include-dir", action="append", default=[], help="directory searched for INCLUDE files (repeatable)")
    parser.add_argument("--var-origin", default="9000",
                        help="first RAM address for VAR declarations (default: 9000, hex)")
    parser.add_argument("--rom-origin", default="0000",
                        help="ROM address for generated RAM loader (default: 0000, hex)")
    parser.add_argument("--rom-data-origin", default="0400",
                        help="preferred ROM address for packed RAM program image (default: 0400, hex)")
    args = parser.parse_args()

    default_origin = number(args.origin) if args.origin else (0x0000 if args.mode == "rom" else 0x8000)
    source_path = Path(args.source)
    output_path = Path(args.output) if args.output else source_path.with_suffix(".hex")

    try:
        source_text = source_path.read_text(encoding="utf-8")
        var_origin = number(args.var_origin)
        ram_or_rom_image, labels, variables, variable_initials, listing = assemble(
            source_text, args.mode, default_origin, var_origin, source_path=source_path, include_dirs=args.include_dir
        )

        if args.mode == "ram":
            # The output must still be programmed into ROM. The generated ROM loader
            # copies the RAM-target image to its 0x8xxx addresses and starts at the
            # first ORG (which includes the generated variable-initialization stub).
            first_org = re.search(r"(?im)^\s*ORG\s+([^;#\s]+)", source_text)
            ram_entry = number(first_org.group(1)) if first_org else default_origin
            rom_origin = number(args.rom_origin)
            preferred_data_origin = number(args.rom_data_origin)
            memory, loader_listing, payload_origin = build_ram_rom_image(
                ram_or_rom_image, ram_entry, rom_origin, preferred_data_origin
            )
            listing = loader_listing + ["", "; Original RAM program assembly listing"] + listing
            print(f"RAM program: {len(ram_or_rom_image)} bytes, {min(ram_or_rom_image):04X}-{max(ram_or_rom_image):04X}")
            print(f"RAM startup address: {ram_entry:04X}")
            print(f"RAM image stored in ROM at: {payload_origin:04X}-{payload_origin + len(ram_or_rom_image) - 1:04X}")
        else:
            memory = ram_or_rom_image

        output_path.write_text(intel_hex(memory), encoding="ascii")
        if args.listing:
            Path(args.listing).write_text("\n".join(listing) + "\n", encoding="utf-8")

        print(f"OK: {len(memory)} bytes -> {output_path}")
        print(f"HEX address range (ROM): {min(memory):04X}-{max(memory):04X}" if args.mode == "ram" else f"Address range: {min(memory):04X}-{max(memory):04X}")
        if labels:
            print("Labels:")
            for name, value in sorted(labels.items(), key=lambda item: item[1]):
                print(f"  {name:<20} {value:04X}")
        if variables:
            print("Variables (RAM):")
            for name, address in variables.items():
                if name in variable_initials:
                    print(f"  {name:<20} {address:04X} = {variable_initials[name]:02X} (initialized at startup)")
                else:
                    print(f"  {name:<20} {address:04X} (uninitialized)")
        if args.listing:
            print(f"Listing -> {args.listing}")
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()