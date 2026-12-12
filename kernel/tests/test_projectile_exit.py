import contextlib
import io
import os
import subprocess
import sys
import pytest

core_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, core_dir)
main_path = os.path.join(core_dir, 'main.py')

from compile.main import compile_source
from runtime.interpreter import interpreter
from runtime.repl import _exec_source
from runtime.values import exit_signal

def _new_interp():
    interp = interpreter()
    interp.init_core()
    interp.load_bootstrap()
    return interp

def _run(interp, source):
    compiled = compile_source(source, '<test>')
    return interp.run_compiled(compiled, '<test>')

def _cli(args, input_text = None):
    env = os.environ.copy()
    env['PYTHONIOENCODING'] = 'utf-8'
    return subprocess.run(
        [sys.executable, main_path] + args,
        cwd = core_dir,
        input = input_text,
        capture_output = True,
        text = True,
        encoding = 'utf-8',
        env = env,
        timeout = 60
    )

def test_projectile_is_base_of_issue_and_exit():
    interp = _new_interp()
    projectile = interp._resolve_global('projectile')
    assert projectile is not None
    assert interp._find_method(projectile, 'throw') is not None
    issue = interp._resolve_global('issue')
    assert issue is not None
    assert interp._get_inherit(issue) is projectile
    assert interp._find_method(issue, 'throw') is not None
    for name in ('error', 'warning'):
        typ = interp._resolve_global(name)
        assert typ is not None
        assert interp._get_inherit(typ) is issue
        assert interp._find_method(typ, 'throw') is not None
    exit_type = interp._resolve_global('exit')
    assert exit_type is not None
    assert interp._get_inherit(exit_type) is projectile
    assert interp._find_method(exit_type, 'throw') is not None

def test_issue_defines_what_for_error_and_warning():
    interp = _new_interp()
    projectile = interp._resolve_global('projectile')
    assert interp._find_member_cell(interp.construct(projectile, []), 'what') is None
    issue = interp._resolve_global('issue')
    assert issue.members.get('initialize') is not None
    assert interp._find_member_cell(interp.construct(issue, [interp._build_string_from_py('note')]), 'what') is not None
    text = interp._build_string_from_py('boom')
    for name in ('error', 'warning'):
        typ = interp._resolve_global(name)
        assert 'what' not in typ.members
        assert typ.members['initialize'].value is issue.members['initialize'].value
        obj = interp.construct(typ, [text])
        assert interp._find_member_cell(obj, 'what') is not None

def test_exit_code_member_and_default():
    interp = _new_interp()
    exit_type = interp._resolve_global('exit')
    assert interp._find_member_cell(interp.construct(exit_type, [7]), 'exit_code').value == 7
    assert interp._find_member_cell(interp.construct(exit_type, []), 'exit_code').value == 0

def test_exit_signal_is_not_catchable():
    interp = _new_interp()
    source = 'a = 0; { <- exit{3}; } | *e : { a = 99; } : {}; a;'
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        with pytest.raises(exit_signal) as info:
            _run(interp, source)
    assert info.value.code == 3
    assert '错误' not in out.getvalue()

def test_exit_throw_method_and_function_scope():
    interp = _new_interp()
    with pytest.raises(exit_signal) as direct:
        _run(interp, 'e = exit{6}; e.throw();')
    assert direct.value.code == 6
    interp = _new_interp()
    with pytest.raises(exit_signal) as nested:
        _run(interp, 'f = [] => { <- exit{8}; }; f();')
    assert nested.value.code == 8

def test_exit_subtype_uses_its_exit_code():
    interp = _new_interp()
    source = 'my_exit = type_type{exit}; my_exit.initialize = [**self, [*c, integer, 0]] => { self.exit_code = c; }; <- my_exit{11};'
    with pytest.raises(exit_signal) as info:
        _run(interp, source)
    assert info.value.code == 11

def test_throw_still_accepts_any_value():
    interp = _new_interp()
    result, _ = _run(interp, '{ <- "raw"; } | *e : { $ e; } : { $ "no"; };')
    assert interp._display_string(result) == 'raw'
    interp = _new_interp()
    result, _ = _run(interp, '{ <- error{"boom"}; } | *e : { $ e.what; } : { $ "no"; };')
    assert interp._display_string(result) == 'boom'

def test_issue_throw_is_catchable():
    interp = _new_interp()
    result, _ = _run(interp, '{ issue{"note"}.throw(); } | *e : { $ e.what; } : { $ "no"; };')
    assert interp._display_string(result) == 'note'

def test_warning_throw_still_works():
    interp = _new_interp()
    result, _ = _run(interp, '{ warning{"w"}.throw(); } | *e : { $ e.what; } : { $ "no"; };')
    assert interp._display_string(result) == 'w'

def test_cli_exit_is_silent_and_uses_exit_code():
    result = _cli(['-t=<- exit{7};'])
    assert result.returncode == 7
    combined = result.stdout + result.stderr
    assert '错误' not in combined
    assert '警告' not in combined
    zero = _cli(['-t=<- exit{};'])
    assert zero.returncode == 0

def test_repl_exec_source_returns_exit_code():
    interp = _new_interp()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = _exec_source(interp, '<- exit{5};')
    assert code == 5
    assert '错误' not in out.getvalue()

def test_repl_exit_ends_loop_and_sets_process_code():
    result = _cli(['-s'], input_text = '<- exit{4};\nstandard_output << 66;\n')
    assert result.returncode == 4
    assert 'B' not in result.stdout
    combined = result.stdout + result.stderr
    assert '运行时错误' not in combined
