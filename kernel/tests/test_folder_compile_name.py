import os
import subprocess
import sys
import tempfile

core_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
main_path = os.path.join(core_dir, 'main.py')

sys.path.insert(0, core_dir)

from compile.ast import ast_library
from compile.ast_io import parse_compiled
from compile.main import compile_ast
from compile.main import compile_folder
from compile.tsab_codec import encode_library
from main import _folder_tscl_path

def _run(cwd, *argv):
    env = dict(os.environ)
    env['PYTHONPATH'] = core_dir
    return subprocess.run(
        [sys.executable, main_path, *argv],
        cwd = cwd,
        env = env,
        capture_output = True,
        encoding = 'utf-8'
    )

def test_folder_tscl_path_uses_folder_name():
    sibling = os.path.normpath(
        os.path.join('..', os.path.basename(os.getcwd()) + '.tscl')
    )
    assert _folder_tscl_path('./') == sibling
    assert _folder_tscl_path('.') == sibling
    assert _folder_tscl_path('lib/') == 'lib.tscl'
    assert _folder_tscl_path('src/lib/') == os.path.join('src', 'lib.tscl')

def test_compile_current_folder_writes_named_library():
    project = tempfile.mkdtemp()
    library = os.path.join(project, 'MyLibrary')
    os.makedirs(library)
    with open(os.path.join(library, 'main.tsuc'), 'w', encoding = 'utf-8') as f:
        f.write('*** value = 65;')
    p = _run(library, '-c', '-f=./')
    assert p.returncode == 0
    assert 'MyLibrary.tscl' in p.stdout
    assert os.path.isfile(os.path.join(project, 'MyLibrary.tscl'))

def test_compile_folder_with_dot_prefixed_tscl():
    library = tempfile.mkdtemp()
    with open(os.path.join(library, 'main.tsuc'), 'w', encoding = 'utf-8') as f:
        f.write('*** value = 65;')
    with open(os.path.join(library, '..tscl'), 'w', encoding = 'utf-8') as f:
        f.write('{"/main.tscc": {}}')
    result = parse_compiled(compile_folder(library))
    assert list(result.keys()) == ['/main.tscc']

def test_import_dot_prefixed_tscl_file():
    library = tempfile.mkdtemp()
    compiled = compile_ast('*** value = 66;', '<hidden>')
    with open(os.path.join(library, '..tscl'), 'wb') as f:
        f.write(encode_library(ast_library([('/main.tscc', compiled)])))
    hidden_path = os.path.join(library, '..tscl').replace('\\', '/')
    code = 'import "' + hidden_path + '" = *lib; standard_output << lib.value;'
    p = _run(library, '-t=' + code)
    assert p.returncode == 0
    assert p.stdout.endswith('B')

def test_compile_folder_rejects_same_name_tsuc_tscc():
    library = tempfile.mkdtemp()
    with open(os.path.join(library, 'main.tsuc'), 'w', encoding = 'utf-8') as f:
        f.write('*** value = 65;')
    with open(os.path.join(library, 'main.tscc'), 'w', encoding = 'utf-8') as f:
        f.write('{}')
    p = _run(library, '-c', '-f=./')
    assert p.returncode != 0
    assert '同名' in (p.stdout + p.stderr)

def test_compile_folder_does_not_write_tscc_into_source():
    library = tempfile.mkdtemp()
    with open(os.path.join(library, 'main.tsuc'), 'w', encoding = 'utf-8') as f:
        f.write('*** value = 65;')
    with open(os.path.join(library, 'util.tsuc'), 'w', encoding = 'utf-8') as f:
        f.write('*** u = 1;')
    before = sorted(os.listdir(library))
    first = compile_folder(library)
    second = compile_folder(library)
    assert sorted(os.listdir(library)) == before
    assert first == second

def test_compile_folder_nested_same_name_rejected():
    library = tempfile.mkdtemp()
    nested = os.path.join(library, 'sub')
    os.makedirs(nested)
    with open(os.path.join(nested, 'helper.tsuc'), 'w', encoding = 'utf-8') as f:
        f.write('*** h = 1;')
    with open(os.path.join(nested, 'helper.tscc'), 'w', encoding = 'utf-8') as f:
        f.write('{}')
    p = _run(library, '-c', '-f=./')
    assert p.returncode != 0
    assert '同名' in (p.stdout + p.stderr)
