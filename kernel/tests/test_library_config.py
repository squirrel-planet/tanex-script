import os
import pytest

from compile.main import _find_config
from errors import tanex_script_error


def _touch(path):
    with open(path, 'w', encoding='utf-8') as f:
        f.write('')


def test_find_config_none(tmp_path):
    assert _find_config(str(tmp_path)) is None


def test_find_config_root(tmp_path):
    _touch(os.path.join(str(tmp_path), 'config.tsuc'))
    assert _find_config(str(tmp_path)) == 'config.tsuc'


def test_find_config_conflict(tmp_path):
    _touch(os.path.join(str(tmp_path), 'config.tsuc'))
    _touch(os.path.join(str(tmp_path), 'config.tscl'))
    with pytest.raises(tanex_script_error):
        _find_config(str(tmp_path))


def test_find_config_folder_conflict(tmp_path):
    _touch(os.path.join(str(tmp_path), 'config.tsuc'))
    os.makedirs(os.path.join(str(tmp_path), 'config'))
    with pytest.raises(tanex_script_error):
        _find_config(str(tmp_path))


def test_find_config_deepest(tmp_path):
    nested = os.path.join(str(tmp_path), 'config', 'config')
    os.makedirs(nested)
    _touch(os.path.join(nested, 'config.tsuc'))
    assert _find_config(str(tmp_path)) == 'config/config/config.tsuc'


def test_maths_imports_py_api_extended(run_tsuc):
    source = (
        'import "standard" = *std; '
        'std.print_line(std.maths.sine(0)); '
        'std.print_line(std.maths.floor(number{2, 9}), false); '
        'std.print_line(std.maths.maths_constant("pi") > number{3, 14});'
    )
    assert run_tsuc(source) == '0\n2\ntrue\n'


def test_config_hides_dependency_file(run_tsuc):
    source = 'import "standard" = *std; std.print_line(std.maths_extended.sine(0));'
    with pytest.raises(Exception) as exc:
        run_tsuc(source)
    assert '未公开符号' in str(exc.value)


def test_config_file_itself_hidden(run_tsuc):
    source = 'import "standard" = *std; std.print_line(std.config.library_public.size, false);'
    with pytest.raises(Exception) as exc:
        run_tsuc(source)
    assert '未公开符号' in str(exc.value)


def test_library_public_keeps_other_modules(run_tsuc):
    source = (
        'import "standard" = *std; '
        'std.print_line(std.file_system.base_name("/a/b.txt")); '
        'std.print_line(std.regular_expression.is_match("^a", "abc")); '
        'std.print_line(std.time.timestamp() > 0);'
    )
    assert run_tsuc(source) == 'b.txt\ntrue\ntrue\n'
