# CLI 产物路径与 --omitted 行为测试
# 产物统一为 TSAB 二进制，读取走 compile.ast_io.parse_compiled

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from compile.ast_io import parse_compiled

main_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'main.py')

def _run_main(args, cwd):
    env = os.environ.copy()
    env['PYTHONIOENCODING'] = 'utf-8'
    return subprocess.run(
        [sys.executable, main_path] + args,
        cwd = cwd,
        capture_output = True,
        text = True,
        encoding = 'utf-8',
        env = env,
        timeout = 60
    )

def _write_source(tmp_path):
    source = tmp_path / 'demo.tsuc'
    source.write_text('standard_output << 65;', encoding = 'utf-8')
    return source

def _load(target):
    return parse_compiled(target.read_bytes())

# 产物里是否带位置信息：文档标记 + 每个节点都不得残留 pos
def _has_pos(doc):
    if not doc.has_pos:
        return False
    return any(node.pos is not None for node in doc.walk())

def test_output_path_writes_custom_file(tmp_path):
    source = _write_source(tmp_path)
    target = tmp_path / 'custom.tscc'
    result = _run_main(['-c', '-f=' + str(source), '-o=' + str(target)], tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert target.is_file()
    assert not (tmp_path / 'demo.tscc').exists()
    doc = _load(target)
    assert _has_pos(doc) is True

def test_output_path_long_option(tmp_path):
    source = _write_source(tmp_path)
    target = tmp_path / 'nested' / 'custom.tscc'
    target.parent.mkdir()
    result = _run_main(['--compile', '--file=' + str(source), '--output=' + str(target)], tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert target.is_file()

def test_omitted_false_keeps_pos(tmp_path):
    source = _write_source(tmp_path)
    target = tmp_path / 'with_pos.tscc'
    result = _run_main(['-c', '-f=' + str(source), '-o=' + str(target), '--omitted=false'], tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    doc = _load(target)
    assert _has_pos(doc) is True

def test_omitted_true_strips_meta(tmp_path):
    source = _write_source(tmp_path)
    target = tmp_path / 'no_pos.tscc'
    result = _run_main(['-c', '-f=' + str(source), '-o=' + str(target), '--omitted=true'], tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    doc = _load(target)
    assert _has_pos(doc) is False
    assert not doc.annotations
    assert not doc.annotation

def test_compile_and_run_uses_custom_output(tmp_path):
    source = _write_source(tmp_path)
    target = tmp_path / 'run_me.tscc'
    result = _run_main(['-c', '-f=' + str(source), '-o=' + str(target), '-r'], tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert target.is_file()
    assert 'A' in result.stdout + result.stderr
