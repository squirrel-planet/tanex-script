# 远程 import 的下载、后缀判定、缓存与安全限制测试

import json
import threading
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer

import pytest

from compile.main import compile_source
from compile.main import compile_ast
from compile.ast import ast_library
from compile.tsab_codec import encode_library
from compile.preprocessor import remote_loader
from runtime.values import runtime_error

class _handler(BaseHTTPRequestHandler):
    content = {}
    hits = []

    def do_GET(self):
        _handler.hits.append(self.path)
        if self.path not in _handler.content:
            self.send_error(404)
            return
        body, content_type = _handler.content[self.path]
        data = body.encode('utf-8') if isinstance(body, str) else body
        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass

@pytest.fixture
def server():
    _handler.content = {}
    _handler.hits = []
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), _handler)
    thread = threading.Thread(target = httpd.serve_forever, daemon = True)
    thread.start()
    try:
        yield httpd
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout = 2)

@pytest.fixture
def remote_env(tmp_path):
    remote_loader.set_work_dir(str(tmp_path))
    remote_loader.set_enabled(True)
    remote_loader.set_refresh(False)
    yield tmp_path
    remote_loader.set_refresh(False)
    remote_loader.set_enabled(False)
    remote_loader.set_work_dir(None)

def _url(server, path):
    return '127.0.0.1:' + str(server.server_address[1]) + path

def _tscc(source):
    return compile_source(source, 'remote.tsuc', exit_on_error = False)

def _tscl(source):

    # 远程库产物同样是 TSAB：把单文件产物按库容器重新编码
    doc = compile_ast(source, 'remote.tsuc', exit_on_error = False)
    return encode_library(ast_library([('/main.tscc', doc)]))

def _program(url, member = 'greeting'):
    return 'import "' + url + '" = *m;\nstandard_output << m.' + member + ';'

def test_url_recognition():
    assert remote_loader.is_remote_url('http://host/standard')
    assert remote_loader.is_remote_url('https://host/standard')
    assert remote_loader.is_remote_url('localhost:8000/standard')
    assert remote_loader.is_remote_url('localhost/standard')
    assert not remote_loader.is_remote_url('standard')
    assert not remote_loader.is_remote_url('./standard')
    assert not remote_loader.is_remote_url('C:/lib/standard')
    assert remote_loader.normalize_url('localhost:8000/standard') == 'http://localhost:8000/standard'
    assert remote_loader.normalize_url('localhost/standard') == 'http://localhost/standard'
    assert remote_loader.normalize_url('https://host/x') == 'https://host/x'

def test_detect_type_by_suffix(capsys):
    assert remote_loader.detect_type('http://h/a.tsuc') == 'tsuc'
    assert remote_loader.detect_type('http://h/a.tscc') == 'tscc'
    assert remote_loader.detect_type('http://h/a.tscl') == 'tscl'
    assert remote_loader.detect_type('http://h/a.py') == 'py'
    assert remote_loader.detect_type('http://h/a.TSUC') == 'tsuc'
    assert remote_loader.detect_type('http://h/a.tsuc?v=1') == 'tsuc'
    assert capsys.readouterr().out == ''

def test_unknown_suffix_warns_and_defaults_to_tsuc(capsys):
    assert remote_loader.detect_type('http://h/standard') == 'tsuc'
    assert remote_loader.detect_type('http://h/lib.txt') == 'tsuc'
    out = capsys.readouterr().out
    assert out.count('已按 .tsuc 源码编译后运行') == 2
    assert '无后缀' in out
    assert '.txt' in out
    assert '已按 .tsuc 源码编译后运行' in out

def test_remote_import_disabled_by_default(tmp_path, monkeypatch, run_tsuc):
    monkeypatch.delenv('TANEX_ALLOW_REMOTE_IMPORT', raising = False)
    remote_loader.set_work_dir(str(tmp_path))
    remote_loader.set_enabled(False)
    try:
        with pytest.raises(runtime_error) as ei:
            run_tsuc('import "localhost:8000/standard" = *s;')
        assert '默认关闭' in str(ei.value)
    finally:
        remote_loader.set_work_dir(None)

def test_unknown_suffix_compiles_as_tsuc(server, remote_env, run_tsuc):
    _handler.content['/standard'] = ('*** greeting = "NO_SUFFIX_OK";\n', 'application/octet-stream')
    out = run_tsuc(_program(_url(server, '/standard')))
    assert 'NO_SUFFIX_OK' in out
    assert '后缀名' in out
    assert '已按 .tsuc 源码编译后运行' in out

def test_txt_suffix_warns_and_compiles(server, remote_env, run_tsuc):
    _handler.content['/standard.txt'] = ('*** greeting = "TXT_OK";\n', 'text/plain')
    out = run_tsuc(_program(_url(server, '/standard.txt')))
    assert 'TXT_OK' in out
    assert '.txt' in out
    assert '后缀名' in out

def test_remote_tsuc_is_compiled(server, remote_env, run_tsuc):
    _handler.content['/mod.tsuc'] = ('*** greeting = "TSUC_OK";\n', 'text/plain')
    assert run_tsuc(_program(_url(server, '/mod.tsuc'))) == 'TSUC_OK'
    cache = remote_env / '.tanex_remote'
    assert any((name.name.endswith('.tscc') for name in cache.iterdir() if name.is_file()))

def test_remote_tscc(server, remote_env, run_tsuc):
    _handler.content['/mod.tscc'] = (_tscc('*** greeting = "TSCC_OK";'), 'application/json')
    assert run_tsuc(_program(_url(server, '/mod.tscc'))) == 'TSCC_OK'

def test_remote_tscl(server, remote_env, run_tsuc):
    _handler.content['/lib.tscl'] = (_tscl('*** greeting = "TSCL_OK";'), 'application/json')
    assert run_tsuc(_program(_url(server, '/lib.tscl'))) == 'TSCL_OK'

def test_remote_python_module(server, remote_env, run_tsuc):
    _handler.content['/mod.py'] = ("__all__ = ['text']\ntext = 'PY_OK'\n", 'text/x-python')
    assert run_tsuc(_program(_url(server, '/mod.py'), 'text')) == 'PY_OK'

def test_remote_include(server, remote_env, run_tsuc):
    _handler.content['/inc.tsuc'] = ('*** greeting = "INCLUDE_OK";', 'text/plain')
    source = '-> "' + _url(server, '/inc.tsuc') + '";\nstandard_output << greeting;'
    assert run_tsuc(source) == 'INCLUDE_OK'

def test_cache_avoids_second_request(server, remote_env, run_tsuc):
    _handler.content['/cached.tsuc'] = ('*** greeting = "CACHED";', 'text/plain')
    source = _program(_url(server, '/cached.tsuc'))
    assert run_tsuc(source) == 'CACHED'
    hits = len(_handler.hits)
    assert run_tsuc(source) == 'CACHED'
    assert len(_handler.hits) == hits
    assert any((name.name.endswith('.meta.json') for name in (remote_env / '.tanex_remote').iterdir()))

def test_refresh_forces_download(server, remote_env, run_tsuc):
    _handler.content['/fresh.tsuc'] = ('*** greeting = "FRESH";', 'text/plain')
    source = _program(_url(server, '/fresh.tsuc'))
    assert run_tsuc(source) == 'FRESH'
    hits = len(_handler.hits)
    remote_loader.set_refresh(True)
    assert run_tsuc(source) == 'FRESH'
    assert len(_handler.hits) > hits

def test_http_error_is_runtime_error(server, remote_env, run_tsuc):
    with pytest.raises(runtime_error) as ei:
        run_tsuc(_program(_url(server, '/missing')))
    assert 'HTTP 404' in str(ei.value)

def test_relative_import_inside_remote_module_is_rejected(server, remote_env, run_tsuc):
    _handler.content['/relmain.tsuc'] = ('import "./other";', 'text/plain')
    with pytest.raises(runtime_error) as ei:
        run_tsuc(_program(_url(server, '/relmain.tsuc')))
    assert '不允许相对导入' in str(ei.value)

def test_local_import_still_works(remote_env, run_tsuc):
    assert run_tsuc('import "standard";\nstandard_output << "LOCAL_OK";') == 'LOCAL_OK'

def test_cli_flag_enables_remote_import():
    from cli_args import parse_argv

    cfg = parse_argv(['-c', '-f=a.tsuc', '--allow-remote-import'])
    assert cfg.allow_remote_import is True

def test_cli_flag_conflicts_with_help():
    from cli_args import cli_parse_error
    from cli_args import parse_argv

    with pytest.raises(cli_parse_error):
        parse_argv(['-h', '--allow-remote-import'])

def test_env_switch(monkeypatch):
    monkeypatch.delenv('TANEX_ALLOW_REMOTE_IMPORT', raising = False)
    remote_loader.set_enabled(False)
    assert remote_loader.is_enabled() is False
    monkeypatch.setenv('TANEX_ALLOW_REMOTE_IMPORT', '1')
    assert remote_loader.is_enabled() is True
