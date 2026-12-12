import sys

sys.path.insert(0, '..')

from compile.ast_io import parse_compiled
from compile.main import compile_source
from runtime.interpreter import interpreter
from runtime.repl import _format_value

# 与 runtime/repl.py repl_entry 相同的初始化序列
def _make_shell_interp():
    interp = interpreter()
    interp.init_core()
    interp.load_bootstrap()
    return interp

def _run_source(interp, source):
    ast = parse_compiled(
        compile_source(
            source,
            '<shell-mode-input>',
            exit_on_error = False
        ),
        '<shell-mode-input>'
    )
    statements = ast['Tanex Script']
    interp.annotations.update(ast.get('annotations', {}))
    return interp.run_statements(statements)[0]

def test_shell_display_string_uses_dump():
    interp = _make_shell_interp()
    result = _run_source(interp, '"abc";')
    text = _format_value(interp, result)
    assert text.startswith('<string')
    assert 'data = abc' in text

def test_shell_display_list_uses_dump():
    interp = _make_shell_interp()
    result = _run_source(interp, 'list{};')
    text = _format_value(interp, result)
    assert text.startswith('<list')
    assert 'size = 0' in text

def test_shell_display_integer_stays_scalar():
    interp = _make_shell_interp()
    result = _run_source(interp, '1 + 2;')
    assert _format_value(interp, result) == '3'

def test_shell_display_type_object_stays_label():
    interp = _make_shell_interp()
    cell = interp.global_scope.names.get('list')
    assert cell is not None
    text = _format_value(interp, cell.value)
    assert text.startswith('<type list')
