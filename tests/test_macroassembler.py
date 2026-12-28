import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location('avo_assembler', ROOT / 'mycpu_assembler.py')
asm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(asm)
from emu import CPU


class ControlBlockTests(unittest.TestCase):
    def test_if_else_expands_to_native_branches(self):
        source = '''ORG 0000
IFZ
INC
ELSE
DEC
ENDIF
NOP
'''
        expanded = asm.preprocess_control_blocks(source)
        self.assertIn('JZ __MACRO_IF_TRUE_', expanded)
        self.assertIn('JMP __MACRO_IF_FALSE_', expanded)
        self.assertIn('JMP __MACRO_IF_END_', expanded)
        image, labels, *_ = asm.assemble(source, 'rom', 0)
        self.assertEqual(image[0], 0xE1)  # JZ
        self.assertIn('__MACRO_IF_TRUE_0001', labels)
        self.assertIn('__MACRO_IF_FALSE_0002', labels)

    def test_if_without_else(self):
        source = 'ORG 0000\nIFN\nINC\nENDIF\nNOP\n'
        image, labels, *_ = asm.assemble(source, 'rom', 0)
        self.assertEqual(image[0], 0xE4)  # JN
        self.assertIn('__MACRO_IF_FALSE_0002', labels)

    def test_nested_blocks(self):
        source = '''ORG 0000
IFZ
  IFN
    INC
  ELSE
    DEC
  ENDIF
ELSE
  NOP
ENDIF
'''
        image, labels, *_ = asm.assemble(source, 'rom', 0)
        self.assertTrue(image)
        self.assertGreaterEqual(len(labels), 6)

    def test_while_expands_and_closes(self):
        source = '''ORG 0000
WHILEZ
  INC
  SUB
ENDW
NOP
'''
        expanded = asm.preprocess_control_blocks(source)
        self.assertIn('JZ __MACRO_WHILE_BODY_', expanded)
        image, labels, *_ = asm.assemble(source, 'rom', 0)
        self.assertIn('__MACRO_WHILE_BODY_0001', labels)
        self.assertIn('__MACRO_WHILE_END_0002', labels)

    def test_if_else_executes_only_selected_branch(self):
        source = '''ORG 3000
CLR
IFZ
  INC
ELSE
  DEC
ENDIF
DONE:
NOP
'''
        image, labels, *_ = asm.assemble(source, 'rom', 0)
        cpu = CPU(image)
        self.assertEqual(cpu.run(0x3000, stop=labels['DONE'], max_steps=100), 'STOP')
        self.assertEqual(cpu.a, 1)

    def test_ifn_executes_negative_branch(self):
        source = """ORG 3000
LDA NEGATIVE_VALUE
PASSA
IFN
  INC
ELSE
  DEC
ENDIF
DONE:
NOP
ORG 3100
NEGATIVE_VALUE:
DB FE
"""
        image, labels, *_ = asm.assemble(source, 'rom', 0)
        cpu = CPU(image)
        self.assertEqual(cpu.run(0x3000, stop=labels['DONE'], max_steps=100), 'STOP')
        self.assertEqual(cpu.a, 0xFF)

    def test_whilen_rechecks_flags_at_end_of_each_iteration(self):
        source = '''ORG 3000
LDA NEGATIVE_VALUE
PASSA
WHILEN
  INC
ENDW
DONE:
NOP
ORG 3100
NEGATIVE_VALUE:
DB FE
'''
        image, labels, *_ = asm.assemble(source, 'rom', 0)
        cpu = CPU(image)
        self.assertEqual(cpu.run(0x3000, stop=labels['DONE'], max_steps=100), 'STOP')
        self.assertEqual(cpu.a, 0)
        self.assertFalse(cpu.n)

    def test_whilez_executes_until_zero_flag_clears(self):
        source = """ORG 3000
CLR
PASSA
WHILEZ
  INC
ENDW
DONE:
NOP
"""
        image, labels, *_ = asm.assemble(source, 'rom', 0)
        cpu = CPU(image)
        self.assertEqual(cpu.run(0x3000, stop=labels['DONE'], max_steps=100), 'STOP')
        self.assertEqual(cpu.a, 1)
        self.assertFalse(cpu.z)

    def test_mismatched_blocks_are_errors(self):
        for source in ('ORG 0000\nELSE\n', 'ORG 0000\nIFZ\nNOP\n', 'ORG 0000\nWHILEZ\nNOP\n'):
            with self.assertRaises(ValueError):
                asm.preprocess_control_blocks(source)

    def test_duplicate_else_is_error(self):
        with self.assertRaisesRegex(ValueError, 'duplicate ELSE'):
            asm.preprocess_control_blocks('ORG 0000\nIFZ\nELSE\nELSE\nENDIF\n')

    def test_for_inclusive_range_executes_expected_number_of_times(self):
        source = """ORG 3000
VAR I = 00
VAR COUNT = 00
FOR I, 02, 04
  LDA COUNT
  INC
  STA COUNT
ENDFOR
DONE:
NOP
"""
        image, labels, variables, *_ = asm.assemble(source, 'rom', 0)
        cpu = CPU(image)
        self.assertEqual(cpu.run(0x3000, stop=labels['DONE'], max_steps=500), 'STOP')
        self.assertEqual(cpu.m[variables['I']], 0x04)
        self.assertEqual(cpu.m[variables['COUNT']], 3)

    def test_for_single_value_runs_once(self):
        source = """ORG 3000
VAR I = 00
VAR COUNT = 00
FOR I, 7F, 7F
  LDA COUNT
  INC
  STA COUNT
ENDFOR
DONE:
NOP
"""
        image, labels, variables, *_ = asm.assemble(source, 'rom', 0)
        cpu = CPU(image)
        self.assertEqual(cpu.run(0x3000, stop=labels['DONE'], max_steps=300), 'STOP')
        self.assertEqual(cpu.m[variables['I']], 0x7F)
        self.assertEqual(cpu.m[variables['COUNT']], 1)

    def test_nested_for_loops(self):
        source = """ORG 3000
VAR I = 00
VAR J = 00
VAR COUNT = 00
FOR I, 01, 02
  FOR J, 03, 04
    LDA COUNT
    INC
    STA COUNT
  ENDFOR
ENDFOR
DONE:
NOP
"""
        image, labels, variables, *_ = asm.assemble(source, 'rom', 0)
        cpu = CPU(image)
        self.assertEqual(cpu.run(0x3000, stop=labels['DONE'], max_steps=2000), 'STOP')
        self.assertEqual(cpu.m[variables['I']], 2)
        self.assertEqual(cpu.m[variables['J']], 4)
        self.assertEqual(cpu.m[variables['COUNT']], 4)

    def test_for_rejects_descending_and_invalid_ranges(self):
        for bounds in ('05, 04', '100, FF', '00, -1', 'GG, FF'):
            source = f'ORG 3000\nVAR I\nFOR I, {bounds}\nNOP\nENDFOR\n'
            with self.assertRaises(ValueError):
                asm.preprocess_control_blocks(source)

    def test_for_requires_matching_endfor(self):
        with self.assertRaisesRegex(ValueError, 'unclosed FOR'):
            asm.preprocess_control_blocks('ORG 3000\nVAR I\nFOR I, 00, 01\nNOP\n')
        with self.assertRaisesRegex(ValueError, 'ENDFOR without matching FOR'):
            asm.preprocess_control_blocks('ORG 3000\nENDFOR\n')


if __name__ == '__main__':
    unittest.main()