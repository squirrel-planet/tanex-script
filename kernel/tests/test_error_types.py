import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from compile.ast_io import parse_compiled
from compile.main import compile_source
from errors import error
from runtime.interpreter import interpreter
from runtime.values import runtime_error

# 引导库中 error 的全部细分类型
sub_error_types = [
    'type_error',
    'name_error',
    'import_error',
    'index_error',
    'arg_error',
    'value_error',
    'arith_error',
    'control_error',
    'io_error'
]

def _make_interp():
    interp = interpreter()
    interp.init_core()
    interp.load_bootstrap()
    return interp

def test_sub_error_types_inherit_error():
    interp = _make_interp()
    error_type = interp._resolve_global('error')
    for name in sub_error_types:
        typ = interp._resolve_global(name)
        assert typ is not None, name
        assert interp._get_inherit(typ) is error_type, name

def test_sub_error_types_keep_throw_and_initialize():
    interp = _make_interp()
    for name in sub_error_types:
        typ = interp._resolve_global(name)
        assert interp._find_in_chain(typ, 'initialize') is not None, name
        assert interp._find_in_chain(typ, 'throw') is not None, name

def test_user_thrown_subtype_keeps_identity(run_tsuc):
    source = '{ type_error{"boom"}.throw(); } | *e : { standard_output << (type_of(e) == type_error); };'
    assert run_tsuc(source) == 'true'

def test_subtype_keeps_what(run_tsuc):
    source = '{ index_error{"越界"}.throw(); } | *e : { standard_output << e.what; };'
    assert run_tsuc(source) == '越界'

def test_index_error_from_list_slot(run_tsuc):
    source = '{ * x = [1, 2][5]; } | *e : { standard_output << (type_of(e) == index_error); } : { standard_output << false; };'
    assert run_tsuc(source) == 'true'

def test_name_error_from_undefined_name(run_tsuc):
    source = '{ * x = no_such_name; } | *e : { standard_output << (type_of(e) == name_error); } : { standard_output << false; };'
    assert run_tsuc(source) == 'true'

def test_type_error_from_bad_operand(run_tsuc):
    source = '{ * x = "abc" - 1; } | *e : { standard_output << (type_of(e) == type_error); } : { standard_output << false; };'
    assert run_tsuc(source) == 'true'

def test_zero_division_error_from_integer_divide(run_tsuc):
    source = '{ * x = 1 \\ 0; } | *e : { standard_output << (type_of(e) == zero_division_error); } : { standard_output << false; };'
    assert run_tsuc(source) == 'true'

def test_zero_division_error_from_modulo(run_tsuc):
    source = '{ * x = 1 % 0; } | *e : { standard_output << (type_of(e) == zero_division_error); } : { standard_output << false; };'
    assert run_tsuc(source) == 'true'

def test_arith_error_from_negative_exponent(run_tsuc):
    source = '{ * x = 2 ^ -1; } | *e : { standard_output << (type_of(e) == arith_error); } : { standard_output << false; };'
    assert run_tsuc(source) == 'true'

def test_attribute_error_from_missing_member(run_tsuc):
    source = '*** t = type_type{}; * o = t{}; { * v = o.nope; } | *e : { standard_output << (type_of(e) == attribute_error); } : { standard_output << false; };'
    assert run_tsuc(source) == 'true'

def test_key_error_is_user_throwable(run_tsuc):
    source = '{ key_error{"缺键"}.throw(); } | *e : { standard_output << (type_of(e) == key_error); standard_output << e.what; };'
    assert run_tsuc(source) == 'true缺键'

def test_subtype_matches_error_by_inheritance(run_tsuc):
    source = '{ * x = 1 \\ 0; } | *e : { standard_output << (type_of(e) == error); standard_output << (type_of(e) == arith_error); };'
    assert run_tsuc(source) == 'truefalse'

def test_import_error_from_missing_library(run_tsuc):
    source = '{ -> "no_such_library_xyz"; } | *e : { standard_output << (type_of(e) == import_error); } : { standard_output << false; };'
    assert run_tsuc(source) == 'true'

def test_uncaught_throw_becomes_typed_runtime_error():
    interp = _make_interp()
    compiled = compile_source("type_error{'boom'}.throw();", '<test>')
    with pytest.raises(runtime_error) as info:
        interp.run_compiled(compiled, '<test>')
    assert info.value.type == 'type_error'
    assert info.value.message == 'boom'

def test_uncaught_raw_value_has_no_type():
    interp = _make_interp()
    compiled = compile_source("<- 'raw';", '<test>')
    with pytest.raises(runtime_error) as info:
        interp.run_compiled(compiled, '<test>')
    assert info.value.type is None
    assert info.value.message == 'raw'

def test_runtime_error_type_defaults_to_none():
    assert runtime_error('x').type is None

def test_runtime_error_carries_type():
    assert runtime_error('x', type = 'name_error').type == 'name_error'

def test_error_title_shows_type(capsys):
    err = runtime_error('变量未定义: x', file = 'demo.tsuc', line = 1, col = 1, type = 'name_error')
    error(err, just_print = True)
    out = capsys.readouterr().out
    assert '运行时错误（name_error）' in out

def test_error_title_without_type(capsys):
    error(runtime_error('未分类错误'), just_print = True)
    out = capsys.readouterr().out
    assert '运行时错误' in out
    assert '（' not in out

def test_error_brief_title_shows_type(capsys):
    err = runtime_error('越界', type = 'index_error')
    error(err, just_print = True, brief = True)
    out = capsys.readouterr().out
    assert '运行时错误（index_error）' in out

def test_keyboard_interrupt_is_catchable():
    interp = _make_interp()
    source = '{ * x = 1; } | *e : { standard_output << (type_of(e) == keyboard_interrupt); };'
    compiled = compile_source(source, '<test>')
    node = parse_compiled(compiled)['Tanex Script'][0]
    original = interp._eval_branch

    def fake_branch(branch, env):
        if branch is node['try']['left']:
            raise KeyboardInterrupt
        return original(branch, env)

    interp._eval_branch = fake_branch
    interp.eval_try(node, interp.global_scope)
    cell = interp.global_scope.find('e')
    assert cell is not None
    assert interp._type_name(cell.value.type) == 'keyboard_interrupt'
