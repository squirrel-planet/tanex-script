import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from errors import tanex_script_error
from errors import warning

# 远程导入默认关闭，必须由 CLI 选项或环境变量显式开启
_enabled = False
_refresh = False
_work_dir = None

_default_timeout = 10
_max_bytes = 8 * 1024 * 1024
_cache_dir_name = '.tanex_remote'
_bare_host_pattern = re.compile('^(?P<host>[A-Za-z0-9._-]+):(?P<port>\\d+)(?P<rest>/.*)?$')
_local_host_pattern = re.compile('^(?P<host>localhost|127\\.0\\.0\\.1)(?P<rest>/.*)$', re.IGNORECASE)
_known_suffixes = {
    '.tsuc': 'tsuc',
    '.tscc': 'tscc',
    '.tscl': 'tscl',
    '.py': 'py'
}
_switch_values = ('1', 'true', 'yes', 'on')

def _env_switch(name):
    return os.environ.get(name, '').strip().lower() in _switch_values

def is_enabled():
    return _enabled or _env_switch('TANEX_ALLOW_REMOTE_IMPORT')

def set_enabled(value):
    global _enabled
    _enabled = bool(value)

def set_refresh(value):
    global _refresh
    _refresh = bool(value)

def set_work_dir(path):
    global _work_dir
    _work_dir = os.path.abspath(path) if path else None

def _should_refresh():
    return _refresh or _env_switch('TANEX_REMOTE_REFRESH')

def cache_dir():
    return os.path.join(_work_dir or os.getcwd(), _cache_dir_name)

# 判断路径是否落在远程缓存目录内，用于禁止远程库内的相对导入
def is_remote_file(path):
    if not path:
        return False
    root = os.path.abspath(cache_dir())
    try:
        return os.path.commonpath([os.path.abspath(path), root]) == root
    except ValueError:
        return False

# 识别 http/https 地址，以及 localhost:8000/x 这类省略 scheme 的地址
def is_remote_url(raw):
    if not isinstance(raw, str):
        return False
    text = raw.strip()
    if text.startswith('http://') or text.startswith('https://'):
        return True
    match = _bare_host_pattern.match(text)
    if match and len(match.group('host')) > 1:
        return True
    return bool(_local_host_pattern.match(text))

def normalize_url(raw):
    text = raw.strip()
    if text.startswith('http://') or text.startswith('https://'):
        return text
    match = _bare_host_pattern.match(text)
    if match:
        rest = match.group('rest') or '/'
        return 'http://' + match.group('host') + ':' + match.group('port') + rest
    local = _local_host_pattern.match(text)
    return 'http://' + local.group('host') + local.group('rest')

def _check_url(url):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ('http', 'https'):
        raise tanex_script_error(f'远程导入只支持 http/https: {url}', code = 'remote_import')
    if not parts.hostname:
        raise tanex_script_error(f'远程导入地址缺少主机: {url}', code = 'remote_import')
    if parts.username or parts.password:
        raise tanex_script_error('远程导入地址不允许携带凭据', code = 'remote_import')

# 只允许同源重定向，避免远程地址把请求引向内网其它服务
class _same_host_redirect(urllib.request.HTTPRedirectHandler):

    def __init__(self, origin):
        self._origin = urllib.parse.urlsplit(origin).hostname

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urllib.parse.urlsplit(newurl)
        if parts.scheme not in ('http', 'https'):
            raise tanex_script_error(
                f'远程导入不允许重定向到非 http/https: {newurl}',
                code = 'remote_import'
            )
        if parts.hostname != self._origin:
            raise tanex_script_error(
                f'远程导入不允许跨主机重定向: {self._origin} -> {parts.hostname}',
                code = 'remote_import'
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def _download(url):
    opener = urllib.request.build_opener(_same_host_redirect(url))
    request = urllib.request.Request(
        url,
        headers = {
            'User-Agent': 'TanexScript-remote-import/1.0',
            'Accept': '*/*'
        }
    )
    try:
        with opener.open(request, timeout = _default_timeout) as response:
            content_type = response.headers.get('Content-Type', '')
            data = response.read(_max_bytes + 1)
    except urllib.error.HTTPError as e:
        raise tanex_script_error(
            f'远程导入失败: HTTP {e.code} {e.reason}: {url}',
            code = 'remote_import'
        )
    except urllib.error.URLError as e:
        raise tanex_script_error(
            f'远程导入失败: {e.reason}: {url}',
            code = 'remote_import'
        )
    except TimeoutError:
        raise tanex_script_error(f'远程导入超时: {url}', code = 'remote_import')
    except OSError as e:
        raise tanex_script_error(f'远程导入失败: {e}: {url}', code = 'remote_import')
    if len(data) > _max_bytes:
        raise tanex_script_error(
            f'远程模块超过体积上限 {_max_bytes} 字节: {url}',
            code = 'remote_import'
        )
    return data, content_type

# 按 URL 后缀判定模块类型；未知后缀按 .tsuc 源码处理并给出警告
def detect_type(url):
    path = urllib.parse.urlsplit(url).path
    suffix = os.path.splitext(path)[1].lower()
    if suffix in _known_suffixes:
        return _known_suffixes[suffix]
    shown = suffix if suffix else '无后缀'
    warning(
        [
            f'远程导入 "{url}" 的后缀名 {shown} 不是 .tsuc / .tscc / .tscl / .py；已按 .tsuc 源码编译后运行',
            '若内容不是 Tanex Script 源码，请在 URL 上使用正确的后缀名'
        ]
    )
    return 'tsuc'

def resolve(raw):
    if not is_enabled():
        raise tanex_script_error(
            '远程导入默认关闭；请设置环境变量 TANEX_ALLOW_REMOTE_IMPORT=1 或使用 --allow-remote-import 开启',
            code = 'remote_import'
        )
    url = normalize_url(raw)
    _check_url(url)
    key = hashlib.sha256(url.encode('utf-8')).hexdigest()[:24]
    folder = cache_dir()
    meta_path = os.path.join(folder, key + '.meta.json')
    if not _should_refresh() and os.path.isfile(meta_path):
        with open(meta_path, 'r', encoding = 'utf-8') as f:
            meta = json.load(f)
        cached = meta.get('file')
        if cached and os.path.isfile(os.path.join(folder, cached)):
            return os.path.join(folder, cached)
    data, _ = _download(url)
    suffix = detect_type(url)
    os.makedirs(folder, exist_ok = True)
    name = key + '.' + suffix
    target = os.path.join(folder, name)
    with open(target, 'wb') as f:
        f.write(data)
    with open(meta_path, 'w', encoding = 'utf-8') as f:
        json.dump({'url': url, 'file': name}, f, ensure_ascii = False)
    return target
