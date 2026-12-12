import os
import subprocess
import sys
import tempfile

core_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
main_path = os.path.join(core_dir, 'main.py')

def _run_short(*argv):
    # 以真实进程方式运行 main.py，验证短命令的完整链路
    env = dict(os.environ)
    env['PYTHONPATH'] = core_dir
    return subprocess.run(
        [sys.executable, main_path, *argv],
        cwd = core_dir,
        env = env,
        capture_output = True,
        encoding = 'utf-8'
    )

def _write_tsuc(source: str) -> str:
    d = tempfile.mkdtemp()
    path = os.path.join(d, 'main.tsuc')
    with open(path, 'w', encoding = 'utf-8') as f:
        f.write(source)
    return path

def test_short_command_compiles_and_runs():
    src = _write_tsuc('standard_output << 65;')
    p = _run_short(src)
    assert p.returncode == 0
    assert p.stdout.endswith('A')
    assert os.path.exists(src[:-5] + '.tscc')

def test_short_command_passes_args():
    src = _write_tsuc('standard_output << args[0];')
    p = _run_short(src, 'hello')
    assert p.returncode == 0
    assert p.stdout.endswith('hello')

def test_short_command_runs_tscc_directly():
    src = _write_tsuc('standard_output << 65;')
    p = _run_short(src)
    assert p.returncode == 0
    tscc = src[:-5] + '.tscc'
    os.remove(src)
    before = os.path.getmtime(tscc)
    p = _run_short(tscc)
    assert p.returncode == 0
    assert p.stdout.endswith('A')

    # 直接运行不应重写产物
    assert os.path.getmtime(tscc) == before

def test_short_command_missing_file():
    # 不存在的路径不触发短命令，按长命令处理，位置参数报错
    path = os.path.join(tempfile.mkdtemp(), 'nope.tsuc')
    p = _run_short(path)
    assert p.returncode == 1
    assert '意外的位置参数' in p.stdout

def test_short_command_rejects_other_suffix():
    # 已存在的文件但后缀不支持，按短命令仍报“短命令只接受”
    d = tempfile.mkdtemp()
    path = os.path.join(d, 'a.txt')
    with open(path, 'w', encoding = 'utf-8') as f:
        f.write('x')
    p = _run_short(path)
    assert p.returncode == 1
    assert '短命令只接受' in p.stdout
