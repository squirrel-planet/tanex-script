import os
import subprocess
import sys
import tempfile

core_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
main_path = os.path.join(core_dir, 'main.py')

def _run(*argv, env_extra = None):
    # 以真实进程方式运行 main.py，验证库搜索路径的完整链路
    env = dict(os.environ)
    env['PYTHONPATH'] = core_dir
    env.pop('TANEX_SCRIPT_LIBRARY_PATH', None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, main_path, *argv],
        cwd = core_dir,
        env = env,
        capture_output = True,
        encoding = 'utf-8'
    )

def _write(path, source):
    os.makedirs(os.path.dirname(path), exist_ok = True)
    with open(path, 'w', encoding = 'utf-8') as f:
        f.write(source)

def _make_project():
    project = tempfile.mkdtemp()
    source = os.path.join(project, 'main.tsuc')
    _write(source, 'import "alpha" = *a;\nstandard_output << a.value;')
    return source

def _make_library():
    libs = tempfile.mkdtemp()
    _write(os.path.join(libs, 'alpha', 'main.tsuc'), '*** value = 65;')
    return libs

def test_library_path_short_option():
    source = _make_project()
    libs = _make_library()
    p = _run(f'-L={libs}', f'-f={source}', '-c', '-r')
    assert p.returncode == 0
    assert p.stdout.endswith('A')

def test_library_path_long_option():
    source = _make_project()
    libs = _make_library()
    p = _run(f'--library-path={libs}', f'-f={source}', '-c', '-r')
    assert p.returncode == 0
    assert p.stdout.endswith('A')

def test_library_path_env_var():
    source = _make_project()
    libs = _make_library()
    p = _run(f'-f={source}', '-c', '-r', env_extra = {'TANEX_SCRIPT_LIBRARY_PATH': libs})
    assert p.returncode == 0
    assert p.stdout.endswith('A')

def test_library_path_ambiguity():
    source = _make_project()
    first = tempfile.mkdtemp()
    second = tempfile.mkdtemp()
    _write(os.path.join(first, 'alpha.tscc'), '{}')
    _write(os.path.join(second, 'alpha.tscc'), '{}')
    p = _run(f'-L={first}', f'-L={second}', f'-f={source}', '-c', '-r')
    assert p.returncode == 1
    assert '多个可引用' in p.stdout

def test_library_path_has_no_short_alias():
    source = _make_project()
    libs = _make_library()
    p = _run(f'--lib-path={libs}', f'-f={source}', '-c', '-r')
    assert p.returncode == 1
    assert '未知选项' in p.stdout
