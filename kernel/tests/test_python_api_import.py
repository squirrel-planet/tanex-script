# python_api 以 import/-> 按库方式引入的测试

import json
import os
import pytest
from compile.main import compile_source
from compile.ast_io import parse_compiled
from compile.preprocessor.preprocessor import preprocessor
from runtime.interpreter import interpreter
from runtime.values import runtime_error

def _compiled(source, path):
    return parse_compiled(compile_source(source, str(path), exit_on_error = False))

def _import_nodes(data):
    return [s['import'] for s in data['Tanex Script'] if 'import' in s]

def _include_nodes(data):
    return [s['include'] for s in data['Tanex Script'] if 'include' in s]

def _path_of(node):
    return json.loads(node['path']['string']['value'])

def _make_conflict_dir(tmp_path):
    api_dir = tmp_path / 'python_api'
    api_dir.mkdir()
    (api_dir / 'sth.py').write_text(
        "text = 'PY_OK'\n__all__ = ['text']\n",
        encoding = 'utf-8'
    )
    (api_dir / 'sth.tscl').write_text(
        '{"main.tscc": "{}"}',
        encoding = 'utf-8'
    )
    return tmp_path

def _use_temp_library(monkeypatch, tmp_path):
    monkeypatch.setattr(
        preprocessor,
        '_library_root',
        staticmethod(lambda: str(tmp_path))
    )

def test_import_keeps_raw_path_at_compile_time(tmp_path):
    source = 'import "python_api/web_fetch" = *wf;'
    node = _import_nodes(_compiled(source, tmp_path / 'main.tsuc'))[0]
    assert _path_of(node) == 'python_api/web_fetch'
    assert node['name'] == 'wf'
    assert node['by_ref'] is True

def test_include_keeps_raw_path_at_compile_time(tmp_path):
    source = '-> "python_api/demo";'
    node = _include_nodes(_compiled(source, tmp_path / 'main.tsuc'))[0]
    assert 'name' not in node
    assert _path_of(node) == 'python_api/demo'

def test_package_import_keeps_raw_path(tmp_path):
    source = 'import "python_api" = *python_api;'
    node = _import_nodes(_compiled(source, tmp_path / 'main.tsuc'))[0]
    assert _path_of(node) == 'python_api'
    assert node['name'] == 'python_api'

def test_subpackage_paths_kept_raw(tmp_path):
    source = 'import "python_api/mathx" = *mx;\nimport "python_api/mathx/vec" = *v;'
    nodes = _import_nodes(_compiled(source, tmp_path / 'main.tsuc'))
    assert _path_of(nodes[0]) == 'python_api/mathx'
    assert _path_of(nodes[1]) == 'python_api/mathx/vec'

def test_list_import_keeps_dynamic_paths(tmp_path):
    source = 'import ["python_api/demo", "python_api/mathx/vec"] = [*d, *v];'
    node = _import_nodes(_compiled(source, tmp_path / 'main.tsuc'))[0]
    assert node['name'] == ['d', 'v']
    assert node['by_ref'] == [True, True]
    items = node['path']['list']['items']
    assert json.loads(items[0]['string']['value']) == 'python_api/demo'
    assert json.loads(items[1]['string']['value']) == 'python_api/mathx/vec'

def test_same_name_conflict_reports_ambiguity_at_runtime(tmp_path, monkeypatch, run_tsuc):
    _make_conflict_dir(tmp_path)
    _use_temp_library(monkeypatch, tmp_path)
    with pytest.raises(runtime_error) as ei:
        run_tsuc('import "python_api/sth" = *s;', str(tmp_path))
    msg = str(ei.value)
    assert '存在多个可引用的内容' in msg
    assert 'sth.tscl' in msg
    assert 'sth.py' in msg

def test_same_name_conflict_on_include_at_runtime(tmp_path, monkeypatch, run_tsuc):
    _make_conflict_dir(tmp_path)
    _use_temp_library(monkeypatch, tmp_path)
    with pytest.raises(runtime_error) as ei:
        run_tsuc('-> "python_api/sth";', str(tmp_path))
    assert '存在多个可引用的内容' in str(ei.value)

def test_explicit_suffix_disambiguates_at_compile_time(tmp_path, monkeypatch):
    _make_conflict_dir(tmp_path)
    _use_temp_library(monkeypatch, tmp_path)
    py_node = _import_nodes(
        _compiled('import "python_api/sth.py" = *s;', tmp_path / 'main.tsuc')
    )[0]
    lib_node = _import_nodes(
        _compiled('import "python_api/sth.tscl" = *s;', tmp_path / 'main.tsuc')
    )[0]
    assert _path_of(py_node).endswith('sth.py')
    assert _path_of(lib_node).endswith('sth.tscl')

def test_missing_module_reports_error_at_runtime(tmp_path, run_tsuc):
    with pytest.raises(runtime_error) as ei:
        run_tsuc('import "python_api/nonexistent" = *m;', str(tmp_path))
    assert '无法找到导入目标' in str(ei.value)

def test_runtime_import_single_module(run_tsuc):
    source = 'import "python_api/demo" = *d;\nstandard_output << d.greet("ts");'
    assert run_tsuc(source) == 'hello ts'

def test_runtime_import_package_and_submodules(run_tsuc):
    source = 'import "python_api" = *python_api;\nstandard_output << python_api.demo.describe(python_api.mathx.vec.length(3, 4));\nstandard_output << python_api.API_VERSION;'
    assert run_tsuc(source) == 'VAL=5.01.0'

def test_runtime_include_single_module(run_tsuc):
    source = '-> "python_api/demo";\nstandard_output << greet("ts");'
    assert run_tsuc(source) == 'hello ts'

def test_runtime_include_package(run_tsuc):
    source = '-> "python_api";\nstandard_output << demo.greet("ts");'
    assert run_tsuc(source) == 'hello ts'

def test_runtime_list_import(run_tsuc):
    source = 'import ["python_api/demo", "python_api/mathx/vec"] = [*d, *v];\nstandard_output << d.greet("ts");'
    assert run_tsuc(source) == 'hello ts'

def test_runtime_explicit_py_suffix(tmp_path, monkeypatch, run_tsuc):
    _make_conflict_dir(tmp_path)
    _use_temp_library(monkeypatch, tmp_path)
    source = 'import "python_api/sth.py" = *s;\nstandard_output << s.text;'
    assert run_tsuc(source, str(tmp_path)) == 'PY_OK'

def test_global_python_api_identifier_removed(run_tsuc):
    with pytest.raises(runtime_error) as ei:
        run_tsuc('standard_output << python_api.API_VERSION;')
    assert '变量未定义' in str(ei.value)

def test_runtime_import_explicit_py_file_and_call(run_tsuc):
    source = 'import "python_api/demo.py" = *d;\nd.greet("ts") == "hello ts" ? { standard_output << "GREET"; } : { standard_output << "NO"; };\nd.add(1, 2) == 3 ? { standard_output << "ADD"; } : { standard_output << "NO"; };'
    assert run_tsuc(source) == 'GREETADD'

def test_runtime_include_explicit_py_file_and_call(run_tsuc):
    source = '-> "python_api/demo.py";\ngreet("ts") == "hello ts" ? { standard_output << "GREET"; } : { standard_output << "NO"; };\nadd(1, 2) == 3 ? { standard_output << "ADD"; } : { standard_output << "NO"; };'
    assert run_tsuc(source) == 'GREETADD'

def test_runtime_import_subpackage_and_call(run_tsuc):
    source = 'import "python_api/mathx" = *mx;\nmx.double(4) == 8 ? { standard_output << "INIT"; } : { standard_output << "NO"; };\nmx.vec.length(3, 4) == 5 ? { standard_output << "VEC"; } : { standard_output << "NO"; };'
    assert run_tsuc(source) == 'INITVEC'

# 原 python_api 是运行时初始化时填充的全局标识符，改动后不应再存在。
# 这里直接检查解释器实例，不放在回归用例里。
def test_runtime_init_does_not_inject_python_api():
    interp = interpreter()
    interp.init_core()
    interp.load_bootstrap()
    assert interp.global_scope.find('python_api') is None
    assert not hasattr(interp, 'inject_python_api')
