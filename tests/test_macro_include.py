import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mycpu_assembler as asm
from emu import CPU


class UserMacroTests(unittest.TestCase):
    def test_parameter_macro_executes(self):
        source = '''ORG 3000
VAR COUNT = 00
MACRO INC_VAR, TARGET
    LDA \\TARGET
    INC
    STA \\TARGET
ENDM
INC_VAR COUNT
INC_VAR COUNT
DONE:
NOP
'''
        image, labels, variables, *_ = asm.assemble(source, 'rom', 0)
        cpu = CPU(image)
        self.assertEqual(cpu.run(0x3000, stop=labels['DONE'], max_steps=100), 'STOP')
        self.assertEqual(cpu.m[variables['COUNT']], 2)

    def test_local_labels_are_unique_per_invocation(self):
        source = '''ORG 3000
MACRO BRANCH, TARGET
    JMP %%LOCAL
%%LOCAL:
    JMP \\TARGET
ENDM
BRANCH DONE
BRANCH DONE
DONE:
NOP
'''
        image, labels, *_ = asm.assemble(source, 'rom', 0)
        self.assertIn('__M_BRANCH_00001_LOCAL', labels)
        self.assertIn('__M_BRANCH_00002_LOCAL', labels)
        self.assertNotEqual(labels['__M_BRANCH_00001_LOCAL'], labels['__M_BRANCH_00002_LOCAL'])

    def test_nested_macro_expansion(self):
        source = '''ORG 3000
MACRO INNER, VALUE
    LDA \\VALUE
ENDM
MACRO OUTER, VALUE
    INNER \\VALUE
ENDM
VAR X = 2A
OUTER X
DONE:
NOP
'''
        image, labels, variables, *_ = asm.assemble(source, 'rom', 0)
        cpu = CPU(image)
        self.assertEqual(cpu.run(0x3000, stop=labels['DONE'], max_steps=100), 'STOP')
        self.assertEqual(cpu.a, 0x2A)

    def test_braced_parameters_and_label_on_macro_call(self):
        source = """ORG 3000
VAR X = 00
MACRO STEP, TARGET
    LDA ${TARGET}
    INC
    STA ${TARGET}
ENDM
ENTRY: STEP X
DONE:
NOP
"""
        image, labels, variables, *_ = asm.assemble(source, 'rom', 0)
        self.assertIn('ENTRY', labels)
        cpu = CPU(image)
        self.assertEqual(cpu.run(labels['ENTRY'], stop=labels['DONE'], max_steps=100), 'STOP')
        self.assertEqual(cpu.m[variables['X']], 1)

    def test_macro_argument_count_is_checked(self):
        source = 'ORG 0000\nMACRO M, A, B\n NOP\nENDM\nM 01\n'
        with self.assertRaisesRegex(ValueError, 'expects 2 argument'):
            asm.assemble(source, 'rom', 0)

    def test_recursive_macro_is_rejected(self):
        source = 'ORG 0000\nMACRO M\n M\nENDM\nM\n'
        with self.assertRaisesRegex(ValueError, 'recursive macro'):
            asm.assemble(source, 'rom', 0)

    def test_duplicate_and_unclosed_macro_errors(self):
        with self.assertRaisesRegex(ValueError, 'duplicate MACRO'):
            asm.preprocess_macros('MACRO M\nNOP\nENDM\nMACRO M\nNOP\nENDM\n')
        with self.assertRaisesRegex(ValueError, 'unclosed MACRO'):
            asm.preprocess_macros('MACRO M\nNOP\n')


class IncludeTests(unittest.TestCase):
    def test_include_relative_to_source_file(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'lib.asm').write_text('MACRO INC_VALUE, TARGET\n LDA \\TARGET\n INC\n STA \\TARGET\nENDM\n', encoding='utf-8')
            main = root / 'main.asm'
            main.write_text('ORG 3000\nVAR X = 00\nINCLUDE "lib.asm"\nINC_VALUE X\nDONE:\nNOP\n', encoding='utf-8')
            source = main.read_text(encoding='utf-8')
            image, labels, variables, *_ = asm.assemble(source, 'rom', 0, source_path=main)
            cpu = CPU(image)
            self.assertEqual(cpu.run(0x3000, stop=labels['DONE'], max_steps=100), 'STOP')
            self.assertEqual(cpu.m[variables['X']], 1)

    def test_include_search_directory(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inc = root / 'inc'
            inc.mkdir()
            (inc / 'one.asm').write_text('NOP\n', encoding='utf-8')
            main = root / 'main.asm'
            source = 'ORG 3000\nINCLUDE "one.asm"\n'
            expanded = asm.expand_includes(source, source_path=main, include_dirs=[inc])
            self.assertIn('NOP', expanded)

    def test_include_cycle_and_missing_file_are_errors(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a, b = root / 'a.asm', root / 'b.asm'
            a.write_text('INCLUDE "b.asm"\n', encoding='utf-8')
            b.write_text('INCLUDE "a.asm"\n', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'cyclic INCLUDE'):
                asm.expand_includes(a.read_text(), source_path=a)
            with self.assertRaisesRegex(ValueError, 'INCLUDE file not found'):
                asm.expand_includes('INCLUDE "missing.asm"\n', source_path=a)

    def test_include_requires_source_path(self):
        with self.assertRaisesRegex(ValueError, 'requires a source file path'):
            asm.assemble('ORG 0000\nINCLUDE "x.asm"\n', 'rom', 0)


if __name__ == '__main__':
    unittest.main()