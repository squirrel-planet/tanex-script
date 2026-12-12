# 递归深度保护回归测试
# 语言层按 Tanex Script 函数调用层数判定递归超限，Python 递归上限相应调大；
# Python 层真的抛出 RecursionError 时也按普通的 Tanex 运行时错误处理。
# 输出说明：standard_output << 整数按字节输出（65='A'、66='B'、67='C'）

import io
import os
import sys
import tempfile
import contextlib
import subprocess
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from compile.main import compile_source
from runtime.interpreter import interpreter
from runtime.interpreter import ensure_python_recursion_limit
from runtime.interpreter import tanex_recursion_limit
from runtime.interpreter import _python_frames_per_ts_call
from runtime.values import runtime_error

core_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
main_path = os.path.join(core_dir, 'main.py')

deep_source = '''
*** countdown = [*n] => { $ (n <= 0 ? 65 : countdown(n - 1)); };
standard_output << countdown(NUM);
'''


def _cli_run(source):
    d = tempfile.mkdtemp()
    path = os.path.join(d, 'main.tsuc')
    with open(path, 'w', encoding = 'utf-8') as f:
        f.write(source)
    env = dict(os.environ)
    env['PYTHONPATH'] = core_dir
    return subprocess.run(
        [sys.executable, main_path, path],
        cwd = core_dir,
        env = env,
        capture_output = True,
        encoding = 'utf-8'
    )


def test_ensure_python_recursion_limit():
    # Python 上限至少是语言层上限的 _python_frames_per_ts_call 倍
    saved = sys.getrecursionlimit()
    try:
        sys.setrecursionlimit(1000)
        ensure_python_recursion_limit()
        assert sys.getrecursionlimit() == tanex_recursion_limit * _python_frames_per_ts_call
    finally:
        sys.setrecursionlimit(saved)


def test_interpreter_raises_python_limit():
    # 创建解释器即把 Python 上限抬起来，语言层深度计数从 0 开始
    saved = sys.getrecursionlimit()
    try:
        sys.setrecursionlimit(1000)
        interp = interpreter()
        assert sys.getrecursionlimit() == tanex_recursion_limit * _python_frames_per_ts_call
        assert interp._ts_call_depth == 0
    finally:
        sys.setrecursionlimit(saved)


def test_deep_recursion_runs(run_tsuc):
    # 300 层递归远超旧的 Python 默认上限（约 90 层就会爆），改后应正常完成
    assert run_tsuc(deep_source.replace('NUM', '300')) == 'A'


def test_over_limit_raises_tanex_runtime_error(run_tsuc):
    # 超限必须是 Tanex 运行时错误「递归超限」，而不是 Python RecursionError
    with pytest.raises(runtime_error) as info:
        run_tsuc(deep_source.replace('NUM', '2000'))
    assert str(info.value) == '递归超限'
    assert 'maximum recursion depth' not in str(info.value)


def test_recursion_error_catchable(run_tsuc):
    # 作为普通运行时错误，递归超限能被 | 错误捕获接住
    source = '''
*** countdown = [*n] => { $ (n <= 0 ? 65 : countdown(n - 1)); };
countdown(2000) | err : { standard_output << 66; } : { standard_output << 67; };
'''
    assert run_tsuc(source) == 'B'


def test_depth_resets_after_catch(run_tsuc):
    # 捕获后深度计数已回退，后续递归仍能正常运行
    source = '''
*** countdown = [*n] => { $ (n <= 0 ? 65 : countdown(n - 1)); };
countdown(2000) | err : { standard_output << 66; } : {};
standard_output << countdown(100);
'''
    assert run_tsuc(source) == 'BA'


def test_python_recursion_error_becomes_tanex_error():
    # 人为压低 Python 上限让 Python 层先爆，仍应转成普通的「递归超限」
    compiled = compile_source(deep_source.replace('NUM', '200'), 'main.tsuc')
    interp = interpreter()
    interp.init_core()
    interp.load_bootstrap()
    saved = sys.getrecursionlimit()
    try:
        sys.setrecursionlimit(1000)
        with pytest.raises(runtime_error) as info:
            with contextlib.redirect_stdout(io.StringIO()):
                interp.run_compiled(compiled, 'main.tsuc')
        assert str(info.value) == '递归超限'
        assert interp._ts_call_depth == 0
    finally:
        sys.setrecursionlimit(saved)


def test_cli_reports_runtime_recursion_error():
    # 命令行入口展示统一的「运行时错误 / 递归超限」，不泄漏 Python traceback
    p = _cli_run(deep_source.replace('NUM', '2000'))
    assert p.returncode == 1
    assert '运行时错误' in p.stdout
    assert '递归超限' in p.stdout
    assert 'Traceback' not in p.stdout
    assert 'maximum recursion depth' not in p.stdout
    # 回溯不能把上千层重复的递归帧全打印出来
    assert len(p.stdout.splitlines()) < 100
