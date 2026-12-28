#!/usr/bin/env python3
"""AVO Lang v0.13 development-preview compiler for the custom AVO-8 processor.

Compiles a Python-like subset to native AVO-8 machine code and links the
ROM-resident runtime, Monitor Plus, per-program RAM maps, and checked 16-bit
dynamic array access through program-private RAM trampolines.
"""
from __future__ import annotations
import argparse, ast, re, subprocess, sys, tempfile, decimal
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mycpu_assembler import assemble as asm_source, intel_hex
from math_runtime import build_runtime_source
import heap_runtime

ROOT = Path(__file__).resolve().parent
DEFAULT_MONITOR_ASM = ROOT / 'telnet_monitor_plus_rom_wpfcskg.asm'
from monitor_dir_run import build_monitor_source, patch_monitor_relocations
ASSEMBLER = ROOT / 'mycpu_assembler.py'

class CompileError(Exception): pass


class RAMAllocator:
    """Compile-time allocator for per-program RAM ownership.

    Program code lives in ROM and uses absolute RAM operands, so addresses are
    fixed by the compiler but the occupied RAM is reusable by the next program.
    """
    def __init__(self, ranges):
        self.free = [(int(a), int(b)) for a,b in ranges if b > a]
        self.allocations = []

    def alloc(self, size, name='temporary'):
        size = int(size)
        if size <= 0:
            raise CompileError(f'неверный размер RAM-блока: {size}')
        for i, (start, end) in enumerate(self.free):
            if start + size <= end:
                addr = start
                replacement = []
                if addr > start: replacement.append((start, addr))
                if addr + size < end: replacement.append((addr + size, end))
                self.free[i:i+1] = replacement
                self.allocations.append((addr, size, str(name)))
                return addr
        available = sum(end-start for start,end in self.free)
        raise CompileError(f'не хватает RAM: требуется {size} байт для {name}, свободно {available} байт')

    def alloc_largest(self, name='dynamic_heap', minimum=3):
        """Reserve the largest remaining contiguous interval for a runtime heap.

        The allocator deliberately uses one arena: it avoids a descriptor table
        and keeps the ROM runtime compact. Other disjoint free intervals remain
        available to static compiler allocations but are not part of this heap.
        """
        if not self.free:
            return 0, 0
        index = max(range(len(self.free)), key=lambda i: self.free[i][1] - self.free[i][0])
        start, end = self.free[index]
        size = end - start
        if size < minimum:
            return 0, 0
        del self.free[index]
        self.allocations.append((start, size, str(name)))
        return start, size

    @property
    def used_bytes(self):
        return sum(size for _,size,_ in self.allocations)

    @property
    def free_bytes(self):
        return sum(end-start for start,end in self.free)

    def used_ranges(self):
        spans=sorted((a,a+n) for a,n,_ in self.allocations)
        merged=[]
        for a,b in spans:
            if merged and a<=merged[-1][1]: merged[-1]=(merged[-1][0],max(merged[-1][1],b))
            else: merged.append((a,b))
        return ','.join(f'{a:04X}-{b-1:04X}' for a,b in merged) or '-'

    def describe(self):
        return self.used_ranges()

class Backend:
    def __init__(self, tree, name, origin, var_origin, runtime_labels=None, monitor_return=0x1126):
        self.tree, self.name = tree, name
        self.origin, self.var_origin = origin, var_origin
        self.runtime_labels = runtime_labels or {}
        self.monitor_return = monitor_return
        self.lines=[]; self.vars={}; self.var_types={}; self.var_sizes={}; self.array_lengths={}
        self.next_var=var_origin; self.label_id=0; self.relocations=[]
        self.ram_allocator=None
        self.frame_alloc_end=None
        self.ram_ranges=[]
        self.zero_helper_needed=False
        self.zero_loop_label='AVO_ZERO_ARRAY_LOOP'
        self.zero_cont_label='AVO_ZERO_ARRAY_CONT'
        self.zero_cont_lo='AVO_ZERO_ARRAY_CONT_LO'
        self.zero_cont_hi='AVO_ZERO_ARRAY_CONT_HI'
        self.strings=[]
        self.struct_defs={}
        self.pointer_targets=[]
        self.uses_indirect_array = False
        self.uses_heap = False
        self.heap_start = 0
        self.heap_size = 0
        self.heap_init_anchor = None
        self.indirect_helper_base = None
        self.indirect_data_addr = None
        self.ARRAY_STATUS = 0x93ED
        self.function_defs={}
        self.function_info={}
        self.function_frames={}
        self.current_function=None
        self.current_depth=None
        self.current_frame_info=None
        self.uses_recursive_stack=False
        self.main_vars=None
        self.MAX_CALL_DEPTH=10
        self.STACK_BASE=0x8000
        self.STACK_FRAME_SIZE=0x100
        self.STACK_STATUS=0x93EE
    def emit(self,s): self.lines.append('    '+s)
    def label(self,s): self.lines.append(s+':')
    def newlabel(self,p='L'):
        self.label_id+=1; return f'{p}_{self.label_id}'
    TYPE_SIZES = {'byte': 1, 'int16': 2, 'uint16': 2, 'q8_8': 2, 'int32': 4}

    def alloc(self,n,vartype='byte'):
        if vartype not in self.TYPE_SIZES:
            raise CompileError(f"неподдерживаемый тип '{vartype}'")
        size=self.TYPE_SIZES[vartype]
        if n in self.vars:
            if self.var_types[n] != vartype and not n.startswith('__'):
                raise CompileError(f"переменная '{n}' уже объявлена как {self.var_types[n]}, нельзя использовать {vartype}")
            return self.vars[n]
        if self.frame_alloc_end is not None:
            if self.next_var + size > self.frame_alloc_end:
                raise CompileError(f'кадр рекурсивной функции переполнен: {n} не помещается в {self.STACK_FRAME_SIZE} байт')
            addr=self.next_var; self.next_var+=size
        else:
            if self.ram_allocator is None:
                raise CompileError('внутренняя ошибка: RAM allocator не инициализирован')
            addr=self.ram_allocator.alloc(size,n)
        self.vars[n]=addr; self.var_types[n]=vartype; self.var_sizes[n]=size
        return addr

    def array_spec(self, annotation):
        # Syntax: values: array[byte, 16] or samples: array[q8_8, 8]
        if not isinstance(annotation, ast.Subscript) or not isinstance(annotation.value, ast.Name) or annotation.value.id != 'array':
            return None
        sl = annotation.slice
        if not isinstance(sl, ast.Tuple) or len(sl.elts) != 2:
            raise CompileError('тип массива задаётся как array[тип, длина]')
        type_node, length_node = sl.elts
        if not isinstance(type_node, ast.Name) or type_node.id not in self.TYPE_SIZES:
            raise CompileError('элемент массива должен иметь тип byte, int16, uint16, q8_8 или int32')
        if not isinstance(length_node, ast.Constant) or not isinstance(length_node.value, int) or not 1 <= length_node.value <= 8192:
            raise CompileError('длина массива должна быть константой от 1 до 8192')
        return type_node.id, length_node.value

    def alloc_array(self, name, vartype, length):
        if name in self.vars:
            raise CompileError(f"имя '{name}' уже объявлено")
        size = self.TYPE_SIZES[vartype]
        total = size * length
        if self.frame_alloc_end is not None:
            if self.next_var + total > self.frame_alloc_end:
                raise CompileError(f"массив '{name}' не помещается в кадр рекурсивной функции ({self.STACK_FRAME_SIZE} байт)")
            addr=self.next_var; self.next_var+=total
        else:
            if self.ram_allocator is None:
                raise CompileError('внутренняя ошибка: RAM allocator не инициализирован')
            addr=self.ram_allocator.alloc(total,name)
        self.vars[name] = addr
        self.var_types[name] = vartype
        self.var_sizes[name] = size
        self.array_lengths[name] = length
        return addr

    @staticmethod
    def constant_integer(node):
        """Return a folded integer for small literal-only index expressions."""
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = Backend.constant_integer(node.operand)
            if value is not None:
                return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.LShift, ast.RShift)):
            left = Backend.constant_integer(node.left)
            right = Backend.constant_integer(node.right)
            if left is not None and right is not None:
                if isinstance(node.op, ast.Add): return left + right
                if isinstance(node.op, ast.Sub): return left - right
                if isinstance(node.op, ast.LShift): return left << right
                if right >= 0: return left >> right
        return None

    def array_node_info(self, node):
        if not isinstance(node, ast.Subscript) or not isinstance(node.value, ast.Name):
            raise CompileError('индексировать можно только объявленный массив')
        name = node.value.id
        if name not in self.array_lengths:
            raise CompileError(f"'{name}' не является массивом")
        index = node.slice
        constant_index = self.constant_integer(index)
        if constant_index is not None:
            if not 0 <= constant_index < self.array_lengths[name]:
                raise CompileError(f"индекс {constant_index} вне границ массива '{name}[0..{self.array_lengths[name]-1}]'")
        else:
            try:
                index_type = self.type_of(index)
            except CompileError as exc:
                raise CompileError(f'неверное выражение индекса массива: {exc}') from exc
            if index_type not in ('byte', 'int16', 'uint16'):
                raise CompileError('индекс массива должен иметь целочисленный тип byte, int16 или uint16')
            if not self.uses_indirect_array:
                raise CompileError('динамическая индексация недоступна: RAM trampoline не зарезервирован')
        return name, index, self.var_types[name], self.var_sizes[name], self.array_lengths[name]

    def emit_indirect_helper_setup(self):
        """Install per-program indirect byte read/write trampolines in owned RAM."""
        if self.indirect_helper_base is None:
            return
        base = self.indirect_helper_base
        data = self.indirect_data_addr
        code = {
            0: 0x80, 3: 0x60, 6: 0xC0,       # read: LDA [addr]; STA [data]; JMP [ret]
            9: 0x80, 12: 0x60, 15: 0xC0,     # write: LDA [data]; STA [addr]; JMP [ret]
        }
        for offset, opcode in code.items():
            lab = self.const_label(opcode)
            self.emit(f'LDA {lab}'); self.emit(f'STA {base+offset:04X}')
        # The data operand of each helper is fixed for the lifetime of the program.
        for offset in (4, 10):
            lo = self.const_label(data & 0xFF); hi = self.const_label((data >> 8) & 0xFF)
            self.emit(f'LDA {lo}'); self.emit(f'STA {base+offset:04X}')
            self.emit(f'LDA {hi}'); self.emit(f'STA {base+offset+1:04X}')

    def emit_indirect_call(self, helper_offset, address_slot, return_prefix):
        """Patch an owned RAM trampoline and return to a ROM continuation."""
        if self.indirect_helper_base is None:
            raise CompileError('внутренняя ошибка: RAM indirect helper не выделен')
        base = self.indirect_helper_base + helper_offset
        self.emit(f'LDA {address_slot:04X}'); self.emit(f'STA {base+1:04X}' if helper_offset == 0 else f'STA {base+4:04X}')
        self.emit(f'LDA {address_slot+1:04X}'); self.emit(f'STA {base+2:04X}' if helper_offset == 0 else f'STA {base+5:04X}')
        ret = self.newlabel(return_prefix)
        ret_lo = self.newlabel(return_prefix + '_LO')
        ret_hi = self.newlabel(return_prefix + '_HI')
        ret_operand = base + (7 if helper_offset == 0 else 7)
        self.emit(f'LDA {ret_lo}'); self.emit(f'STA {ret_operand:04X}')
        self.emit(f'LDA {ret_hi}'); self.emit(f'STA {ret_operand+1:04X}')
        self.emit(f'JMP {base:04X}')
        self.label(ret_lo); self.lines.append('    DB 00')
        self.label(ret_hi); self.lines.append('    DB 00')
        self.label(ret)
        self.relocations.append((ret_lo, ret_hi, ret))

    def emit_array_address_runtime_call(self, name, index, size, index_addr):
        """Use the shared ROM address calculator for the already checked index."""
        target = self.runtime_labels.get('AVO_ARRAY_ADDR')
        if target is None:
            raise CompileError('в runtime отсутствует AVO_ARRAY_ADDR для динамической индексации')
        base = self.vars[name]
        # The base is an address, not the first element's value. Materialize
        # its two bytes as ROM constants; only the index is read from RAM.
        for value, destination in ((base & 0xFF, 0x93D0), ((base >> 8) & 0xFF, 0x93D1)):
            lab = self.const_label(value)
            self.emit(f'LDA {lab}'); self.emit(f'STA {destination:04X}')
        for source, destination in ((index_addr, 0x93D2), (index_addr + 1, 0x93D3)):
            self.emit(f'LDA {source:04X}'); self.emit(f'STA {destination:04X}')
        stride = self.const_label(size)
        self.emit(f'LDA {stride}'); self.emit('STA 93D4')

        self.emit_save_current_return()
        opcode = self.const_label(0xC0)
        self.emit(f'LDA {opcode}'); self.emit('STA 93F0')
        cont = self.newlabel('ARRAY_ADDR_CONT')
        ret_lo = self.newlabel('ARRAY_ADDR_RET_LO')
        ret_hi = self.newlabel('ARRAY_ADDR_RET_HI')
        self.emit(f'LDA {ret_lo}'); self.emit('STA 93F1')
        self.emit(f'LDA {ret_hi}'); self.emit('STA 93F2')
        self.emit(f'JMP {target:04X}')
        self.label(cont)
        self.emit_restore_current_return()
        after_data = self.newlabel('ARRAY_ADDR_AFTER_DATA')
        self.emit(f'JMP {after_data}')
        self.label(ret_lo); self.lines.append('    DB 00')
        self.label(ret_hi); self.lines.append('    DB 00')
        self.label(after_data)
        self.relocations.append((ret_lo, ret_hi, cont))

    def emit_dynamic_array_address(self, name, index, length, size):
        """Bounds-check a 16-bit index and calculate its effective byte address."""
        index_type = self.type_of(index)
        if index_type not in ('byte', 'int16', 'uint16'):
            raise CompileError('динамический индекс массива должен иметь тип byte, int16 или uint16')
        index_addr = self.alloc(self.newlabel('__ARR_INDEX_VALUE'), 'uint16')
        limit = self.alloc(self.newlabel('__ARR_INDEX_LIMIT'), 'uint16')
        self.emit_wide_value(index, index_addr, 'uint16')
        self.emit_wide_value(ast.Constant(value=length), limit, 'uint16')
        invalid = self.newlabel('ARRAY_BOUNDS_ERROR')
        valid = self.newlabel('ARRAY_BOUNDS_OK')
        self.emit_unsigned_ge(index_addr, limit, 2, invalid, valid)
        self.label(valid)
        self.emit_array_address_runtime_call(name, index, size, index_addr)
        return 0x93D5, invalid

    def emit_array_read(self, node, dst):
        name, index, typ, size, length = self.array_node_info(node)
        base = self.vars[name]
        constant_index = self.constant_integer(index)
        if constant_index is not None:
            src = base + constant_index * size
            self.emit(f'LDA {src:04X}'); self.emit(f'STA {dst:04X}')
            for off in range(1, size):
                self.emit(f'LDA {src+off:04X}'); self.emit(f'STA {dst+off:04X}')
            return
        effective, invalid = self.emit_dynamic_array_address(name, index, length, size)
        done = self.newlabel('ARR_READ_DONE')
        one = self.const_label(1)
        for off in range(size):
            if off:
                self.emit(f'LDA {effective:04X}'); self.emit(f'LDB {one}'); self.emit('ADD'); self.emit(f'STA {effective:04X}')
                carry = self.newlabel('ARR_READ_ADDR_CARRY')
                advance = self.newlabel('ARR_READ_ADDR_ADVANCED')
                self.emit(f'JZ {carry}'); self.emit(f'JMP {advance}')
                self.label(carry); self.emit(f'LDA {effective+1:04X}'); self.emit(f'LDB {one}'); self.emit('ADD'); self.emit(f'STA {effective+1:04X}')
                self.label(advance)
            self.emit_indirect_call(0, effective, 'ARR_READ_RETURN')
            self.emit(f'LDA {self.indirect_data_addr:04X}'); self.emit(f'STA {dst+off:04X}')
        self.emit(f'JMP {done}')
        self.label(invalid)
        one_status = self.const_label(1); zero = self.const_label(0)
        self.emit(f'LDA {one_status}'); self.emit(f'STA {self.ARRAY_STATUS:04X}')
        for off in range(size):
            self.emit(f'LDA {zero}'); self.emit(f'STA {dst+off:04X}')
        self.label(done)

    def emit_array_write(self, node, src):
        name, index, typ, size, length = self.array_node_info(node)
        base = self.vars[name]
        constant_index = self.constant_integer(index)
        if constant_index is not None:
            dst = base + constant_index * size
            self.emit(f'LDA {src:04X}'); self.emit(f'STA {dst:04X}')
            for off in range(1, size):
                self.emit(f'LDA {src+off:04X}'); self.emit(f'STA {dst+off:04X}')
            return
        effective, invalid = self.emit_dynamic_array_address(name, index, length, size)
        done = self.newlabel('ARR_WRITE_DONE')
        one = self.const_label(1)
        for off in range(size):
            if off:
                self.emit(f'LDA {effective:04X}'); self.emit(f'LDB {one}'); self.emit('ADD'); self.emit(f'STA {effective:04X}')
                carry = self.newlabel('ARR_WRITE_ADDR_CARRY')
                advance = self.newlabel('ARR_WRITE_ADDR_ADVANCED')
                self.emit(f'JZ {carry}'); self.emit(f'JMP {advance}')
                self.label(carry); self.emit(f'LDA {effective+1:04X}'); self.emit(f'LDB {one}'); self.emit('ADD'); self.emit(f'STA {effective+1:04X}')
                self.label(advance)
            self.emit(f'LDA {src+off:04X}'); self.emit(f'STA {self.indirect_data_addr:04X}')
            self.emit_indirect_call(9, effective, 'ARR_WRITE_RETURN')
        self.emit(f'JMP {done}')
        self.label(invalid)
        one_status = self.const_label(1)
        self.emit(f'LDA {one_status}'); self.emit(f'STA {self.ARRAY_STATUS:04X}')
        self.label(done)

    def struct_instance(self, name, struct_type):
        if struct_type not in self.struct_defs:
            raise CompileError(f"неизвестный тип структуры '{struct_type}'")
        field_keys=[f'{name}.{field_name}' for field_name, _ in self.struct_defs[struct_type]]
        if all(key in self.vars for key in field_keys):
            return
        if any(key in self.vars for key in field_keys):
            raise CompileError(f"структура '{name}' объявлена не полностью")
        for field_name, field_type in self.struct_defs[struct_type]:
            self.alloc(f'{name}.{field_name}', field_type)

    def member_key(self, node):
        if not isinstance(node, ast.Attribute) or not isinstance(node.value, ast.Name):
            raise CompileError('поле структуры должно иметь вид object.field')
        key=f'{node.value.id}.{node.attr}'
        if key not in self.vars:
            raise CompileError(f"неизвестное поле структуры '{key}'")
        return key

    def resolve_address_of(self, node):
        if isinstance(node, ast.Name):
            if node.id not in self.vars: raise CompileError(f"переменная '{node.id}' не объявлена")
            addr=self.vars[node.id]
        elif isinstance(node, ast.Attribute):
            addr=self.vars[self.member_key(node)]
        elif isinstance(node, ast.Subscript):
            name,index,typ,size,length=self.array_node_info(node)
            if not isinstance(index,ast.Constant) or not isinstance(index.value,int):
                raise CompileError('address_of(array[index]) пока требует постоянный индекс')
            addr=self.vars[name]+index.value*size
        else:
            raise CompileError('address_of() принимает переменную, поле структуры или элемент массива с постоянным индексом')
        if addr not in self.pointer_targets:
            raise CompileError('указатель может ссылаться только на выделенные глобальные данные программы')
        return addr

    def emit_pointer_read(self, ptr_addr, dst_addr):
        done=self.newlabel('PTR_READ_DONE')
        if self.uses_heap:
            # First try an allocated heap payload. The checked runtime sets
            # 93E6=1 only for a live payload byte; headers/free blocks are hidden.
            zero_heap=self.const_label(0)
            self.emit_copy16(ptr_addr, 0x93DC)
            self.emit_heap_runtime_call('AVO_HEAP_READ_PTR', 'HEAP_READ_PTR')
            heap_miss=self.newlabel('PTR_READ_HEAP_MISS')
            self.emit(f'LDA 93E6'); self.emit(f'LDB {zero_heap}'); self.emit('SUB'); self.emit(f'JZ {heap_miss}')
            self.emit('LDA 93BA'); self.emit(f'STA {dst_addr:04X}'); self.emit(f'JMP {done}')
            self.label(heap_miss)
        if not self.pointer_targets:
            if not self.uses_heap:
                raise CompileError('read_ptr(): в программе нет доступных глобальных данных')
            zero=self.const_label(0)
            self.emit(f'LDA {zero}'); self.emit(f'STA {dst_addr:04X}')
            self.emit(f'JMP {done}')
            self.label(done)
            return
        if len(self.pointer_targets) > 256:
            if self.uses_heap:
                # Heap pointers were already checked above. A large static
                # pointer target set cannot be lowered to the old <=256-way
                # absolute-address switch; fail closed for non-heap pointers.
                zero=self.const_label(0)
                self.emit(f'LDA {zero}'); self.emit(f'STA {dst_addr:04X}')
                self.emit(f'JMP {done}')
                self.label(done)
                return
            raise CompileError('read_ptr(): для статических данных ISA без косвенной адресации поддерживается не более 256 адресуемых байтов')
        zero=self.const_label(0); invalid=self.newlabel('PTR_READ_INVALID')
        pages={}
        for addr in self.pointer_targets: pages.setdefault(addr >> 8, []).append(addr)
        for page, addrs in sorted(pages.items()):
            page_next=self.newlabel('PTR_READ_PAGE_NEXT'); page_hit=self.newlabel('PTR_READ_PAGE')
            page_const=self.const_label(page)
            self.emit(f'LDA {ptr_addr+1:04X}'); self.emit(f'LDB {page_const}'); self.emit('SUB'); self.emit(f'JZ {page_hit}')
            self.emit(f'JMP {page_next}'); self.label(page_hit)
            for addr in addrs:
                nxt=self.newlabel('PTR_READ_NEXT'); hit=self.newlabel('PTR_READ_HIT')
                low=self.const_label(addr & 0xFF)
                self.emit(f'LDA {ptr_addr:04X}'); self.emit(f'LDB {low}'); self.emit('SUB'); self.emit(f'JZ {hit}')
                self.emit(f'JMP {nxt}')
                self.label(hit); self.emit(f'LDA {addr:04X}'); self.emit(f'STA {dst_addr:04X}'); self.emit(f'JMP {done}')
                self.label(nxt)
            self.emit(f'JMP {invalid}')
            self.label(page_next)
        self.label(invalid); self.emit(f'LDA {zero}'); self.emit(f'STA {dst_addr:04X}')
        self.label(done)

    def emit_pointer_write(self, ptr_addr, value_addr):
        done=self.newlabel('PTR_WRITE_DONE')
        if self.uses_heap:
            zero_heap=self.const_label(0)
            self.emit_copy16(ptr_addr, 0x93DC)
            self.emit(f'LDA {value_addr:04X}'); self.emit('STA 93E7')
            self.emit_heap_runtime_call('AVO_HEAP_WRITE_PTR', 'HEAP_WRITE_PTR')
            heap_miss=self.newlabel('PTR_WRITE_HEAP_MISS')
            self.emit(f'LDA 93E6'); self.emit(f'LDB {zero_heap}'); self.emit('SUB'); self.emit(f'JZ {heap_miss}')
            self.emit(f'JMP {done}')
            self.label(heap_miss)
        if not self.pointer_targets:
            if not self.uses_heap:
                raise CompileError('write_ptr(): в программе нет доступных глобальных данных')
            self.emit(f'JMP {done}')
            self.label(done)
            return
        if len(self.pointer_targets) > 256:
            if self.uses_heap:
                # Heap pointers were already checked above; do not generate a
                # huge static pointer dispatch table. Invalid/non-heap writes
                # remain safe no-ops in this mixed large-array case.
                self.emit(f'JMP {done}')
                self.label(done)
                return
            raise CompileError('write_ptr(): для статических данных ISA без косвенной адресации поддерживается не более 256 адресуемых байтов')
        pages={}
        for addr in self.pointer_targets: pages.setdefault(addr >> 8, []).append(addr)
        for page, addrs in sorted(pages.items()):
            page_next=self.newlabel('PTR_WRITE_PAGE_NEXT'); page_hit=self.newlabel('PTR_WRITE_PAGE')
            page_const=self.const_label(page)
            self.emit(f'LDA {ptr_addr+1:04X}'); self.emit(f'LDB {page_const}'); self.emit('SUB'); self.emit(f'JZ {page_hit}')
            self.emit(f'JMP {page_next}'); self.label(page_hit)
            for addr in addrs:
                nxt=self.newlabel('PTR_WRITE_NEXT'); hit=self.newlabel('PTR_WRITE_HIT')
                low=self.const_label(addr & 0xFF)
                self.emit(f'LDA {ptr_addr:04X}'); self.emit(f'LDB {low}'); self.emit('SUB'); self.emit(f'JZ {hit}')
                self.emit(f'JMP {nxt}')
                self.label(hit); self.emit(f'LDA {value_addr:04X}'); self.emit(f'STA {addr:04X}'); self.emit(f'JMP {done}')
                self.label(nxt)
            self.emit(f'JMP {done}')
            self.label(page_next)
        self.label(done)

    def emit_zero_array_call(self, base, total):
        base_lo=self.const_label(base & 0xFF); base_hi=self.const_label((base >> 8) & 0xFF)
        count_lo=self.const_label(total & 0xFF); count_hi=self.const_label((total >> 8) & 0xFF)
        zero=self.const_label(0)
        ret=self.newlabel('ZERO_ARRAY_RET'); ret_lo=self.newlabel('ZERO_ARRAY_RET_LO'); ret_hi=self.newlabel('ZERO_ARRAY_RET_HI')
        self.emit(f'LDA {base_lo}'); self.emit('STA 9A31')
        self.emit(f'LDA {base_hi}'); self.emit('STA 9A32')
        self.emit(f'LDA {count_lo}'); self.emit('STA 9A36')
        self.emit(f'LDA {count_hi}'); self.emit('STA 9A37')
        self.emit(f'LDA {ret_lo}'); self.emit('STA 9A39')
        self.emit(f'LDA {ret_hi}'); self.emit('STA 9A3A')
        self.emit(f'LDA {zero}'); self.emit(f'JMP {self.zero_loop_label}')
        self.label(ret_lo); self.lines.append('    DB 00')
        self.label(ret_hi); self.lines.append('    DB 00')
        self.label(ret)
        self.relocations.append((ret_lo,ret_hi,ret))

    def emit_zero_array_helper_setup(self):
        sta=self.const_label(0x60); jmp=self.const_label(0xC0)
        cont_lo=self.newlabel('ZERO_ARRAY_CONT_LO'); cont_hi=self.newlabel('ZERO_ARRAY_CONT_HI')
        self.zero_cont_lo=cont_lo; self.zero_cont_hi=cont_hi
        self.emit(f'LDA {sta}'); self.emit('STA 9A30')
        self.emit(f'LDA {jmp}'); self.emit('STA 9A33')
        self.emit(f'LDA {cont_lo}'); self.emit('STA 9A34')
        self.emit(f'LDA {cont_hi}'); self.emit('STA 9A35')
        self.emit(f'LDA {jmp}'); self.emit('STA 9A38')

    def emit_zero_array_helper_body(self):
        self.label(self.zero_cont_lo); self.lines.append('    DB 00')
        self.label(self.zero_cont_hi); self.lines.append('    DB 00')
        self.relocations.append((self.zero_cont_lo,self.zero_cont_hi,self.zero_cont_label))
        self.label(self.zero_loop_label); self.emit('JMP 9A30')
        self.label(self.zero_cont_label)
        one=self.const_label(1); zero=self.const_label(0)
        self.emit('LDA 9A31'); self.emit(f'LDB {one}'); self.emit('ADD'); self.emit('STA 9A31')
        high=self.newlabel('ZERO_ARRAY_PTR_HIGH'); count=self.newlabel('ZERO_ARRAY_COUNT'); dec_hi=self.newlabel('ZERO_ARRAY_DEC_HIGH')
        check_hi=self.newlabel('ZERO_ARRAY_CHECK_HIGH'); done=self.newlabel('ZERO_ARRAY_DONE')
        self.emit(f'JZ {high}'); self.emit(f'JMP {count}')
        self.label(high); self.emit('LDA 9A32'); self.emit(f'LDB {one}'); self.emit('ADD'); self.emit('STA 9A32')
        self.label(count)
        self.emit('LDA 9A36'); self.emit(f'LDB {zero}'); self.emit('SUB'); self.emit(f'JZ {dec_hi}')
        self.emit('LDA 9A36'); self.emit(f'LDB {one}'); self.emit('SUB'); self.emit('STA 9A36'); self.emit(f'JMP {check_hi}')
        self.label(dec_hi); self.emit('LDA 9A36'); self.emit(f'LDB {one}'); self.emit('SUB'); self.emit('STA 9A36')
        self.emit('LDA 9A37'); self.emit(f'LDB {one}'); self.emit('SUB'); self.emit('STA 9A37')
        self.label(check_hi)
        self.emit('LDA 9A36'); self.emit(f'LDB {zero}'); self.emit('SUB'); self.emit(f'JZ {check_hi}_HIGH')
        self.emit(f'LDA {zero}'); self.emit(f'JMP {self.zero_loop_label}')
        self.label(f'{check_hi}_HIGH'); self.emit('LDA 9A37'); self.emit(f'LDB {zero}'); self.emit('SUB'); self.emit(f'JZ {done}')
        self.emit(f'LDA {zero}'); self.emit(f'JMP {self.zero_loop_label}')
        self.label(done); self.emit('JMP 9A38')

    def type_of(self,node):
        if isinstance(node,ast.Attribute):
            return self.var_types[self.member_key(node)]
        if isinstance(node,ast.Name):
            if node.id not in self.vars: raise CompileError(f"переменная '{node.id}' не объявлена")
            if node.id in self.array_lengths: raise CompileError(f"массив '{node.id}' нельзя использовать без индекса")
            return self.var_types[node.id]
        if isinstance(node, ast.Subscript):
            return self.array_node_info(node)[2]
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='abs' and len(node.args)==1:
            return self.type_of(node.args[0])
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in ('sin','cos','tan','sqrt','floor','ceil','round','pow','radians','degrees'):
            return 'q8_8'
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in ('read32','rand'): return 'int32'
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='read16': return 'int16'
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in ('address_of','alloc'): return 'uint16'
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='read_ptr': return 'byte'
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in self.function_info:
            return self.function_info[node.func.id]['return_type']
        if isinstance(node,ast.Constant) and isinstance(node.value,(int,float)):
            return 'q8_8' if isinstance(node.value,float) else 'int32' if not -32768<=node.value<=32767 else 'int16' if not 0<=node.value<=255 else 'byte'
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.Invert)):
            return self.type_of(node.operand)
        if isinstance(node,ast.BinOp):
            return self.type_of(node.left)
        return 'byte'

    def fixed_raw(self,value,vartype):
        if vartype=='q8_8':
            raw=int((decimal.Decimal(str(value))*decimal.Decimal(256)).to_integral_value(rounding=decimal.ROUND_HALF_UP))
            if not -32768 <= raw <= 32767: raise CompileError(f'значение {value} вне диапазона Q8.8 (-128..127.996)')
            return raw & 0xFFFF
        iv=int(value)
        if vartype=='int32':
            if not -2147483648 <= iv <= 2147483647: raise CompileError(f'значение {value} вне диапазона int32')
            return iv & 0xFFFFFFFF
        if vartype=='uint16':
            if not 0<=iv<=65535: raise CompileError(f'значение {value} вне диапазона uint16')
        else:
            if not -32768<=iv<=32767: raise CompileError(f'значение {value} вне диапазона int16')
        return iv & 0xFFFF

    def const16_labels(self,raw):
        lo=self.const_label(raw & 0xFF); hi=self.const_label((raw>>8)&0xFF)
        return lo,hi

    def emit_copy16(self,src,dst):
        self.emit(f'LDA {src:04X}'); self.emit(f'STA {dst:04X}')
        self.emit(f'LDA {src+1:04X}'); self.emit(f'STA {dst+1:04X}')

    def emit_copy_n(self, src, dst, size):
        for off in range(size):
            self.emit(f'LDA {src+off:04X}'); self.emit(f'STA {dst+off:04X}')

    def emit_neg16(self,src,dst,size=2):
        ff=self.const_label(0xFF); one=self.const_label(1)
        for off in range(size):
            self.emit(f'LDA {src+off:04X}'); self.emit(f'LDB {ff}'); self.emit('XOR'); self.emit(f'STA {dst+off:04X}')
        done=self.newlabel('NEG_DONE')
        for off in range(size):
            carry=self.newlabel('NEG_CARRY')
            self.emit(f'LDA {dst+off:04X}'); self.emit(f'LDB {one}'); self.emit('ADD'); self.emit(f'STA {dst+off:04X}')
            if off < size-1:
                self.emit(f'JZ {carry}'); self.emit(f'JMP {done}'); self.label(carry)
            else:
                self.emit(f'JMP {done}')
        self.label(done)

    def emit_shift_right_one(self, src, dst, size, signed):
        zero=self.const_label(0)
        self.emit(f'LDA {zero}')
        for off in range(size): self.emit(f'STA {dst+off:04X}')
        for off in range(size):
            for bit in range(1,8):
                skip=self.newlabel('SHR_SKIP')
                mask=self.const_label(1 << bit)
                shifted=self.const_label(1 << (bit-1))
                self.emit(f'LDA {src+off:04X}'); self.emit(f'LDB {mask}'); self.emit('AND'); self.emit(f'JZ {skip}')
                self.emit(f'LDA {dst+off:04X}'); self.emit(f'LDB {shifted}'); self.emit('OR'); self.emit(f'STA {dst+off:04X}')
                self.label(skip)
            if off+1 < size:
                skip=self.newlabel('SHR_CARRY_SKIP')
                one=self.const_label(1); high=self.const_label(0x80)
                self.emit(f'LDA {src+off+1:04X}'); self.emit(f'LDB {one}'); self.emit('AND'); self.emit(f'JZ {skip}')
                self.emit(f'LDA {dst+off:04X}'); self.emit(f'LDB {high}'); self.emit('OR'); self.emit(f'STA {dst+off:04X}')
                self.label(skip)
            elif signed:
                skip=self.newlabel('SHR_SIGN_SKIP')
                sign=self.const_label(0x80); high=self.const_label(0x80)
                self.emit(f'LDA {src+off:04X}'); self.emit(f'LDB {sign}'); self.emit('AND'); self.emit(f'JZ {skip}')
                self.emit(f'LDA {dst+off:04X}'); self.emit(f'LDB {high}'); self.emit('OR'); self.emit(f'STA {dst+off:04X}')
                self.label(skip)

    def emit_shift(self, node, dst, vartype):
        if vartype not in ('byte','int16','uint16','int32','q8_8'):
            raise CompileError('сдвиги поддерживаются для целочисленных типов')
        if isinstance(node.right, ast.Constant):
            if not isinstance(node.right.value, int) or not 0 <= node.right.value <= 255:
                raise CompileError('сдвиг: величина должна быть целым числом 0..255')
        elif self.type_of(node.right) != 'byte':
            raise CompileError('переменная величина сдвига должна иметь тип byte')
        size=self.TYPE_SIZES[vartype]
        current=self.alloc(self.newlabel('__SHIFT_CURRENT'),vartype)
        nxt=self.alloc(self.newlabel('__SHIFT_NEXT'),vartype)
        count=self.alloc(self.newlabel('__SHIFT_COUNT'),'byte')
        self.emit_wide_value(node.left,current,vartype)
        self.emit_wide_value(node.right,count,'byte')
        loop=self.newlabel('SHIFT_LOOP'); done=self.newlabel('SHIFT_DONE')
        zero=self.const_label(0); one=self.const_label(1)
        self.label(loop)
        self.emit(f'LDA {count:04X}'); self.emit(f'LDB {zero}'); self.emit('SUB'); self.emit(f'JZ {done}')
        if isinstance(node.op,ast.LShift):
            if size == 1:
                self.emit(f'LDA {current:04X}'); self.emit(f'LDB {current:04X}'); self.emit('ADD'); self.emit(f'STA {nxt:04X}')
            else:
                self.emit_wide_addsub(current,current,nxt,False,size)
        else:
            self.emit_shift_right_one(current,nxt,size,vartype in ('int16','int32','q8_8'))
        self.emit_copy_n(nxt,current,size)
        self.emit(f'LDA {count:04X}'); self.emit(f'LDB {one}'); self.emit('SUB'); self.emit(f'STA {count:04X}')
        self.emit(f'JMP {loop}')
        self.label(done); self.emit_copy_n(current,dst,size)

    def emit_wide_addsub(self,left,right,dst,subtract=False,size=2):
        # Multi-byte arithmetic without a hardware carry flag. Carry/borrow is
        # reconstructed per byte and propagated through a one-byte workspace.
        ff=self.const_label(0xFF); one=self.const_label(1); zero=self.const_label(0); bit7=self.const_label(0x80)
        ta=self.alloc('__ARITH_TA'); tb=self.alloc('__ARITH_TB'); td=self.alloc('__ARITH_TD')
        cin=self.alloc('__ARITH_CIN'); cout=self.alloc('__ARITH_COUT')
        self.emit(f'LDA {zero}'); self.emit(f'STA {cin:04X}')
        for off in range(size):
            a=left+off; b=right+off; d=dst+off
            cin_path=self.newlabel('ARITH_CIN'); no_cin=self.newlabel('ARITH_NO_CIN'); after_cin=self.newlabel('ARITH_AFTER_CIN')
            carry1=self.newlabel('ARITH_CARRY1'); no_carry1=self.newlabel('ARITH_NOCARRY1'); carry_ready=self.newlabel('ARITH_CARRY_READY')
            if not subtract:
                self.emit(f'LDA {a:04X}'); self.emit(f'LDB {b:04X}'); self.emit('ADD'); self.emit(f'STA {d:04X}')
                self.emit(f'LDA {a:04X}'); self.emit(f'LDB {b:04X}'); self.emit('AND'); self.emit(f'STA {ta:04X}')
                self.emit(f'LDA {a:04X}'); self.emit(f'LDB {b:04X}'); self.emit('OR'); self.emit(f'STA {tb:04X}')
                self.emit(f'LDA {d:04X}'); self.emit(f'LDB {ff}'); self.emit('XOR'); self.emit(f'STA {td:04X}')
                self.emit(f'LDA {tb:04X}'); self.emit(f'LDB {td:04X}'); self.emit('AND'); self.emit(f'LDB {ta:04X}'); self.emit('OR'); self.emit(f'LDB {bit7}'); self.emit('AND'); self.emit(f'JN {carry1}')
            else:
                self.emit(f'LDA {a:04X}'); self.emit(f'LDB {b:04X}'); self.emit('SUB'); self.emit(f'STA {d:04X}')
                self.emit(f'LDA {a:04X}'); self.emit(f'LDB {ff}'); self.emit('XOR'); self.emit(f'LDB {b:04X}'); self.emit('AND'); self.emit(f'STA {ta:04X}')
                self.emit(f'LDA {a:04X}'); self.emit(f'LDB {b:04X}'); self.emit('XOR'); self.emit(f'LDB {ff}'); self.emit('XOR'); self.emit(f'STA {tb:04X}')
                self.emit(f'LDA {tb:04X}'); self.emit(f'LDB {d:04X}'); self.emit('AND'); self.emit(f'LDB {ta:04X}'); self.emit('OR'); self.emit(f'LDB {bit7}'); self.emit('AND'); self.emit(f'JN {carry1}')
            self.emit(f'JMP {no_carry1}')
            self.label(carry1); self.emit(f'LDA {one}'); self.emit(f'STA {cout:04X}'); self.emit(f'JMP {carry_ready}')
            self.label(no_carry1); self.emit(f'LDA {zero}'); self.emit(f'STA {cout:04X}')
            self.label(carry_ready)
            self.emit(f'LDA {cin:04X}'); self.emit(f'LDB {zero}'); self.emit('SUB'); self.emit(f'JZ {no_cin}')
            # Incorporate incoming carry/borrow. Propagate it if the raw byte
            # result wraps (FF+1) or underflows (00-1).
            if not subtract:
                self.emit(f'LDA {d:04X}'); self.emit(f'LDB {ff}'); self.emit('XOR'); self.emit(f'JZ {cin_path}')
            else:
                self.emit(f'LDA {d:04X}'); self.emit(f'LDB {zero}'); self.emit('XOR'); self.emit(f'JZ {cin_path}')
            self.emit(f'JMP {after_cin}')
            self.label(cin_path); self.emit(f'LDA {one}'); self.emit(f'STA {cout:04X}')
            self.label(after_cin)
            self.emit(f'LDA {d:04X}'); self.emit(f'LDB {one}'); self.emit('SUB' if subtract else 'ADD'); self.emit(f'STA {d:04X}')
            self.emit(f'JMP {no_carry1}') if False else None
            done_byte=self.newlabel('ARITH_BYTE_DONE')
            self.emit(f'JMP {done_byte}')
            self.label(no_cin)
            self.label(done_byte)
            self.emit(f'LDA {cout:04X}'); self.emit(f'STA {cin:04X}')

    def emit_save_current_return(self):
        if self.current_function is not None:
            info = self.current_frame_info if self.uses_recursive_stack else self.function_info[self.current_function]
            slot=info['saved_return']
            self.emit('LDA 93F1'); self.emit(f'STA {slot:04X}')
            self.emit('LDA 93F2'); self.emit(f'STA {slot+1:04X}')

    def emit_restore_current_return(self):
        if self.current_function is not None:
            info = self.current_frame_info if self.uses_recursive_stack else self.function_info[self.current_function]
            slot=info['saved_return']
            self.emit(f'LDA {slot:04X}'); self.emit('STA 93F1')
            self.emit(f'LDA {slot+1:04X}'); self.emit('STA 93F2')

    def emit_heap_runtime_call(self, runtime_name, prefix):
        target=self.runtime_labels.get(runtime_name)
        if target is None:
            raise CompileError(f'в runtime отсутствует процедура {runtime_name}')
        c0=self.const_label(0xC0)
        cont=self.newlabel(prefix+'_CONT'); rlo=self.newlabel(prefix+'_RET_LO'); rhi=self.newlabel(prefix+'_RET_HI')
        self.emit_save_current_return()
        self.emit(f'LDA {c0}'); self.emit('STA 93F0')
        self.emit(f'LDA {rlo}'); self.emit('STA 93F1')
        self.emit(f'LDA {rhi}'); self.emit('STA 93F2')
        self.emit(f'JMP {target:04X}')
        self.label(cont)
        self.emit_restore_current_return()
        after=self.newlabel(prefix+'_AFTER_DATA')
        self.emit(f'JMP {after}')
        self.label(rlo); self.lines.append('    DB 00')
        self.label(rhi); self.lines.append('    DB 00')
        self.label(after)
        self.relocations.append((rlo,rhi,cont))

    def emit_math_runtime_call(self, runtime_name, result_addr, dst, prefix, result_size=2):
        target=self.runtime_labels.get(runtime_name)
        if target is None:
            raise CompileError(f'в runtime отсутствует процедура {runtime_name}')
        c0=self.const_label(0xC0)
        cont=self.newlabel(prefix+'_CONT'); rlo=self.newlabel(prefix+'_RET_LO'); rhi=self.newlabel(prefix+'_RET_HI')
        self.emit_save_current_return()
        self.emit(f'LDA {c0}'); self.emit('STA 93F0')
        self.emit(f'LDA {rlo}'); self.emit('STA 93F1')
        self.emit(f'LDA {rhi}'); self.emit('STA 93F2')
        self.emit(f'JMP {target:04X}')
        self.label(cont)
        self.emit_restore_current_return()
        for off in range(result_size):
            self.emit(f'LDA {result_addr+off:04X}'); self.emit(f'STA {dst+off:04X}')
        after=self.newlabel(prefix+'_AFTER_DATA')
        self.emit(f'JMP {after}')
        self.label(rlo); self.lines.append('    DB 00')
        self.label(rhi); self.lines.append('    DB 00')
        self.label(after)
        self.relocations.append((rlo,rhi,cont))

    def emit_int32_binary_runtime(self, left, right, dst, runtime_name, prefix, result_addr=0x9310):
        for off in range(4):
            self.emit(f'LDA {left+off:04X}'); self.emit(f'STA {0x9300+off:04X}')
            self.emit(f'LDA {right+off:04X}'); self.emit(f'STA {0x9304+off:04X}')
        self.emit_math_runtime_call(runtime_name,result_addr,dst,prefix,result_size=4)

    def emit_q8_binary_runtime(self, left, right, dst, runtime_name, prefix):
        self.emit(f'LDA {left:04X}'); self.emit('STA 9300')
        self.emit(f'LDA {left+1:04X}'); self.emit('STA 9301')
        self.emit(f'LDA {right:04X}'); self.emit('STA 9302')
        self.emit(f'LDA {right+1:04X}'); self.emit('STA 9303')
        self.emit_math_runtime_call(runtime_name,0x9304,dst,prefix)

    def emit_user_function_call(self, node, dst=None):
        fn=node.func.id
        signature=self.function_info[fn]
        if len(node.args)!=len(signature['params']) or node.keywords:
            raise CompileError(f"{fn}(): ожидалось аргументов: {len(signature['params'])}")

        target_depth = (self.current_depth + 1) if self.current_function is not None and self.uses_recursive_stack else 0
        if self.uses_recursive_stack and target_depth >= self.MAX_CALL_DEPTH:
            # The ISA has no indirect addressing. The bounded stack is therefore
            # emitted as depth-specialized frames; this branch is the hard guard.
            one=self.const_label(1); zero=self.const_label(0)
            self.emit(f'LDA {one}'); self.emit(f'STA {self.STACK_STATUS:04X}')
            if dst is not None:
                for off in range(self.TYPE_SIZES[signature['return_type']]):
                    self.emit(f'LDA {zero}'); self.emit(f'STA {dst+off:04X}')
            return

        info = self.function_frames[(fn,target_depth)] if self.uses_recursive_stack else signature
        # Evaluate/copy arguments in the caller frame before entering the callee.
        for arg, (param_name, param_type, param_addr) in zip(node.args, info['params']):
            tmp=self.alloc(self.newlabel('__CALL_ARG'),param_type)
            self.emit_wide_value(arg,tmp,param_type)
            self.emit_copy_n(tmp,param_addr,self.TYPE_SIZES[param_type])
        self.emit_save_current_return()
        c0=self.const_label(0xC0)
        cont=self.newlabel(fn.upper()+'_CALL_CONT')
        rlo=self.newlabel(fn.upper()+'_CALL_RET_LO')
        rhi=self.newlabel(fn.upper()+'_CALL_RET_HI')
        self.emit(f'LDA {c0}'); self.emit('STA 93F0')
        self.emit(f'LDA {rlo}'); self.emit('STA 93F1')
        self.emit(f'LDA {rhi}'); self.emit('STA 93F2')
        self.emit(f'JMP {info["label"]}')
        self.label(cont)
        self.emit_restore_current_return()
        if dst is not None:
            self.emit_copy_n(info['return_addr'],dst,self.TYPE_SIZES[signature['return_type']])
        after=self.newlabel(fn.upper()+'_CALL_AFTER')
        self.emit(f'JMP {after}')
        self.label(rlo); self.lines.append('    DB 00')
        self.label(rhi); self.lines.append('    DB 00')
        self.label(after)
        self.relocations.append((rlo,rhi,cont))

    def emit_wide_rounding(self,node,dst,vartype,mode):
        tmp=self.alloc(self.newlabel('__ROUND_SRC'),vartype)
        self.emit_wide_value(node,tmp,vartype)
        zero=self.const_label(0); one=self.const_label(1); half=self.const_label(0x80)
        no_inc=self.newlabel('ROUND_NO_INC'); done=self.newlabel('ROUND_DONE')
        # Q8.8's high byte is the integral floor; low byte is the fraction.
        if mode=='floor':
            self.emit(f'LDA {zero}'); self.emit(f'STA {dst:04X}')
            self.emit(f'LDA {tmp+1:04X}'); self.emit(f'STA {dst+1:04X}')
            return
        self.emit(f'LDA {tmp:04X}'); self.emit(f'LDB {zero}'); self.emit('SUB'); self.emit(f'JZ {no_inc}')
        if mode=='ceil':
            self.emit(f'LDA {tmp+1:04X}'); self.emit(f'LDB {one}'); self.emit('ADD'); self.emit(f'STA {dst+1:04X}')
        else:  # nearest integer, ties away from zero
            is_negative=self.newlabel('ROUND_NEGATIVE')
            self.emit(f'LDA {tmp+1:04X}'); self.emit(f'LDB {half}'); self.emit('AND'); self.emit(f'JN {is_negative}')
            # Positive: increment if fractional part >= 0.5.
            self.emit(f'LDA {tmp:04X}'); self.emit(f'LDB {half}'); self.emit('AND'); self.emit(f'JN {self.newlabel("ROUND_INC_POS")}')
            inc_pos=self.lines[-1].split()[-1]
            self.emit(f'JMP {no_inc}'); self.label(inc_pos)
            self.emit(f'LDA {tmp+1:04X}'); self.emit(f'LDB {one}'); self.emit('ADD'); self.emit(f'STA {dst+1:04X}')
            self.emit(f'JMP {done}')
            self.label(is_negative)
            # Negative: high byte already represents floor; only values whose
            # fractional complement is strictly greater than 0.5 round toward ceil.
            self.emit(f'LDA {tmp:04X}'); self.emit(f'LDB {half}'); self.emit('SUB'); self.emit(f'JN {no_inc}'); self.emit(f'JZ {no_inc}')
            self.emit(f'LDA {tmp+1:04X}'); self.emit(f'LDB {one}'); self.emit('ADD'); self.emit(f'STA {dst+1:04X}')
        self.emit(f'JMP {done}')
        self.label(no_inc); self.emit(f'LDA {tmp+1:04X}'); self.emit(f'STA {dst+1:04X}')
        self.label(done)
        self.emit(f'LDA {zero}'); self.emit(f'STA {dst:04X}')

    def emit_wide_value(self,node,dst,vartype):
        if isinstance(node,ast.Constant) and isinstance(node.value,(int,float)):
            raw=self.fixed_raw(node.value,vartype)
            size=self.TYPE_SIZES[vartype]
            for off in range(size):
                lab=self.const_label((raw >> (8*off)) & 0xFF)
                self.emit(f'LDA {lab}'); self.emit(f'STA {dst+off:04X}')
            return
        if isinstance(node,ast.Subscript):
            tmp=self.alloc(self.newlabel('__ARR_WIDE'),vartype)
            self.emit_array_read(node,tmp)
            size=self.array_node_info(node)[3]
            if size == 1:
                z=self.const_label(0); self.emit(f'LDA {z}'); self.emit(f'STA {tmp+1:04X}')
            self.emit_copy_n(tmp,dst,self.TYPE_SIZES[vartype]); return
        if isinstance(node,ast.Attribute):
            key=self.member_key(node); src=self.vars[key]
            src_size=self.var_sizes[key]; dst_size=self.TYPE_SIZES[vartype]
            self.emit_copy_n(src,dst,min(src_size,dst_size))
            if src_size < dst_size:
                if self.var_types[key] == 'int16' and src_size == 2:
                    sign=self.const_label(0x80); neg=self.newlabel('FIELD_EXT_NEG'); done=self.newlabel('FIELD_EXT_DONE')
                    self.emit(f'LDA {src+1:04X}'); self.emit(f'LDB {sign}'); self.emit('AND'); self.emit(f'JN {neg}')
                    zero=self.const_label(0)
                    for off in range(src_size,dst_size): self.emit(f'LDA {zero}'); self.emit(f'STA {dst+off:04X}')
                    self.emit(f'JMP {done}'); self.label(neg)
                    ff=self.const_label(0xFF)
                    for off in range(src_size,dst_size): self.emit(f'LDA {ff}'); self.emit(f'STA {dst+off:04X}')
                    self.label(done)
                else:
                    zero=self.const_label(0)
                    for off in range(src_size,dst_size): self.emit(f'LDA {zero}'); self.emit(f'STA {dst+off:04X}')
            return
        if isinstance(node,ast.Name):
            src=self.vars[node.id]
            src_size=self.var_sizes[node.id]; dst_size=self.TYPE_SIZES[vartype]
            self.emit_copy_n(src,dst,min(src_size,dst_size))
            if src_size < dst_size:
                fill=0xFF if self.var_types[node.id]=='int16' and self.var_sizes[node.id]==2 else 0
                if self.var_types[node.id]=='int16':
                    sign=self.const_label(0x80); nonneg=self.newlabel('EXT_NONNEG'); done=self.newlabel('EXT_DONE')
                    self.emit(f'LDA {src+1:04X}'); self.emit(f'LDB {sign}'); self.emit('AND'); self.emit(f'JN {nonneg}_NEG')
                    z=self.const_label(0);
                    for off in range(src_size,dst_size): self.emit(f'LDA {z}'); self.emit(f'STA {dst+off:04X}')
                    self.emit(f'JMP {done}'); self.label(f'{nonneg}_NEG')
                    ff=self.const_label(0xFF)
                    for off in range(src_size,dst_size): self.emit(f'LDA {ff}'); self.emit(f'STA {dst+off:04X}')
                    self.label(done)
                else:
                    z=self.const_label(fill)
                    for off in range(src_size,dst_size): self.emit(f'LDA {z}'); self.emit(f'STA {dst+off:04X}')
            return
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.USub) and isinstance(node.operand,ast.Constant) and isinstance(node.operand.value,(int,float)):
            raw=self.fixed_raw(-node.operand.value,vartype); size=self.TYPE_SIZES[vartype]
            for off in range(size):
                lab=self.const_label((raw >> (8*off)) & 0xFF); self.emit(f'LDA {lab}'); self.emit(f'STA {dst+off:04X}')
            return
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.USub):
            tmp=self.alloc(self.newlabel('__NEG_SRC'),vartype)
            self.emit_wide_value(node.operand,tmp,vartype); self.emit_neg16(tmp,dst,self.TYPE_SIZES[vartype]); return
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.Invert):
            tmp=self.alloc(self.newlabel('__NOT_SRC'),vartype)
            ff=self.const_label(0xFF)
            self.emit_wide_value(node.operand,tmp,vartype)
            for off in range(self.TYPE_SIZES[vartype]):
                self.emit(f'LDA {tmp+off:04X}'); self.emit(f'LDB {ff}'); self.emit('XOR'); self.emit(f'STA {dst+off:04X}')
            return
        if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.BitAnd,ast.BitOr,ast.BitXor)):
            left=self.alloc(self.newlabel('__BIT_LEFT'),vartype); right=self.alloc(self.newlabel('__BIT_RIGHT'),vartype)
            self.emit_wide_value(node.left,left,vartype); self.emit_wide_value(node.right,right,vartype)
            op={ast.BitAnd:'AND',ast.BitOr:'OR',ast.BitXor:'XOR'}[type(node.op)]
            for off in range(self.TYPE_SIZES[vartype]):
                self.emit(f'LDA {left+off:04X}'); self.emit(f'LDB {right+off:04X}'); self.emit(op); self.emit(f'STA {dst+off:04X}')
            return
        if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.LShift,ast.RShift)):
            self.emit_shift(node,dst,vartype); return
        if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Add,ast.Sub)):
            lt=self.alloc(self.newlabel('__WLEFT'),vartype); rt=self.alloc(self.newlabel('__WRIGHT'),vartype)
            self.emit_wide_value(node.left,lt,vartype); self.emit_wide_value(node.right,rt,vartype)
            self.emit_wide_addsub(lt,rt,dst,isinstance(node.op,ast.Sub),self.TYPE_SIZES[vartype]); return
        if isinstance(node,ast.BinOp) and isinstance(node.op,ast.Mult):
            if vartype == 'int32':
                lt=self.alloc(self.newlabel('__I32_MUL_LEFT'),'int32')
                rt=self.alloc(self.newlabel('__I32_MUL_RIGHT'),'int32')
                self.emit_wide_value(node.left,lt,'int32')
                self.emit_wide_value(node.right,rt,'int32')
                self.emit_int32_binary_runtime(lt,rt,dst,'AVO_I32_MUL','I32_MUL')
                return
            if vartype != 'q8_8':
                raise CompileError('умножение пока реализовано только для int32 и q8_8')
            lt=self.alloc(self.newlabel('__BIN_LEFT'),'q8_8')
            rt=self.alloc(self.newlabel('__BIN_RIGHT'),'q8_8')
            self.emit_wide_value(node.left,lt,'q8_8')
            self.emit_wide_value(node.right,rt,'q8_8')
            self.emit_q8_binary_runtime(lt,rt,dst,'AVO_QMUL','QMUL')
            return
        if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Div,ast.Mod)):
            if vartype == 'int32':
                lt=self.alloc(self.newlabel('__I32_DIV_LEFT'),'int32')
                rt=self.alloc(self.newlabel('__I32_DIV_RIGHT'),'int32')
                self.emit_wide_value(node.left,lt,'int32')
                self.emit_wide_value(node.right,rt,'int32')
                result_addr=0x9308 if isinstance(node.op,ast.Div) else 0x9310
                self.emit_int32_binary_runtime(lt,rt,dst,'AVO_I32_DIVMOD',
                                                'I32_DIV' if isinstance(node.op,ast.Div) else 'I32_MOD',
                                                result_addr=result_addr)
                return
            if not isinstance(node.op,ast.Div) or vartype != 'q8_8':
                raise CompileError('остаток поддерживается только для int32; деление доступно для int32 и q8_8')
            lt=self.alloc(self.newlabel('__BIN_LEFT'),'q8_8')
            rt=self.alloc(self.newlabel('__BIN_RIGHT'),'q8_8')
            self.emit_wide_value(node.left,lt,'q8_8')
            self.emit_wide_value(node.right,rt,'q8_8')
            self.emit_q8_binary_runtime(lt,rt,dst,'AVO_QDIV','QDIV')
            return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in ('sin','cos') and len(node.args)==1:
            if vartype!='q8_8': raise CompileError('sin/cos принимают и возвращают только q8_8')
            arg=self.alloc(self.newlabel('__TRIG_ARG'),'q8_8')
            self.emit_wide_value(node.args[0],arg,'q8_8')
            self.emit(f'LDA {arg:04X}'); self.emit('STA 9300')
            self.emit(f'LDA {arg+1:04X}'); self.emit('STA 9301')
            c0=self.const_label(0xC0)
            cont=self.newlabel('TRIG_CONT'); rlo=self.newlabel('TRIG_RET_LO'); rhi=self.newlabel('TRIG_RET_HI')
            self.emit_save_current_return()
            self.emit(f'LDA {c0}'); self.emit('STA 93F0')
            self.emit(f'LDA {rlo}'); self.emit('STA 93F1')
            self.emit(f'LDA {rhi}'); self.emit('STA 93F2')
            target=self.runtime_labels.get('AVO_SIN' if node.func.id=='sin' else 'AVO_COS')
            if target is None: raise CompileError(f'в runtime отсутствует процедура {node.func.id}')
            self.emit(f'JMP {target:04X}')
            self.label(cont)
            self.emit_restore_current_return()
            self.emit('LDA 9302'); self.emit(f'STA {dst:04X}')
            self.emit('LDA 9303'); self.emit(f'STA {dst+1:04X}')
            after_data=self.newlabel('TRIG_AFTER_DATA')            self.emit(f'JMP {after_data}')
            self.label(rlo); self.lines.append('    DB 00')
            self.label(rhi); self.lines.append('    DB 00')
            self.label(after_data)
            self.relocations.append((rlo,rhi,cont))
            return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='tan' and len(node.args)==1:
            if vartype!='q8_8': raise CompileError('tan() принимает и возвращает только q8_8')
            arg=self.alloc(self.newlabel('__TAN_ARG'),'q8_8')
            sn=self.alloc(self.newlabel('__TAN_SIN'),'q8_8')
            cs=self.alloc(self.newlabel('__TAN_COS'),'q8_8')
            self.emit_wide_value(node.args[0],arg,'q8_8')
            self.emit(f'LDA {arg:04X}'); self.emit('STA 9300')
            self.emit(f'LDA {arg+1:04X}'); self.emit('STA 9301')
            self.emit_math_runtime_call('AVO_SIN',0x9302,sn,'TAN_SIN')
            self.emit(f'LDA {arg:04X}'); self.emit('STA 9300')
            self.emit(f'LDA {arg+1:04X}'); self.emit('STA 9301')
            self.emit_math_runtime_call('AVO_COS',0x9302,cs,'TAN_COS')
            self.emit_q8_binary_runtime(sn,cs,dst,'AVO_QDIV','TAN_DIV')
            return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='pow' and len(node.args)==2:
            exp_node=node.args[1]
            if isinstance(exp_node,ast.UnaryOp) and isinstance(exp_node.op,ast.USub) and isinstance(exp_node.operand,ast.Constant):
                exp_value=-exp_node.operand.value
            elif isinstance(exp_node,ast.Constant):
                exp_value=exp_node.value
            else:
                exp_value=None
            if vartype!='q8_8' or not isinstance(exp_value,(int,float)) or int(exp_value)!=exp_value:
                raise CompileError('pow(base, exponent) пока требует целый постоянный exponent и тип q8_8')
            exponent=int(exp_value)
            if abs(exponent)>8: raise CompileError('pow(): в этой версии модуль exponent ограничен 8')
            base=self.alloc(self.newlabel('__POW_BASE'),'q8_8')
            result=self.alloc(self.newlabel('__POW_RESULT'),'q8_8')
            one_value=ast.Constant(value=1.0)
            self.emit_wide_value(node.args[0],base,'q8_8')
            self.emit_wide_value(one_value,result,'q8_8')
            for _ in range(abs(exponent)):
                nxt=self.alloc(self.newlabel('__POW_STEP'),'q8_8')
                self.emit_q8_binary_runtime(result,base,nxt,'AVO_QMUL','POW_MUL')
                result=nxt
            if exponent<0:
                one_tmp=self.alloc(self.newlabel('__POW_ONE'),'q8_8')
                self.emit_wide_value(one_value,one_tmp,'q8_8')
                self.emit_q8_binary_runtime(one_tmp,result,dst,'AVO_QDIV','POW_RECIP')
            else:
                self.emit_copy16(result,dst)
            return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in ('radians','degrees') and len(node.args)==1:
            if vartype!='q8_8': raise CompileError('radians()/degrees() принимают и возвращают только q8_8')
            arg=self.alloc(self.newlabel('__ANGLE_ARG'),'q8_8')
            quotient=self.alloc(self.newlabel('__ANGLE_QUOT'),'q8_8')
            factor=self.alloc(self.newlabel('__ANGLE_FACTOR'),'q8_8')
            self.emit_wide_value(node.args[0],arg,'q8_8')
            if node.func.id=='radians':
                divisor=ast.Constant(value=45.0); multiplier=ast.Constant(value=0.78515625)
            else:
                divisor=ast.Constant(value=0.78515625); multiplier=ast.Constant(value=45.0)
            den=self.alloc(self.newlabel('__ANGLE_DEN'),'q8_8')
            self.emit_wide_value(divisor,den,'q8_8')
            self.emit_q8_binary_runtime(arg,den,quotient,'AVO_QDIV','ANGLE_DIV')
            self.emit_wide_value(multiplier,factor,'q8_8')
            self.emit_q8_binary_runtime(quotient,factor,dst,'AVO_QMUL','ANGLE_MUL')
            return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='sqrt' and len(node.args)==1:
            if vartype!='q8_8': raise CompileError('sqrt() принимает и возвращает только q8_8')
            arg=self.alloc(self.newlabel('__SQRT_ARG'),'q8_8')
            self.emit_wide_value(node.args[0],arg,'q8_8')
            self.emit(f'LDA {arg:04X}'); self.emit('STA 9300')
            self.emit(f'LDA {arg+1:04X}'); self.emit('STA 9301')
            self.emit_math_runtime_call('AVO_SQRT',0x9304,dst,'SQRT')
            return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in ('floor','ceil','round') and len(node.args)==1:
            if vartype!='q8_8': raise CompileError(f"{node.func.id}() принимает только q8_8")
            self.emit_wide_rounding(node.args[0],dst,vartype,node.func.id); return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='alloc':
            if vartype != 'uint16': raise CompileError('alloc(size) возвращает указатель uint16')
            if len(node.args) != 1 or node.keywords: raise CompileError('alloc(size): ожидается один позиционный аргумент')
            size_type=self.type_of(node.args[0])
            if size_type not in ('byte','int16','uint16'):
                raise CompileError('alloc(size): размер должен иметь целочисленный тип byte, int16 или uint16')
            size_tmp=self.alloc(self.newlabel('__HEAP_SIZE'),'uint16')
            self.emit_wide_value(node.args[0],size_tmp,'uint16')
            self.emit_copy16(size_tmp,0x93B6)
            self.emit_heap_runtime_call('AVO_HEAP_ALLOC','HEAP_ALLOC')
            self.emit_copy16(0x93C8,dst)
            return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='address_of' and len(node.args)==1:
            if vartype != 'uint16': raise CompileError('address_of() возвращает uint16')
            addr=self.resolve_address_of(node.args[0])
            lo=self.const_label(addr & 0xFF); hi=self.const_label((addr >> 8) & 0xFF)
            self.emit(f'LDA {lo}'); self.emit(f'STA {dst:04X}')
            self.emit(f'LDA {hi}'); self.emit(f'STA {dst+1:04X}')
            return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='read_ptr' and len(node.args)==1:
            if self.type_of(node.args[0]) != 'uint16': raise CompileError('read_ptr(pointer) требует указатель uint16')
            ptr=self.alloc(self.newlabel('__PTR_READ_ADDR'),'uint16')
            self.emit_wide_value(node.args[0],ptr,'uint16')
            self.emit_pointer_read(ptr,dst)
            for off in range(1,self.TYPE_SIZES[vartype]):
                zero=self.const_label(0); self.emit(f'LDA {zero}'); self.emit(f'STA {dst+off:04X}')
            return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in ('read16','read32') and len(node.args)==1:
            a=int(self.addr(node.args[0]),16); size=self.TYPE_SIZES[vartype]
            for off in range(size): self.emit(f'LDA {(a+off)&0xFFFF:04X}'); self.emit(f'STA {dst+off:04X}')
            return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in self.function_info:
            ret_type=self.function_info[node.func.id]['return_type']
            ret_size=self.TYPE_SIZES[ret_type]; dst_size=self.TYPE_SIZES[vartype]
            tmp=self.alloc(self.newlabel('__FUNC_RESULT'),ret_type)
            self.emit_user_function_call(node,tmp)
            self.emit_copy_n(tmp,dst,min(ret_size,dst_size))
            if ret_size < dst_size:
                if ret_type == 'int16':
                    sign=self.const_label(0x80); neg=self.newlabel('FUNC_EXT_NEG'); done=self.newlabel('FUNC_EXT_DONE')
                    self.emit(f'LDA {tmp+1:04X}'); self.emit(f'LDB {sign}'); self.emit('AND'); self.emit(f'JN {neg}')
                    zero=self.const_label(0)
                    for off in range(ret_size,dst_size): self.emit(f'LDA {zero}'); self.emit(f'STA {dst+off:04X}')
                    self.emit(f'JMP {done}'); self.label(neg)
                    ff=self.const_label(0xFF)
                    for off in range(ret_size,dst_size): self.emit(f'LDA {ff}'); self.emit(f'STA {dst+off:04X}')
                    self.label(done)
                else:
                    zero=self.const_label(0)
                    for off in range(ret_size,dst_size): self.emit(f'LDA {zero}'); self.emit(f'STA {dst+off:04X}')
            return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='rand' and len(node.args)==0:
            if vartype != 'int32': raise CompileError('rand() возвращает int32')
            # ANSI-style 32-bit LCG: state = state * 1664525 + 1013904223 (mod 2^32).
            # The persistent state lives outside per-program variables and runtime scratch.
            state=0x9370
            multiplier=self.alloc(self.newlabel('__RAND_MUL'),'int32')
            product=self.alloc(self.newlabel('__RAND_PRODUCT'),'int32')
            increment=self.alloc(self.newlabel('__RAND_INC'),'int32')
            updated=self.alloc(self.newlabel('__RAND_UPDATED'),'int32')
            self.emit_wide_value(ast.Constant(value=1664525),multiplier,'int32')
            self.emit_int32_binary_runtime(state,multiplier,product,'AVO_I32_MUL','RAND_MUL')
            self.emit_wide_value(ast.Constant(value=1013904223),increment,'int32')
            self.emit_wide_addsub(product,increment,updated,False,4)
            self.emit_copy_n(updated,state,4)
            self.emit_copy_n(state,dst,4)
            # Return a non-negative signed int32 in the range 0..INT32_MAX.
            mask=self.const_label(0x7F)
            self.emit(f'LDA {dst+3:04X}'); self.emit(f'LDB {mask}'); self.emit('AND'); self.emit(f'STA {dst+3:04X}')
            return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='abs' and len(node.args)==1:
            tmp=self.alloc(self.newlabel('__ABS_SRC'),vartype); self.emit_wide_value(node.args[0],tmp,vartype)
            neg=self.newlabel('ABS_NEG'); done=self.newlabel('ABS_DONE'); bit=self.const_label(0x80); sign_addr=tmp+self.TYPE_SIZES[vartype]-1
            self.emit(f'LDA {sign_addr:04X}'); self.emit(f'LDB {bit}'); self.emit('AND'); self.emit(f'JN {neg}')
            self.emit_copy_n(tmp,dst,self.TYPE_SIZES[vartype]); self.emit(f'JMP {done}'); self.label(neg); self.emit_neg16(tmp,dst,self.TYPE_SIZES[vartype]); self.label(done); return
        raise CompileError('для int32 пока поддерживаются +, -, unary -, abs(), сравнения и read32(); int32 * и / войдут в следующий runtime-подэтап')
    def addr(self,node):
        if isinstance(node,ast.Name):
            if node.id not in self.vars: raise CompileError(f"переменная '{node.id}' не объявлена")
            return f'{self.vars[node.id]:04X}'
        if isinstance(node,ast.Constant) and isinstance(node.value,int) and 0<=node.value<=65535: return f'{node.value:04X}'
        raise CompileError('адрес должен быть именем переменной или целой константой 0..65535')
    def load(self,node):
        if isinstance(node, ast.Subscript):
            if self.array_node_info(node)[3] != 1:
                raise CompileError('16-битный элемент массива нельзя использовать как byte; объявите переменную нужного типа')
            tmp=self.alloc(self.newlabel('__ARR_BYTE'),'byte')
            self.emit_array_read(node,tmp); self.emit(f'LDA {tmp:04X}'); return
        if isinstance(node,ast.Constant) and isinstance(node.value,int) and 0<=node.value<=255:
            lab=self.newlabel('K'); self.emit(f'LDA {lab}'); self.constants.append((lab,node.value)); return
        if isinstance(node,ast.Attribute):
            key=self.member_key(node)
            if self.var_sizes[key] != 1:
                raise CompileError('многобайтовое поле структуры нельзя читать как byte')
            self.emit(f'LDA {self.vars[key]:04X}'); return
        if isinstance(node,ast.Name):
            if node.id not in self.vars: raise CompileError(f"переменная '{node.id}' не объявлена")
            if node.id in self.array_lengths: raise CompileError(f"массив '{node.id}' нельзя читать без индекса")
            self.emit(f'LDA {self.vars[node.id]:04X}'); return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='getkey' and len(node.args)==0:
            wait=self.newlabel('GETKEY_WAIT')
            zero=self.const_label(0)
            self.label(wait); self.emit('LDA 9FFD'); self.emit(f'LDB {zero}'); self.emit('SUB'); self.emit(f'JZ {wait}')
            return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in ('read8','PEEK') and len(node.args)==1:
            self.emit(f'LDA {self.addr(node.args[0])}'); return
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='read_ptr' and len(node.args)==1:
            tmp=self.alloc(self.newlabel('__PTR_READ_BYTE'),'byte'); self.emit_wide_value(node,tmp,'byte'); self.emit(f'LDA {tmp:04X}'); return
        raise CompileError('выражение пока должно быть байтовой константой, переменной или read8(адрес)')
    def expr_to(self,node,dst):
        dtype=self.var_types.get(dst,'byte')
        if dtype!='byte' or (isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in self.function_info) or (isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.Invert)) or (isinstance(node,ast.BinOp) and isinstance(node.op,(ast.LShift,ast.RShift))):
            self.emit_wide_value(node,self.vars[dst],dtype)
            return
        if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Add,ast.Sub,ast.BitAnd,ast.BitOr,ast.BitXor)):
            left_tmp=self.alloc(self.newlabel('__BYTE_LHS'),'byte')
            right_tmp=self.alloc(self.newlabel('__BYTE_RHS'),'byte')
            self.load(node.left); self.emit(f'STA {left_tmp:04X}')
            self.load(node.right); self.emit(f'STA {right_tmp:04X}')
            self.emit(f'LDA {left_tmp:04X}'); self.emit(f'LDB {right_tmp:04X}')
            op={ast.Add:'ADD',ast.Sub:'SUB',ast.BitAnd:'AND',ast.BitOr:'OR',ast.BitXor:'XOR'}[type(node.op)]
            self.emit(op); self.emit(f'STA {self.vars[dst]:04X}'); return
        self.load(node); self.emit(f'STA {self.vars[dst]:04X}')
    def cond_false(self,test,fail):
        if not isinstance(test,ast.Compare) or len(test.ops)!=1 or len(test.comparators)!=1:
            raise CompileError('условие должно быть простым сравнением: ==, !=, <, >=')
        op=test.ops[0]
        if not isinstance(op,(ast.Eq,ast.NotEq,ast.Lt,ast.GtE)):
            raise CompileError('поддерживаются сравнения ==, !=, <, >=')
        rhs=test.comparators[0]
        lt=self.type_of(test.left); rt=self.type_of(rhs)
        wide = lt!='byte' or rt!='byte'
        if wide:
            typ = max((lt, rt), key=lambda t: self.TYPE_SIZES.get(t, 1))
            if typ=='byte': typ='int16'
            size=self.TYPE_SIZES[typ]
            a=self.alloc(self.newlabel('__CMP_A'),typ); b=self.alloc(self.newlabel('__CMP_B'),typ)
            self.emit_wide_value(test.left,a,typ); self.emit_wide_value(rhs,b,typ)
            if isinstance(op,(ast.Eq,ast.NotEq)):
                acc=self.alloc(self.newlabel('__CMP_ACC'),'byte'); zero=self.const_label(0)
                self.emit(f'LDA {zero}'); self.emit(f'STA {acc:04X}')
                for off in range(size):
                    self.emit(f'LDA {a+off:04X}'); self.emit(f'LDB {b+off:04X}'); self.emit('XOR'); self.emit(f'LDB {acc:04X}'); self.emit('OR'); self.emit(f'STA {acc:04X}')
                if isinstance(op,ast.Eq):
                    equal=self.newlabel('CMP_EQUAL')
                    self.emit(f'LDA {acc:04X}'); self.emit(f'JZ {equal}'); self.emit(f'JMP {fail}'); self.label(equal)
                else:
                    self.emit(f'LDA {acc:04X}'); self.emit(f'JZ {fail}')
                return
            less=self.newlabel('CMP_LESS'); ge=self.newlabel('CMP_GE'); done=self.newlabel('CMP_DONE')
            signbit=self.const_label(0x80)
            # Signed comparison: differing sign bits decide immediately.
            self.emit(f'LDA {a+size-1:04X}'); self.emit(f'LDB {signbit}'); self.emit('AND'); self.emit(f'JN {self.newlabel("CMP_A_NEG") }')
            a_neg_label=self.lines[-1].split()[-1]
            self.emit(f'LDA {b+size-1:04X}'); self.emit(f'LDB {signbit}'); self.emit('AND'); self.emit(f'JN {less}')
            self.emit(f'JMP {self.newlabel("CMP_SAME_SIGN")}')
            same_label=self.lines[-1].split()[-1]
            self.label(a_neg_label); self.emit(f'LDA {b+size-1:04X}'); self.emit(f'LDB {signbit}'); self.emit('AND'); self.emit(f'JN {same_label}'); self.emit(f'JMP {less}')
            self.label(same_label)
            ff=self.const_label(0xFF); bit=self.const_label(0x80)
            t1=self.alloc(self.newlabel('__CMP_T1')); t2=self.alloc(self.newlabel('__CMP_T2')); t3=self.alloc(self.newlabel('__CMP_T3'))
            for off in reversed(range(size)):
                next_byte=self.newlabel('CMP_NEXT_BYTE')
                self.emit(f'LDA {a+off:04X}'); self.emit(f'LDB {b+off:04X}'); self.emit('XOR'); self.emit(f'JZ {next_byte}')
                # borrow-out of a-b determines unsigned a < b for this byte.
                self.emit(f'LDA {a+off:04X}'); self.emit(f'LDB {ff}'); self.emit('XOR'); self.emit(f'LDB {b+off:04X}'); self.emit('AND'); self.emit(f'STA {t1:04X}')
                self.emit(f'LDA {a+off:04X}'); self.emit(f'LDB {b+off:04X}'); self.emit('XOR'); self.emit(f'LDB {ff}'); self.emit('XOR'); self.emit(f'STA {t2:04X}')
                self.emit(f'LDA {a+off:04X}'); self.emit(f'LDB {b+off:04X}'); self.emit('SUB'); self.emit(f'STA {t3:04X}')
                self.emit(f'LDA {t2:04X}'); self.emit(f'LDB {t3:04X}'); self.emit('AND'); self.emit(f'LDB {t1:04X}'); self.emit('OR'); self.emit(f'LDB {bit}'); self.emit('AND'); self.emit(f'JN {less}')
                self.emit(f'JMP {ge}')
                self.label(next_byte)
            self.emit(f'JMP {ge}')
            self.label(less)
            if isinstance(op,ast.Lt): self.emit(f'JMP {done}')
            else: self.emit(f'JMP {fail}')
            self.label(ge)
            if isinstance(op,ast.GtE): self.emit(f'JMP {done}')
            else: self.emit(f'JMP {fail}')
            self.label(done)
            return
        self.load(test.left)
        r=test.comparators[0]
        if isinstance(r,ast.Name): self.emit(f'LDB {self.vars.get(r.id, self.alloc(r.id)):04X}')
        elif isinstance(r,ast.Constant) and isinstance(r.value,int) and 0<=r.value<=255:
            lab=self.newlabel('K'); self.emit(f'LDB {lab}'); self.constants.append((lab,r.value))
        else: raise CompileError('правая часть условия должна быть переменной или byte-константой')
        if isinstance(op, (ast.Eq, ast.NotEq)):
            tmp=self.alloc('__cmp_tmp')
            self.emit(f'STA {tmp:04X}')       # preserve left operand; B still holds right
            self.emit('MOV A,B')             # A = right
            self.emit(f'LDB {tmp:04X}')       # B = left
            self.emit('XOR')                  # equal iff XOR is zero
            if isinstance(op, ast.Eq):
                ok=self.newlabel('EQ_OK'); self.emit(f'JZ {ok}'); self.emit(f'JMP {fail}'); self.label(ok)
            else:
                self.emit(f'JZ {fail}')
        else:
            self.emit('SUB')
            if isinstance(op,ast.Lt):
                ok=self.newlabel('CMP_OK'); self.emit(f'JN {ok}'); self.emit(f'JMP {fail}'); self.label(ok)
            elif isinstance(op,ast.GtE): self.emit(f'JN {fail}')
    def block(self,body):
        for n in body: self.stmt(n)
    def stmt(self,n):
        if isinstance(n,ast.FunctionDef):
            return
        elif isinstance(n,ast.Pass):
            return
        elif isinstance(n,ast.Return):
            if self.current_function is None:
                raise CompileError('return разрешён только внутри пользовательской функции')
            info=self.current_frame_info if self.uses_recursive_stack else self.function_info[self.current_function]
            if n.value is None:
                zero=self.alloc(self.newlabel('__RETURN_ZERO'),info['return_type'])
                self.emit_wide_value(ast.Constant(value=0),zero,info['return_type'])
                src=zero
            else:
                src=self.alloc(self.newlabel('__RETURN_VALUE'),info['return_type'])
                self.emit_wide_value(n.value,src,info['return_type'])
            self.emit_copy_n(src,info['return_addr'],self.TYPE_SIZES[info['return_type']])
            self.emit(f'JMP {info["epilogue"]}')
        elif isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Attribute): self.expr_to(n.value,self.member_key(n.targets[0]))
        elif isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name): self.expr_to(n.value,n.targets[0].id)
        elif isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Subscript):
            target=n.targets[0]; arr_name,index,typ,size,_=self.array_node_info(target)
            if isinstance(index,ast.Constant):
                dst=self.vars[arr_name]+index.value*size
                self.emit_wide_value(n.value,dst,typ)
            else:
                tmp_name=self.newlabel('__ARR_STORE'); tmp=self.alloc(tmp_name,typ)
                if size==1: self.expr_to(n.value,tmp_name)
                else: self.emit_wide_value(n.value,tmp,typ)
                self.emit_array_write(target,tmp)
        elif isinstance(n,ast.AnnAssign) and isinstance(n.target,ast.Name):
            if isinstance(n.annotation,ast.Name) and n.annotation.id in self.struct_defs:
                if n.value is not None: raise CompileError('инициализация структуры целиком пока не поддерживается; задайте поля отдельно')
                self.struct_instance(n.target.id,n.annotation.id)
                return
            spec=self.array_spec(n.annotation)
            if spec:
                typ,length=spec
                if n.target.id not in self.array_lengths: self.alloc_array(n.target.id,typ,length)
                # Static arrays have deterministic zero initialization, including
                # elements omitted from a partial initializer.
                base=self.vars[n.target.id]; total=self.TYPE_SIZES[typ]*length
                if total > 32:
                    self.emit_zero_array_call(base,total)
                else:
                    zero=self.const_label(0)
                    for offset in range(total):
                        self.emit(f'LDA {zero}'); self.emit(f'STA {base+offset:04X}')
                if n.value is not None:
                    if not isinstance(n.value,ast.List) or len(n.value.elts)>length:
                        raise CompileError('инициализатор массива должен быть списком не длиннее объявленной длины')
                    for i,value in enumerate(n.value.elts):
                        dst=base+i*self.TYPE_SIZES[typ]
                        self.emit_wide_value(value,dst,typ)
            else:
                self.alloc(n.target.id, ast.unparse(n.annotation))
                if n.value is not None: self.expr_to(n.value,n.target.id)
        elif isinstance(n,ast.If):
            els=self.newlabel('ELSE'); end=self.newlabel('ENDIF'); self.cond_false(n.test,els); self.block(n.body)
            if n.orelse: self.emit(f'JMP {end}'); self.label(els); self.block(n.orelse); self.label(end)
            else: self.label(els)
        elif isinstance(n,ast.While):
            top=self.newlabel('WHILE'); end=self.newlabel('WEND'); self.label(top); self.cond_false(n.test,end); self.block(n.body); self.emit(f'JMP {top}'); self.label(end)
        elif isinstance(n,ast.For):
            if not isinstance(n.target,ast.Name) or not isinstance(n.iter,ast.Call) or not isinstance(n.iter.func,ast.Name) or n.iter.func.id!='range' or len(n.iter.args)!=1 or not isinstance(n.iter.args[0],ast.Constant) or not isinstance(n.iter.args[0].value,int) or not 0<=n.iter.args[0].value<=255:
                raise CompileError('for поддерживает только форму: for i in range(ЧИСЛО):')
            var=self.alloc(n.target.id); self.emit(f'LDA {self.const_label(0)}'); self.emit(f'STA {var:04X}')
            top=self.newlabel('FOR'); end=self.newlabel('FEND'); self.label(top)
            self.emit(f'LDA {var:04X}'); lab=self.newlabel('K'); self.emit(f'LDB {lab}'); self.constants.append((lab,n.iter.args[0].value & 255)); self.emit('SUB'); self.emit(f'JZ {end}'); self.block(n.body)
            one=self.const_label(1); self.emit(f'LDA {var:04X}'); self.emit(f'LDB {one}'); self.emit('ADD'); self.emit(f'STA {var:04X}'); self.emit(f'JMP {top}'); self.label(end)
        elif isinstance(n,ast.Expr) and isinstance(n.value,ast.Call): self.call(n.value)
        else: raise CompileError(f'неподдерживаемая конструкция: {type(n).__name__}')
    def const_label(self,v):
        lab=self.newlabel('K'); self.constants.append((lab,v)); return lab

    def emit_unsigned_ge(self, left, right, size, yes, no):
        """Emit an unsigned little-endian comparison: branch to yes iff left >= right."""
        t1=self.alloc('__UCMP_T1','byte')
        t2=self.alloc('__UCMP_T2','byte')
        t3=self.alloc('__UCMP_T3','byte')
        ff=self.const_label(0xFF); bit=self.const_label(0x80)
        for off in reversed(range(size)):
            same=self.newlabel('UCMP_SAME')
            self.emit(f'LDA {left+off:04X}'); self.emit(f'LDB {right+off:04X}'); self.emit('XOR'); self.emit(f'JZ {same}')
            self.emit(f'LDA {left+off:04X}'); self.emit(f'LDB {ff}'); self.emit('XOR'); self.emit(f'LDB {right+off:04X}'); self.emit('AND'); self.emit(f'STA {t1:04X}')
            self.emit(f'LDA {left+off:04X}'); self.emit(f'LDB {right+off:04X}'); self.emit('XOR'); self.emit(f'LDB {ff}'); self.emit('XOR'); self.emit(f'STA {t2:04X}')
            self.emit(f'LDA {left+off:04X}'); self.emit(f'LDB {right+off:04X}'); self.emit('SUB'); self.emit(f'STA {t3:04X}')
            self.emit(f'LDA {t2:04X}'); self.emit(f'LDB {t3:04X}'); self.emit('AND'); self.emit(f'LDB {t1:04X}'); self.emit('OR'); self.emit(f'LDB {bit}'); self.emit('AND')
            self.emit(f'JN {no}')
            self.emit(f'JMP {yes}')
            self.label(same)
        self.emit(f'JMP {yes}')

    def emit_print32_call(self, src):
        for off in range(4):
            self.emit(f'LDA {src+off:04X}')
            self.emit(f'STA {0x9300+off:04X}')
        target=self.runtime_labels.get('AVO_PRINT32')
        if target is None:
            raise CompileError('в runtime отсутствует процедура AVO_PRINT32')
        c0=self.const_label(0xC0)
        cont=self.newlabel('PRINT32_CONT')
        rlo=self.newlabel('PRINT32_RET_LO'); rhi=self.newlabel('PRINT32_RET_HI')
        after=self.newlabel('PRINT32_AFTER')
        self.emit_save_current_return()
        self.emit(f'LDA {c0}'); self.emit('STA 93F0')
        self.emit(f'LDA {rlo}'); self.emit('STA 93F1')
        self.emit(f'LDA {rhi}'); self.emit('STA 93F2')
        self.emit(f'JMP {target:04X}')
        self.label(cont); self.emit_restore_current_return(); self.emit(f'JMP {after}')
        self.label(rlo); self.lines.append('    DB 00')
        self.label(rhi); self.lines.append('    DB 00')
        self.label(after)
        self.relocations.append((rlo,rhi,cont))

    def emit_print_q8(self, node):
        raw=self.alloc('__PRINT_Q8_RAW','q8_8')
        integer=self.alloc('__PRINT_Q8_INT','int32')
        frac=self.alloc('__PRINT_Q8_FRAC','q8_8')
        scaled=self.alloc('__PRINT_Q8_SCALED','q8_8')
        tens=self.alloc('__PRINT_Q8_TENS','byte')
        self.emit_wide_value(node,raw,'q8_8')
        sign=self.const_label(0x80)
        positive=self.newlabel('PRINT_Q8_POS')
        neg=self.newlabel('PRINT_Q8_NEG')
        self.emit(f'LDA {raw+1:04X}'); self.emit(f'LDB {sign}'); self.emit('AND'); self.emit(f'JN {neg}')
        self.emit(f'JMP {positive}')
        self.label(neg)
        minus=self.const_label(ord('-')); self.emit(f'LDA {minus}'); self.emit('STA 9FFF')
        self.emit_neg16(raw,raw,2)
        self.label(positive)
        zero=self.const_label(0)
        self.emit(f'LDA {raw+1:04X}'); self.emit(f'STA {integer:04X}')
        for off in (1,2,3):
            self.emit(f'LDA {zero}'); self.emit(f'STA {integer+off:04X}')
        self.emit_print32_call(integer)
        self.emit(f'LDA {raw:04X}'); self.emit(f'STA {frac:04X}')
        self.emit(f'LDA {zero}'); self.emit(f'STA {frac+1:04X}')
        hundred=self.alloc('__PRINT_Q8_HUNDRED','q8_8')
        self.emit_wide_value(ast.Constant(value=100.0),hundred,'q8_8')
        self.emit_q8_binary_runtime(frac,hundred,scaled,'AVO_QMUL','PRINT_Q8_SCALE')
        dot=self.const_label(ord('.')); self.emit(f'LDA {dot}'); self.emit('STA 9FFF')
        ten=self.const_label(10); one=self.const_label(1); ascii_zero=self.const_label(ord('0'))
        self.emit(f'LDA {zero}'); self.emit(f'STA {tens:04X}')
        loop=self.newlabel('PRINT_Q8_TENS_LOOP'); done=self.newlabel('PRINT_Q8_TENS_DONE')
        self.label(loop)
        self.emit(f'LDA {scaled+1:04X}'); self.emit(f'LDB {ten}'); self.emit('SUB'); self.emit(f'JN {done}')
        self.emit(f'STA {scaled+1:04X}')
        self.emit(f'LDA {tens:04X}'); self.emit(f'LDB {one}'); self.emit('ADD'); self.emit(f'STA {tens:04X}')
        self.emit(f'JMP {loop}')
        self.label(done)
        self.emit(f'LDA {tens:04X}'); self.emit(f'LDB {ascii_zero}'); self.emit('ADD'); self.emit('STA 9FFF')
        self.emit(f'LDA {scaled+1:04X}'); self.emit(f'LDB {ascii_zero}'); self.emit('ADD'); self.emit('STA 9FFF')

    def emit_print_integer(self, node):
        typ=self.type_of(node)
        if typ == 'q8_8':
            self.emit_print_q8(node)
            return
        if typ not in ('byte','int16','uint16','int32'):
            raise CompileError(f'print/println: неподдерживаемый тип {typ}')
        tmp=self.alloc('__PRINT_VALUE','int32')
        self.emit_wide_value(node,tmp,'int32')
        self.emit_print32_call(tmp)

    def emit_print(self, call, newline=False):
        for arg in call.args:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                for b in arg.value.encode('ascii','replace'):
                    lab=self.const_label(b); self.emit(f'LDA {lab}'); self.emit('STA 9FFF')
            else:
                self.emit_print_integer(arg)
        if newline:
            for b in (13,10):
                lab=self.const_label(b); self.emit(f'LDA {lab}'); self.emit('STA 9FFF')


    def emit_terminal_bytes(self, values):
        for value in values:
            lab=self.const_label(value)
            self.emit(f'LDA {lab}')
            self.emit('STA 9FFF')

    def emit_cursor_position(self, col, row):
        self.emit_terminal_bytes(tuple(f'\x1b[{row};{col}H'.encode('ascii')))

    def terminal_geometry_args(self, call, count, name):
        if len(call.args) != count or call.keywords:
            raise CompileError(f'{name}(): ожидалось аргументов: {count}')
        values=[]
        for arg in call.args:
            if not isinstance(arg,ast.Constant) or not isinstance(arg.value,int):
                raise CompileError(f'{name}(): координаты и размеры должны быть целыми константами')
            values.append(int(arg.value))
        return values

    def call(self,c):
        if not isinstance(c.func,ast.Name): raise CompileError('вызов только встроенных функций')
        fn=c.func.id
        if fn in ('print','println'):
            self.emit_print(c, newline=(fn=='println'))
        elif fn=='putc' and len(c.args)==1:
            if isinstance(c.args[0], ast.BinOp):
                tmp=self.alloc('__call_tmp'); self.expr_to(c.args[0], '__call_tmp'); self.emit(f'LDA {tmp:04X}')
            else: self.load(c.args[0])
            self.emit('STA 9FFF')
        elif fn=='srand' and len(c.args)==1:
            seed=self.alloc(self.newlabel('__RAND_SEED'),'int32')
            self.emit_wide_value(c.args[0],seed,'int32')
            self.emit_copy_n(seed,0x9370,4)
        elif fn in ('cls', 'clear_screen') and len(c.args)==0:
            self.emit_terminal_bytes((0x1B, ord('['), ord('2'), ord('J'), 0x1B, ord('['), ord('H')))
        elif fn=='home' and len(c.args)==0:
            self.emit_terminal_bytes((0x1B, ord('['), ord('H')))
        elif fn=='clear_line' and len(c.args)==0:
            self.emit_terminal_bytes((0x1B, ord('['), ord('2'), ord('K')))
        elif fn=='hide_cursor' and len(c.args)==0:
            self.emit_terminal_bytes((0x1B, ord('['), ord('?'), ord('2'), ord('5'), ord('l')))
        elif fn=='show_cursor' and len(c.args)==0:
            self.emit_terminal_bytes((0x1B, ord('['), ord('?'), ord('2'), ord('5'), ord('h')))
        elif fn=='screen_enter' and len(c.args)==0:
            self.emit_terminal_bytes((0x1B, ord('['), ord('?'), ord('1'), ord('0'), ord('4'), ord('9'), ord('h'), 0x1B, ord('['), ord('2'), ord('J'), 0x1B, ord('['), ord('H'), 0x1B, ord('['), ord('?'), ord('2'), ord('5'), ord('l')))
        elif fn=='screen_exit' and len(c.args)==0:
            self.emit_terminal_bytes((0x1B, ord('['), ord('?'), ord('2'), ord('5'), ord('h'), 0x1B, ord('['), ord('?'), ord('1'), ord('0'), ord('4'), ord('9'), ord('l')))
        elif fn=='cursor' and len(c.args)==2:
            if not all(isinstance(a, ast.Constant) and isinstance(a.value, int) for a in c.args):
                raise CompileError('cursor(column, row): пока координаты должны быть целыми константами')
            col,row=(int(a.value) for a in c.args)
            if not (1 <= col <= 255 and 1 <= row <= 255):
                raise CompileError('cursor(column, row): координаты должны быть в диапазоне 1..255')
            self.emit_cursor_position(col,row)
        elif fn=='print_at' and len(c.args)==3 and isinstance(c.args[2], ast.Constant) and isinstance(c.args[2].value, str):
            if not all(isinstance(a, ast.Constant) and isinstance(a.value, int) for a in c.args[:2]):
                raise CompileError('print_at(column, row, text): координаты должны быть целыми константами')
            col,row=(int(a.value) for a in c.args[:2])
            if not (1 <= col <= 255 and 1 <= row <= 255):
                raise CompileError('print_at(): координаты должны быть в диапазоне 1..255')
            self.emit_cursor_position(col,row)
            self.emit_terminal_bytes(tuple(c.args[2].value.encode('ascii','replace')))
        elif fn=='draw_box':
            col,row,width,height=self.terminal_geometry_args(c,4,'draw_box')
            if not (1<=col<=255 and 1<=row<=255 and 2<=width<=255 and 2<=height<=255 and col+width-1<=255 and row+height-1<=255):
                raise CompileError('draw_box(): размеры должны быть >=2, координаты и границы в диапазоне 1..255')
            top='+'+'-'*(width-2)+'+'
            middle='|'+' '*(width-2)+'|'
            for y in range(height):
                self.emit_cursor_position(col,row+y)
                line=top if y==0 or y==height-1 else middle
                self.emit_terminal_bytes(tuple(line.encode('ascii')))
        elif fn=='clear_region':
            col,row,width,height=self.terminal_geometry_args(c,4,'clear_region')
            if not (1<=col<=255 and 1<=row<=255 and 1<=width<=255 and 1<=height<=255 and col+width-1<=255 and row+height-1<=255):
                raise CompileError('clear_region(): область выходит за пределы координат 1..255')
            for y in range(height):
                self.emit_cursor_position(col,row+y)
                self.emit_terminal_bytes(tuple(b' '*width))
        elif fn in ('draw_hline','draw_vline'):
            if len(c.args) not in (3,4) or c.keywords:
                raise CompileError(f'{fn}(column, row, length [, character])')
            col,row,length=self.terminal_geometry_args(ast.Call(func=c.func,args=c.args[:3],keywords=[]),3,fn)
            char='-' if fn=='draw_hline' else '|'
            if len(c.args)==4:
                if not isinstance(c.args[3],ast.Constant) or not isinstance(c.args[3].value,str) or len(c.args[3].value)!=1 or not c.args[3].value.isascii():
                    raise CompileError(f'{fn}(): character должен быть одной ASCII-буквой')
                char=c.args[3].value
            if not (1<=col<=255 and 1<=row<=255 and 1<=length<=255 and (col+length-1<=255 if fn=='draw_hline' else row+length-1<=255)):
                raise CompileError(f'{fn}(): линия выходит за пределы координат 1..255')
            for i in range(length):
                self.emit_cursor_position(col+i if fn=='draw_hline' else col,row if fn=='draw_hline' else row+i)
                self.emit_terminal_bytes((ord(char),))
        elif fn in self.function_info:
            self.emit_user_function_call(c,None)
        elif fn=='free':
            if len(c.args) != 1 or c.keywords:
                raise CompileError('free(pointer): ожидается один позиционный аргумент')
            pointer_type=self.type_of(c.args[0])
            if pointer_type not in ('byte','int16','uint16'):
                raise CompileError('free(pointer): указатель должен иметь целочисленный тип')
            ptr=self.alloc(self.newlabel('__HEAP_FREE_PTR'),'uint16')
            self.emit_wide_value(c.args[0],ptr,'uint16')
            self.emit_copy16(ptr,0x93DC)
            self.emit_heap_runtime_call('AVO_HEAP_FREE','HEAP_FREE')
        elif fn=='write_ptr' and len(c.args)==2:
            if self.type_of(c.args[0]) != 'uint16': raise CompileError('write_ptr(pointer, value) требует указатель uint16')
            ptr=self.alloc(self.newlabel('__PTR_WRITE_ADDR'),'uint16'); value=self.alloc(self.newlabel('__PTR_WRITE_VALUE'),'byte')
            self.emit_wide_value(c.args[0],ptr,'uint16'); self.emit_wide_value(c.args[1],value,'byte')
            self.emit_pointer_write(ptr,value)
        elif fn in ('write8','POKE') and len(c.args)==2:
            self.load(c.args[1]); self.emit(f'STA {self.addr(c.args[0])}')
        elif fn in ('write16','POKE16','write32') and len(c.args)==2:
            expected=4 if fn=='write32' else 2
            if isinstance(c.args[1],ast.Name): value_key=c.args[1].id
            elif isinstance(c.args[1],ast.Attribute): value_key=self.member_key(c.args[1])
            else: value_key=None
            if value_key is None or self.var_sizes.get(value_key,1)!=expected:
                raise CompileError(f'{fn}(address, value) требует переменную/поле размером {expected} байт')
            a=int(self.addr(c.args[0]),16); v=self.vars[value_key]
            for off in range(expected): self.emit(f'LDA {v+off:04X}'); self.emit(f'STA {(a+off)&0xFFFF:04X}')
        elif fn in ('print_raw16','print_raw32') and len(c.args)==1 and isinstance(c.args[0],ast.Name):
            expected=4 if fn=='print_raw32' else 2
            if self.var_sizes.get(c.args[0].id,1)!=expected: raise CompileError(f'{fn}() требует переменную размером {expected} байта')
            v=self.vars[c.args[0].id]
            for off in range(expected): self.emit(f'LDA {v+off:04X}'); self.emit('STA 9FFF')
        elif fn == 'exit' and len(c.args)==0:
            # Route through the common epilogue so an alternate terminal screen is restored.
            self.emit('JMP PROGRAM_END')
        else: raise CompileError(f"функция '{fn}' пока не реализована в backend v0.1")
    def emit_screen_cleanup(self):
        if self.uses_alt_screen:
            self.emit_terminal_bytes((0x1B, ord('['), ord('?'), ord('2'), ord('5'), ord('h'),
                                      0x1B, ord('['), ord('?'), ord('1'), ord('0'), ord('4'), ord('9'), ord('l')))

    def compile(self):
        self.constants=[]
        self.uses_alt_screen = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'screen_enter' for n in ast.walk(self.tree))
        self.zero_helper_needed = any(isinstance(n,ast.AnnAssign) and self.array_spec(n.annotation) is not None and (self.TYPE_SIZES[self.array_spec(n.annotation)[0]] * self.array_spec(n.annotation)[1] > 32) for n in ast.walk(self.tree))
        self.uses_indirect_array = any(
            isinstance(n, ast.Subscript)
            and isinstance(n.value, ast.Name)
            and n.value.id != 'array'
            and self.constant_integer(n.slice) is None
            for n in ast.walk(self.tree)
        )
        self.uses_heap = any(
            isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ('alloc','free')
            for n in ast.walk(self.tree)
        )
        # Separate top-level functions from the executable main block.
        main_body=[]
        for node in self.tree.body:
            if isinstance(node,ast.ClassDef):
                if node.name in self.struct_defs:
                    raise CompileError(f"структура '{node.name}' объявлена повторно")
                if node.bases or node.decorator_list or not node.body:
                    raise CompileError(f"{node.name}: структуры должны содержать только типизированные поля")
                fields=[]; seen_fields=set()
                for field in node.body:
                    if not isinstance(field,ast.AnnAssign) or not isinstance(field.target,ast.Name) or field.value is not None or not isinstance(field.annotation,ast.Name) or field.annotation.id not in self.TYPE_SIZES:
                        raise CompileError(f"{node.name}: поле должно иметь вид name: byte/int16/uint16/q8_8/int32")
                    if field.target.id in seen_fields: raise CompileError(f"{node.name}: поле '{field.target.id}' объявлено повторно")
                    seen_fields.add(field.target.id); fields.append((field.target.id,field.annotation.id))
                self.struct_defs[node.name]=fields
            elif isinstance(node,ast.FunctionDef):
                if node.name in self.function_defs:
                    raise CompileError(f"функция '{node.name}' объявлена повторно")
                if node.decorator_list or node.args.vararg or node.args.kwarg or node.args.kwonlyargs or node.args.defaults or node.args.kw_defaults:
                    raise CompileError(f"{node.name}(): декораторы, *args, **kwargs и значения аргументов по умолчанию не поддерживаются")
                if not isinstance(node.returns,ast.Name) or node.returns.id not in self.TYPE_SIZES:
                    raise CompileError(f"{node.name}(): укажите возвращаемый тип через -> byte/int16/uint16/q8_8/int32")
                params=[]
                for arg in node.args.args:
                    if not isinstance(arg.annotation,ast.Name) or arg.annotation.id not in self.TYPE_SIZES:
                        raise CompileError(f"{node.name}(): параметр '{arg.arg}' должен иметь явный тип")
                    params.append((arg.arg,arg.annotation.id))
                self.function_defs[node.name]=node
                main_body.append(None)  # preserve ordering only for diagnostics; omitted below
            elif not isinstance(node,ast.ClassDef):
                main_body.append(node)
        main_body=[n for n in main_body if n is not None]

        # Detect recursion before allocating globals so recursive frames are
        # excluded from the per-program variable allocator only when required.
        graph={fn:set() for fn in self.function_defs}
        for fn,node in self.function_defs.items():
            for item in ast.walk(node):
                if isinstance(item,ast.Call) and isinstance(item.func,ast.Name) and item.func.id in graph:
                    graph[fn].add(item.func.id)
        visiting=set(); visited=set(); has_cycle=False
        def visit(fn):
            nonlocal has_cycle
            if fn in visiting:
                has_cycle=True; return
            if fn in visited: return
            visiting.add(fn)
            for child in graph[fn]: visit(child)
            visiting.remove(fn); visited.add(fn)
        for fn in graph: visit(fn)
        self.uses_recursive_stack=has_cycle

        # Build a per-program RAM map. System/monitor regions are excluded;
        # math and PRNG workspaces are reserved only when this program uses them.
        calls=[n.func.id for n in ast.walk(self.tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)]
        has_numeric_print=any(n.func.id in ('print','println') and any(not (isinstance(a,ast.Constant) and isinstance(a.value,str)) for a in n.args) for n in ast.walk(self.tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name))
        has_math_call=any(x in calls for x in ('sin','cos','tan','sqrt','pow','radians','degrees'))
        has_runtime_arith=has_math_call or has_numeric_print or any(isinstance(n,ast.BinOp) and isinstance(n.op,(ast.Mult,ast.Div,ast.Mod)) for n in ast.walk(self.tree)) or any(x in calls for x in ('rand',))
        has_runtime_call=has_runtime_arith or has_numeric_print or bool(self.function_defs) or self.uses_heap
        has_prng=any(x in calls for x in ('rand','srand'))
        ranges=[(0x8000,0x9000),(0x902D,0x9A00),(0x9A46,0x9FFD)]
        reserved=[]
        if has_runtime_arith: reserved.append((0x9300,0x9355))
        if has_numeric_print: reserved.append((0x9355,0x936A))
        if has_prng: reserved.append((0x9370,0x9374))
        if self.uses_recursive_stack: reserved.append((0x8000,0x8A00))
        if self.uses_recursive_stack: reserved.append((0x93EE,0x93EF))
        if has_runtime_arith: reserved.append((0x93EF,0x93F0))
        if self.uses_indirect_array:
            reserved.append((0x93D0,0x93D8))
            reserved.append((self.ARRAY_STATUS,self.ARRAY_STATUS+1))
        if self.uses_heap:
            reserved.append((0x93B0,0x93D0))
            reserved.append((0x93D8,0x93ED))
        if self.uses_indirect_array or self.uses_heap:
            reserved.append((0x9A46,0x9A59))
        if has_runtime_call or self.uses_indirect_array or self.uses_heap: reserved.append((0x93F0,0x93F3))
        if has_numeric_print: reserved.append((0x93F3,0x93F9))
                # Subtract all per-program system reservations from the physical RAM map.
        for rs,re in sorted(reserved):
            next_ranges=[]
            for a,b in ranges:
                if re<=a or rs>=b:
                    next_ranges.append((a,b)); continue
                if a<rs: next_ranges.append((a,rs))
                if re<b: next_ranges.append((re,b))
            ranges=next_ranges
        self.ram_ranges=sorted(ranges)
        self.ram_allocator=RAMAllocator(self.ram_ranges)

        # Allocate the global program arena first. Function frames use a separate
        # RAM region only when the call graph is recursive; non-recursive programs
        # retain the compact v0.10 static ABI for binary-size compatibility.
        for n in main_body:
            if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):
                if n.targets[0].id not in self.vars: self.alloc(n.targets[0].id)
            elif isinstance(n,ast.AnnAssign) and isinstance(n.target,ast.Name):
                if isinstance(n.annotation,ast.Name) and n.annotation.id in self.struct_defs:
                    if n.value is not None: raise CompileError('инициализация структуры целиком пока не поддерживается; задайте поля отдельно')
                    self.struct_instance(n.target.id,n.annotation.id)
                    continue
                spec=self.array_spec(n.annotation)
                if spec: self.alloc_array(n.target.id, spec[0], spec[1])
                else: self.alloc(n.target.id, ast.unparse(n.annotation))

        if self.uses_indirect_array or self.uses_heap:
            # Two tiny self-modifying byte trampolines make true 16-bit indexed
            # access possible without changing the AVO-8 instruction set. They
            # are private to the currently running image and disappear from the
            # RAM map when the program does not use dynamic array indexing.
            self.indirect_helper_base = 0x9A46
            self.indirect_data_addr = 0x9A58

        global_vars=dict(self.vars); global_types=dict(self.var_types); global_sizes=dict(self.var_sizes); global_arrays=dict(self.array_lengths); global_next_var=self.next_var
        pointer_targets=set()
        for key,addr in global_vars.items():
            count=global_arrays.get(key,1); width=global_sizes.get(key,1)
            for off in range(count*width): pointer_targets.add(addr+off)
        self.pointer_targets=sorted(pointer_targets)

        # Function signatures are needed while compiling the main body, before
        # frame addresses are selected.
        for fn,node in self.function_defs.items():
            self.function_info[fn]={'return_type':node.returns.id, 'params':[(arg.arg,arg.annotation.id,None) for arg in node.args.args]}


        # Initialize only the per-program runtime state actually referenced.
        if has_prng:
            for off,value in enumerate((1,0,0,0)):
                lab=self.const_label(value); self.emit(f'LDA {lab}'); self.emit(f'STA {0x9370+off:04X}')
        if self.uses_recursive_stack:
            zero=self.const_label(0); self.emit(f'LDA {zero}'); self.emit(f'STA {self.STACK_STATUS:04X}')

        if self.uses_recursive_stack:
            # Determine which (function, depth) specializations are reachable
            # from the main body. One 256-byte frame is reserved per call depth.
            roots=set()
            for item in ast.walk(ast.Module(body=main_body, type_ignores=[])):
                if isinstance(item,ast.Call) and isinstance(item.func,ast.Name) and item.func.id in graph:
                    roots.add(item.func.id)
            reachable=set(); queue=[(fn,0) for fn in sorted(roots)]
            while queue:
                fn,depth=queue.pop(0)
                if (fn,depth) in reachable: continue
                reachable.add((fn,depth))
                if depth+1 < self.MAX_CALL_DEPTH:
                    for child in sorted(graph[fn]): queue.append((child,depth+1))

            # Preallocate each depth-specific frame header (parameters, return
            # value, and saved caller return address) before emitting any body.
            for fn,depth in sorted(reachable, key=lambda x:(x[1],x[0])):
                base=self.STACK_BASE + depth*self.STACK_FRAME_SIZE
                self.vars=dict(global_vars); self.var_types=dict(global_types); self.var_sizes=dict(global_sizes); self.array_lengths=dict(global_arrays)
                self.var_origin=base; self.next_var=base; self.frame_alloc_end=base+self.STACK_FRAME_SIZE
                node=self.function_defs[fn]
                info={'return_type':node.returns.id,'params':[], 'label':f'USER_FUNC_{fn.upper()}_D{depth}', 'epilogue':f'USER_FUNC_{fn.upper()}_END_D{depth}', 'depth':depth, 'frame_base':base}
                for arg in node.args.args:
                    ptype=arg.annotation.id; internal=f'__FN_{fn}_{arg.arg}_D{depth}'
                    addr=self.alloc(internal,ptype); info['params'].append((arg.arg,ptype,addr))
                    self.vars[arg.arg]=addr; self.var_types[arg.arg]=ptype; self.var_sizes[arg.arg]=self.TYPE_SIZES[ptype]
                info['return_addr']=self.alloc(f'__FN_{fn}_RETURN_D{depth}',info['return_type'])
                info['saved_return']=self.alloc(f'__FN_{fn}_SAVED_RET_D{depth}','int16')
                info['vars']=dict(self.vars); info['var_types']=dict(self.var_types); info['var_sizes']=dict(self.var_sizes); info['array_lengths']=dict(self.array_lengths); info['next_var']=self.next_var
                self.function_frames[(fn,depth)]=info
            self.frame_alloc_end=None
        else:
            # Allocate the original static ABI before main-code generation so
            # direct calls can resolve their parameter and return slots.
            self.vars=dict(global_vars); self.var_types=dict(global_types); self.var_sizes=dict(global_sizes); self.array_lengths=dict(global_arrays)
            self.var_origin=0x8000; self.next_var=global_next_var
            self.frame_alloc_end=None
            for fn,node in self.function_defs.items():
                info=self.function_info[fn]
                params=[]
                for arg in node.args.args:
                    ptype=arg.annotation.id; addr=self.alloc(f'__FN_{fn}_{arg.arg}',ptype); params.append((arg.arg,ptype,addr))
                info['params']=params
                info['return_addr']=self.alloc(f'__FN_{fn}_RETURN',info['return_type'])
                info['saved_return']=self.alloc(f'__FN_{fn}_SAVED_RET','int16')
                info['label']=f'USER_FUNC_{fn.upper()}'
                info['epilogue']=f'USER_FUNC_{fn.upper()}_END'

        # Each RUN owns its RAM only for the duration of this program. Clear
        # its global data slots on entry so a previous program cannot leak state.
        zero=self.const_label(0)
        for key,addr in global_vars.items():
            if key in global_arrays: continue
            width=global_sizes.get(key,1)
            for off in range(width):
                self.emit(f'LDA {zero}'); self.emit(f'STA {addr+off:04X}')

        if self.uses_indirect_array or self.uses_heap:
            if self.uses_indirect_array:
                zero_status = self.const_label(0)
                self.emit(f'LDA {zero_status}'); self.emit(f'STA {self.ARRAY_STATUS:04X}')
            if self.uses_heap:
                zero_heap_status = self.const_label(0)
                self.emit(f'LDA {zero_heap_status}'); self.emit('STA 93EC')
            self.emit_indirect_helper_setup()
        self.heap_init_anchor = len(self.lines) if self.uses_heap else None
        if self.zero_helper_needed:
            self.emit_zero_array_helper_setup()
        self.block(main_body)
        self.emit('JMP PROGRAM_END')
        self.label('PROGRAM_END'); self.emit_screen_cleanup(); self.emit(f'JMP {self.monitor_return:04X}')

        if self.uses_recursive_stack:
            frame_items=sorted(self.function_frames.items(), key=lambda item:(item[0][1],item[0][0]))
            for (fn,depth),info in frame_items:
                node=self.function_defs[fn]
                self.vars=dict(info['vars']); self.var_types=dict(info['var_types']); self.var_sizes=dict(info['var_sizes']); self.array_lengths=dict(info['array_lengths'])
                self.var_origin=info['frame_base']; self.next_var=info['next_var']; self.frame_alloc_end=info['frame_base']+self.STACK_FRAME_SIZE
                self.current_function=fn; self.current_depth=depth; self.current_frame_info=info
                self.label(info['label']); self.block(node.body)
                zero=self.alloc(self.newlabel('__FUNC_FALLTHROUGH_ZERO'),info['return_type'])
                self.emit_wide_value(ast.Constant(value=0),zero,info['return_type'])
                self.emit_copy_n(zero,info['return_addr'],self.TYPE_SIZES[info['return_type']])
                self.label(info['epilogue']); self.emit('JMP 93F0')
                info['vars']=dict(self.vars); info['var_types']=dict(self.var_types); info['var_sizes']=dict(self.var_sizes); info['array_lengths']=dict(self.array_lengths)
                info['next_var']=self.next_var
                self.current_function=None; self.current_depth=None; self.current_frame_info=None
        else:
            # Original compact static ABI for acyclic call graphs.
            for fn,node in self.function_defs.items():
                info=self.function_info[fn]
                self.vars=dict(global_vars); self.var_types=dict(global_types); self.var_sizes=dict(global_sizes); self.array_lengths=dict(global_arrays)
                for pname,ptype,paddr in info['params']:
                    self.vars[pname]=paddr; self.var_types[pname]=ptype; self.var_sizes[pname]=self.TYPE_SIZES[ptype]
                self.current_function=fn; self.current_depth=None; self.current_frame_info=None
                self.label(info['label']); self.block(node.body)
                zero=self.alloc(self.newlabel('__FUNC_FALLTHROUGH_ZERO'),info['return_type'])
                self.emit_wide_value(ast.Constant(value=0),zero,info['return_type'])
                self.emit_copy_n(zero,info['return_addr'],self.TYPE_SIZES[info['return_type']])
                self.label(info['epilogue']); self.emit('JMP 93F0')
                info['vars']=dict(self.vars); info['var_types']=dict(self.var_types); info['var_sizes']=dict(self.var_sizes); info['array_lengths']=dict(self.array_lengths)
                self.current_function=None

        self.vars=global_vars; self.var_types=global_types; self.var_sizes=global_sizes; self.array_lengths=global_arrays
        self.var_origin=0x8000; self.frame_alloc_end=None
        if self.zero_helper_needed:
            self.emit_zero_array_helper_body()
        if self.uses_heap:
            # Select the largest remaining contiguous interval only after every
            # static variable, function slot and compiler temporary is allocated.
            self.heap_start, self.heap_size = self.ram_allocator.alloc_largest('dynamic_heap', minimum=3)
            heap_end = self.heap_start + self.heap_size
            init_lines=[]
            saved_lines=self.lines
            self.lines=init_lines
            for value, address in (
                (self.heap_start & 0xFF, 0x93B0),
                ((self.heap_start >> 8) & 0xFF, 0x93B1),
                (heap_end & 0xFF, 0x93B2),
                ((heap_end >> 8) & 0xFF, 0x93B3),
                (self.heap_size & 0xFF, 0x93B4),
                ((self.heap_size >> 8) & 0xFF, 0x93B5),
            ):
                value_label=self.const_label(value)
                self.emit(f'LDA {value_label}'); self.emit(f'STA {address:04X}')
            self.emit_heap_runtime_call('AVO_HEAP_INIT','HEAP_INIT')
            self.lines=saved_lines
            self.lines[self.heap_init_anchor:self.heap_init_anchor]=init_lines
        for lab,val in self.constants: self.label(lab); self.lines.append(f'    DB {val:02X}')
        return self.lines

def parse_program(path):
    src=path.read_text(encoding='utf-8')
    m=re.search(r'^\s*PROGNAME\s*=\s*[\"\']([A-Za-z0-9_-]{1,16})[\"\']\s*$',src,re.M)
    if not m: raise CompileError(f'{path}: отсутствует PROGNAME = "NAME" (1..16 символов)')
    name=m.group(1).upper()
    # Header is compiler metadata, not executable Python.
    src=re.sub(r'^\s*PROGNAME\s*=.*$', '', src, count=1, flags=re.M)
    try: tree=ast.parse(src,filename=str(path))
    except SyntaxError as e: raise CompileError(f'{path}:{e.lineno}: {e.msg}')
    return name,tree

def read_hex(path):
    mem={}
    for line in path.read_text().splitlines():
        if not line.startswith(':'): continue
        b=bytes.fromhex(line[1:]); n=b[0]; addr=(b[1]<<8)|b[2]; typ=b[3]
        if typ==0:
            for i,v in enumerate(b[4:4+n]):
                a=addr+i
                if a in mem and mem[a]!=v: raise CompileError(f'конфликт HEX по адресу {a:04X}')
                mem[a]=v
    return mem

def write_hex(mem,path):
    out=[]; keys=sorted(mem); i=0
    while i<len(keys):
        start=keys[i]; chunk=[mem[start]]; i+=1
        while i<len(keys) and keys[i]==start+len(chunk) and len(chunk)<16: chunk.append(mem[keys[i]]); i+=1
        rec=bytes([len(chunk),start>>8,start&255,0,*chunk]); chk=(-sum(rec))&255
        out.append(':'+ (rec+bytes([chk])).hex().upper())
    out.append(':00000001FF'); path.write_text('\n'.join(out)+'\n')

def main():
    ap=argparse.ArgumentParser(description='AVO Lang v0.13 compiler with per-program RAM, checked 16-bit dynamic arrays, bounded recursion and math runtime')
    ap.add_argument('--progfile',nargs='+',required=True,help='one or more .prog files (maximum four)')
    ap.add_argument('--monitor-asm',default=str(DEFAULT_MONITOR_ASM),help='Monitor Plus assembly source')
    ap.add_argument('-o','--output',default='build/firmware.hex')
    ap.add_argument('--asm-dir',default='build/asm')
    args=ap.parse_args()

    monitor_asm=Path(args.monitor_asm).resolve()
    if not monitor_asm.exists(): ap.error(f'не найден исходник монитора: {monitor_asm}')
    base_monitor_source=monitor_asm.read_text(encoding='ascii')
    _, base_monitor_labels, _, _, _ = asm_source(base_monitor_source,'rom',0x0000,0x9000)
    monitor_return=base_monitor_labels['MAIN']
    out=Path(args.output).resolve(); out.parent.mkdir(parents=True,exist_ok=True)
    asm_dir=Path(args.asm_dir).resolve(); asm_dir.mkdir(parents=True,exist_ok=True)

    # Parse program headers early. Monitor command-handler size depends on the
    # number and lengths of program names, so the shared heap runtime is placed
    # only after the actual monitor ROM footprint is known.
    parsed_programs=[]
    seen_program_names=set()
    for idx, program_path in enumerate(args.progfile):
        if idx>=4: raise CompileError('в одной прошивке поддерживается максимум 4 программы')
        path=Path(program_path).resolve()
        name,tree=parse_program(path)
        if name in seen_program_names: raise CompileError(f'повторяется PROGNAME={name}')
        if not re.fullmatch(r'[A-Z0-9_-]{1,16}',name):
            raise CompileError(f'{name}: имя программы должно содержать 1..16 символов A-Z, 0-9, _ или -')
        seen_program_names.add(name)
        parsed_programs.append((path,name,tree))

    # Assemble the shared math runtime first; it is the unchanged v0.12/v0.13
    # baseline and provides the constants used by the optional heap runtime.
    math_runtime_source=build_runtime_source()
    math_runtime_mem, math_runtime_labels, _, _, _ = asm_source(math_runtime_source, 'rom', 0x5000, 0x9300)
    math_runtime_relocs=[
        ('AVO_TRIG_MUL_RET_LO','AVO_TRIG_MUL_CONT',0),
        ('AVO_TRIG_MUL_RET_HI','AVO_TRIG_MUL_CONT',1),
        ('AVO_TRIG_DIV_RET_LO','AVO_TRIG_DIV_CONT',0),
        ('AVO_TRIG_DIV_RET_HI','AVO_TRIG_DIV_CONT',1),
        ('AVO_SQRT_SEED_RET_LO','AVO_SQRT_SEED_CONT',0),
        ('AVO_SQRT_SEED_RET_HI','AVO_SQRT_SEED_CONT',1),
        ('AVO_SQRT_DIV_RET_LO','AVO_SQRT_DIV_CONT',0),
        ('AVO_SQRT_DIV_RET_HI','AVO_SQRT_DIV_CONT',1),
        ('AVO_SQRT_HALF_RET_LO','AVO_SQRT_HALF_CONT',0),
        ('AVO_SQRT_HALF_RET_HI','AVO_SQRT_HALF_CONT',1),
        ('AVO_PRINT32_STORE_RET_LO','AVO_PRINT32_STORE_CONT',0),
        ('AVO_PRINT32_STORE_RET_HI','AVO_PRINT32_STORE_CONT',1),
        ('AVO_PRINT32_READ_RET_LO','AVO_PRINT32_READ_CONT',0),
        ('AVO_PRINT32_READ_RET_HI','AVO_PRINT32_READ_CONT',1),
    ]
    for reloc,target,high in math_runtime_relocs:
        math_runtime_mem[math_runtime_labels[reloc]]=(math_runtime_labels[target]>>(8 if high else 0))&0xFF

    needs_heap=any(
        isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in ('alloc','free')
        for _,_,tree in parsed_programs for node in ast.walk(tree)
    )
    heap_orgs=None
    heap_relocs=[]
    heap_runtime_source=''
    if needs_heap:
        # A shape-only DIR/RUN monitor is byte-for-byte identical in size to
        # the final one: catalog values are fixed-width, while names/count are
        # the only inputs which affect code/data offsets.
        shape_catalog=[{'name':name,'rom':0x3000+i*0x0100,'size':0x0100,
                        'entry':0x3000+i*0x0100,'source':path.name}
                       for i,(path,name,_) in enumerate(parsed_programs)]
        monitor_shape_source=build_monitor_source(base_monitor_source,shape_catalog)
        monitor_shape_mem,_,_,_,_=asm_source(monitor_shape_source,'rom',0x0000,0x9000)
        monitor_math_conflicts=[a for a in set(monitor_shape_mem)&set(math_runtime_mem)
                                if monitor_shape_mem[a]!=math_runtime_mem[a]]
        if monitor_math_conflicts:
            first=min(monitor_math_conflicts)
            raise CompileError(f'Monitor Plus DIR/RUN overlaps the existing ROM runtime at {first:04X}; reduce the number/length of linked program names')

        # Measure the allocator's independently relocatable code groups.
        probe_lines=heap_runtime.build_heap_runtime_lines()
        flat_lines=['ORG 8000','K_ZERO: DB 00','K_ONE: DB 01','K_FF: DB FF','K_SIGN_BIT: DB 80']
        flat_lines += [line for line in probe_lines if not line.strip().upper().startswith('ORG ')]
        probe_mem,probe_labels,_,_,_=asm_source('\n'.join(flat_lines)+'\n','ram',0x8000,0x9300)
        heap_group_sizes={
            'core': probe_labels['AVO_HEAP_COALESCE']-probe_labels['AVO_HEAP_READ'],
            'coalesce': probe_labels['AVO_HEAP_COALESCE_NEXT_ADD_CONT']-probe_labels['AVO_HEAP_COALESCE'],
            'coalesce_tail': probe_labels['AVO_HEAP_COALESCE_FINISH']-probe_labels['AVO_HEAP_COALESCE_NEXT_ADD_CONT'],
            'coalesce_end': probe_labels['AVO_HEAP_FREE']-probe_labels['AVO_HEAP_COALESCE_FINISH'],
            'free': probe_labels['AVO_HEAP_FREE_FOUND']-probe_labels['AVO_HEAP_FREE'],
            'free_tail': probe_labels['AVO_HEAP_FREE_MARK_FREE_CONT']-probe_labels['AVO_HEAP_FREE_FOUND'],
            'free_mark_cont': probe_labels['AVO_HEAP_FREE_RETURN']-probe_labels['AVO_HEAP_FREE_MARK_FREE_CONT'],
            'free_return_tail': probe_labels['AVO_HEAP_CHECK_PTR']-probe_labels['AVO_HEAP_FREE_RETURN'],
            'check': probe_labels['AVO_HEAP_CHECK_PTR_LOWER_PHASE']-probe_labels['AVO_HEAP_CHECK_PTR'],
            'check_tail': probe_labels['AVO_HEAP_WRITE_PTR']-probe_labels['AVO_HEAP_CHECK_PTR_LOWER_PHASE'],
            'ptr_write': max(probe_mem)+1-probe_labels['AVO_HEAP_WRITE_PTR'],
        }

        # Find contiguous ROM holes not occupied by the monitor, existing
        # runtime, reset vector or the 3000-4FFF user-program window. Place
        # largest groups into best-fit holes to preserve the remaining ROM.        occupied=set(monitor_shape_mem)|set(math_runtime_mem)|set(range(0x3000,0x5000))|{0,1,2}
        free_intervals=[]
        a=3
        while a<0x8000:
            if a in occupied:
                a+=1; continue
            b=a
            while b<0x8000 and b not in occupied:
                b+=1
            free_intervals.append((a,b))
            a=b
        heap_orgs={}
        for group,size in sorted(heap_group_sizes.items(),key=lambda item:item[1],reverse=True):
            candidates=[(end-start,start,end,index) for index,(start,end) in enumerate(free_intervals)
                        if end-start>=size]
            if not candidates:
                details=', '.join(f'{name}={length}' for name,length in heap_group_sizes.items())
                raise CompileError(f'не удалось разместить heap runtime в свободных ROM-интервалах ({details}); требуется больше непрерывного ROM')
            _,start,end,index=min(candidates)
            heap_orgs[group]=start
            replacement=[]
            if start>free_intervals[index][0]: replacement.append((free_intervals[index][0],start))
            if start+size<end: replacement.append((start+size,end))
            free_intervals[index:index+1]=replacement
        heap_runtime_lines=heap_runtime.build_heap_runtime_lines(heap_orgs)
        heap_runtime_source='\n'+'\n'.join(heap_runtime_lines)+'\n'
        heap_relocs=heap_runtime.HEAP_RUNTIME_RELOCS[:]

    runtime_source=math_runtime_source+heap_runtime_source
    runtime_mem,runtime_labels,_,_,runtime_listing=asm_source(runtime_source,'rom',0x5000,0x9300)
    runtime_relocs=math_runtime_relocs+heap_relocs
    for reloc, target, high in runtime_relocs:
        runtime_mem[runtime_labels[reloc]]=(runtime_labels[target] >> (8 if high else 0)) & 0xFF
    rt_asm_path=asm_dir/'shared_runtime_v013.asm'
    rt_hex_path=asm_dir/'shared_runtime_v013.hex'
    rt_lst_path=asm_dir/'shared_runtime_v013.lst'
    rt_asm_path.write_text(runtime_source, encoding='ascii')
    rt_hex_path.write_text(intel_hex(runtime_mem), encoding='ascii')
    rt_lst_path.write_text('\n'.join(runtime_listing)+'\n', encoding='utf-8')

    map_rows=[]; program_catalog=[]; program_images=[]
    rom_cursor=0x3000
    for idx,(path,name,tree) in enumerate(parsed_programs):
        storage=rom_cursor
        origin=storage
        var_origin=0x8000
        backend=Backend(tree,name,origin,var_origin,runtime_labels,monitor_return)
        body=backend.compile()
        asm=[f'; AVO Lang program {name} - executes directly from ROM',f'ORG {origin:04X}',f'PROGRAM_{name}:']+body
        asm_path=asm_dir/f'{name.lower()}.asm'; asm_path.write_text('\n'.join(asm)+'\n')
        hex_path=asm_dir/f'{name.lower()}.hex'; lst_path=asm_dir/f'{name.lower()}.lst'
        try:
            pmem, labels, variables, initials, listing = asm_source('\n'.join(asm)+'\n', 'rom', origin, var_origin)
        except Exception as e:
            raise CompileError(f'ошибка ассемблера для {name}: {e}')
        for lo_label, hi_label, cont_label in backend.relocations:
            cont_addr=labels[cont_label.upper()]
            pmem[labels[lo_label.upper()]]=cont_addr & 0xFF
            pmem[labels[hi_label.upper()]]=(cont_addr >> 8) & 0xFF
        if not pmem: raise CompileError(f'{name}: пустая программа')
        low, high = min(pmem), max(pmem)
        if low < storage or high > 0x4FFF:
            raise CompileError(f'{name}: код {low:04X}-{high:04X} не помещается в ROM 3000-4FFF')
        size=high-low+1
        hex_path.write_text(intel_hex(pmem), encoding='ascii')
        lst_path.write_text('\n'.join(listing)+'\n', encoding='utf-8')
        if storage+size > 0x5000:
            raise CompileError(f'не хватает ROM 3000-4FFF для программ (переполнение на {name})')
        program_catalog.append({'name':name,'rom':storage,'size':size,'entry':origin,'source':path.name})
        program_images.append((storage,origin,size,pmem))
        rom_cursor += size
        stack_reserved=0x0A00 if backend.uses_recursive_stack else 0
        ram_used_total=backend.ram_allocator.used_bytes+stack_reserved
        ram_free_total=backend.ram_allocator.free_bytes
        ram_system_reserved=0x2000-ram_used_total-ram_free_total
        heap_desc = (f'heap_start=0x{backend.heap_start:04X} heap_size=0x{backend.heap_size:04X} heap_end=0x{backend.heap_start + backend.heap_size:04X}'
                     if backend.uses_heap and backend.heap_size else
                     ('heap=EMPTY' if backend.uses_heap else 'heap=OFF'))
        map_rows.append(f'{name:16s} entry=0x{origin:04X} rom=0x{storage:04X} size=0x{size:04X} vars=RAM-DYNAMIC ram_used={ram_used_total:04X} ram_free={ram_free_total:04X} ram_system_reserved={ram_system_reserved:04X} stack_reserved={stack_reserved:04X} {heap_desc} ram_blocks={backend.ram_allocator.used_ranges()} source={path.name}')

    # Generate an integrated monitor catalog from the actual linked program map.
    monitor_source=build_monitor_source(base_monitor_source,program_catalog)
    monitor_mem, monitor_labels, monitor_vars, monitor_initials, monitor_listing = asm_source(monitor_source,'rom',0x0000,0x9000)
    if needs_heap and set(monitor_mem) != set(monitor_shape_mem):
        raise CompileError('внутренняя ошибка: фактическая карта ROM монитора отличается от предварительно рассчитанной')
    # RUN now jumps directly to the selected ROM entry; no copy trampoline relocations are needed.
    mon_asm=asm_dir/'monitor_plus_dir_run.asm'
    mon_hex=asm_dir/'monitor_plus_dir_run.hex'
    mon_lst=asm_dir/'monitor_plus_dir_run.lst'
    mon_asm.write_text(monitor_source,encoding='ascii')
    mon_hex.write_text(intel_hex(monitor_mem),encoding='ascii')
    mon_lst.write_text('\n'.join(monitor_listing)+'\n',encoding='utf-8')

    # Merge all ROM regions, rejecting accidental overlaps.
    mem={}
    def merge_region(region,label):
        for address,value in region.items():
            if address in mem and mem[address]!=value:
                raise CompileError(f'{label}: конфликт ROM по адресу {address:04X}')
            mem[address]=value
    merge_region(monitor_mem,'Monitor Plus DIR/RUN')
    merge_region(runtime_mem,'математическая библиотека')
    for storage,origin,size,pmem in program_images:
        for off in range(size):
            address=storage+off
            value=pmem.get(origin+off,0)
            if address in mem and mem[address]!=value:
                raise CompileError(f'образ программы конфликтует с ROM по адресу {address:04X}')
            mem[address]=value
    write_hex(mem,out)

    map_text=(
        'AVO Lang program map\n'
        'Addresses and sizes are hexadecimal. Programs are available to Monitor Plus DIR/RUN.\n'
        'Programs execute directly from ROM. RAM addresses are assigned per image at build time and reused by the next RUN.\n'
        'RAM is allocated per program; optional heap is reserved only for programs that call alloc/free. The compact heap uses the largest remaining contiguous free interval; heap_start/heap_size are recorded per program. Monitor/UART areas are always protected; runtime workspaces are conditional.\n\n'
        +'\n'.join(map_rows)+'\n'
    )
    (out.parent/'programs.map').write_text(map_text,encoding='utf-8')
    load_text=(
        '# Flash build/firmware.hex, connect to Monitor Plus, then use these commands.\n'
        'DIR\n'
        + ''.join(f'RUN {p["name"]}\n' for p in program_catalog)
    )
    (out.parent/'load_commands.txt').write_text(load_text,encoding='ascii')
    print(f'OK: {len(args.progfile)} program(s) linked with Monitor Plus DIR/RUN')
    print(f'HEX: {out}')
    print(f'MONITOR: {mon_hex}')
    print(f'MAP: {out.parent/"programs.map"}')
    print('COMMANDS: DIR; RUN <PROGNAME> (direct ROM execution)')
    print('MATH: algorithmic Q8.8 multiply/divide, table-free sin/cos, sqrt, pow, radians/degrees')
    if needs_heap: print('HEAP: first-fit alloc/free; runtime ROM sections ' + ', '.join(f'{k}=0x{v:04X}' for k,v in heap_orgs.items()) + '; per-program RAM arenas are listed in MAP')
    print('LANG: typed functions/recursion (10 frames); structs; checked 16-bit dynamic arrays; first-fit heap alloc/free with checked heap pointers; bounded uint16 pointers; bitwise/shift ops; text UI; rand()/srand(); ANSI terminal controls')
    print('INT32: signed 32-bit +, -, *, /, %, unary -, abs, comparisons, arrays, read32/write32; decimal print/println')
    for row in map_rows: print(row)

if __name__=='__main__':
    try: main()
    except CompileError as e: print(f'AVO error: {e}',file=sys.stderr); sys.exit(2)