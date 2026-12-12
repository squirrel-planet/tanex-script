import datetime
import decimal
import hashlib
import hmac
import math
import os
import re
import secrets
import shutil
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

def _text(value, default = ''):
    if value is None:
        return default
    return str(value)

def _integer(value, default = 0):
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default

def _number(value, default = 0.0):
    if isinstance(value, bool):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default

def _flags(value):
    if value is None:
        return 0
    if isinstance(value, int):
        return value
    result = 0
    for flag in _text(value):
        if flag == 'i':
            result |= re.IGNORECASE
        elif flag == 'm':
            result |= re.MULTILINE
        elif flag == 's':
            result |= re.DOTALL
        elif flag == 'x':
            result |= re.VERBOSE
        elif flag == 'a':
            result |= re.ASCII
    return result

def time_now(args, context):
    return time.time()

def time_timestamp(args, context):
    return int(time.time())

def time_millis(args, context):
    return int(time.time() * 1000)

def time_sleep(args, context):
    time.sleep(max(0.0, _number(args[0] if args else 0)))
    return None

def time_clock(args, context):
    return time.perf_counter()

def time_format(args, context):
    stamp = _number(args[0] if args else 0)
    fmt = _text(args[1] if len(args) > 1 else '%Y-%m-%d %H:%M:%S')
    return datetime.datetime.fromtimestamp(stamp).strftime(fmt)

def time_parse(args, context):
    text = _text(args[0] if args else '')
    fmt = _text(args[1] if len(args) > 1 else '%Y-%m-%d %H:%M:%S')
    return datetime.datetime.strptime(text, fmt).timestamp()

def time_utc_now(args, context):
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def fs_exists(args, context):
    return os.path.exists(_text(args[0] if args else ''))

def fs_is_file(args, context):
    return os.path.isfile(_text(args[0] if args else ''))

def fs_is_dir(args, context):
    return os.path.isdir(_text(args[0] if args else ''))

def fs_list_dir(args, context):
    path = _text(args[0] if args else '.')
    return sorted(os.listdir(path))

def fs_make_dir(args, context):
    os.mkdir(_text(args[0] if args else ''))
    return None

def fs_make_dirs(args, context):
    os.makedirs(_text(args[0] if args else ''), exist_ok = True)
    return None

def fs_remove(args, context):
    os.remove(_text(args[0] if args else ''))
    return None

def fs_remove_dir(args, context):
    shutil.rmtree(_text(args[0] if args else ''))
    return None

def fs_rename(args, context):
    os.rename(_text(args[0] if args else ''), _text(args[1] if len(args) > 1 else ''))
    return None

def fs_copy(args, context):
    source = _text(args[0] if args else '')
    target = _text(args[1] if len(args) > 1 else '')
    if os.path.isdir(source):
        shutil.copytree(source, target, dirs_exist_ok = True)
    else:
        shutil.copy2(source, target)
    return None

def fs_read_text(args, context):
    path = _text(args[0] if args else '')
    encoding = _text(args[1] if len(args) > 1 else 'utf-8', 'utf-8')
    with open(path, 'r', encoding = encoding) as handle:
        return handle.read()

def fs_write_text(args, context):
    path = _text(args[0] if args else '')
    content = _text(args[1] if len(args) > 1 else '')
    encoding = _text(args[2] if len(args) > 2 else 'utf-8', 'utf-8')
    with open(path, 'w', encoding = encoding) as handle:
        handle.write(content)
    return None

def fs_append_text(args, context):
    path = _text(args[0] if args else '')
    content = _text(args[1] if len(args) > 1 else '')
    encoding = _text(args[2] if len(args) > 2 else 'utf-8', 'utf-8')
    with open(path, 'a', encoding = encoding) as handle:
        handle.write(content)
    return None

def fs_read_bytes(args, context):
    path = _text(args[0] if args else '')
    with open(path, 'rb') as handle:
        return list(handle.read())

def fs_write_bytes(args, context):
    path = _text(args[0] if args else '')
    data = args[1] if len(args) > 1 else []
    with open(path, 'wb') as handle:
        handle.write(bytes(_integer(byte) & 255 for byte in data))
    return None

def fs_size(args, context):
    return os.path.getsize(_text(args[0] if args else ''))

def fs_absolute_path(args, context):
    return os.path.abspath(_text(args[0] if args else ''))

def fs_join_path(args, context):
    return os.path.join(*[_text(part) for part in args])

def fs_current_dir(args, context):
    return os.getcwd()

def fs_home_dir(args, context):
    return os.path.expanduser('~')

def fs_base_name(args, context):
    return os.path.basename(_text(args[0] if args else ''))

def fs_dir_name(args, context):
    return os.path.dirname(_text(args[0] if args else ''))

def fs_extension(args, context):
    return os.path.splitext(_text(args[0] if args else ''))[1]

def network_request(args, context):
    url = _text(args[0] if args else '')
    method = _text(args[1] if len(args) > 1 else 'GET').upper()
    body = args[2] if len(args) > 2 else None
    timeout = _number(args[3] if len(args) > 3 else 10, 10)
    headers = args[4] if len(args) > 4 else None
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ('http', 'https') or not parts.netloc:
        raise ValueError('只支持 http/https 地址: ' + url)
    final_headers = {'User-Agent': 'TanexScript-network/1.0', 'Accept': '*/*'}
    if headers:
        for key, value in dict(headers).items():
            final_headers[str(key)] = str(value)
    data = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json_dumps(body).encode('utf-8')
            final_headers['Content-Type'] = 'application/json; charset=utf-8'
        elif isinstance(body, str):
            data = body.encode('utf-8')
        else:
            data = _text(body).encode('utf-8')
    request = urllib.request.Request(url, data = data, headers = final_headers, method = method)
    try:
        with urllib.request.urlopen(request, timeout = timeout) as response:
            charset = response.headers.get_content_charset() or 'utf-8'
            return response.read().decode(charset, errors = 'replace')
    except urllib.error.HTTPError as error:
        detail = error.read().decode('utf-8', errors = 'replace')
        raise RuntimeError(
            'HTTP 错误 ' + str(error.code) + ': ' + _text(error.reason) + ' ' + detail
        )
    except urllib.error.URLError as error:
        raise RuntimeError('网络错误: ' + _text(error.reason))

def json_dumps(value):
    if value is None:
        return 'null'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return json_string(value)
    if isinstance(value, (list, tuple)):
        return '[' + ','.join(json_dumps(item) for item in value) + ']'
    if isinstance(value, dict):
        return '{' + ','.join(json_string(str(key)) + ':' + json_dumps(item) for key, item in value.items()) + '}'
    return json_string(str(value))

def json_string(value):
    result = ['"']
    for char in value:
        if char == '"':
            result.append('\\"')
        elif char == '\\':
            result.append('\\\\')
        elif char == '\n':
            result.append('\\n')
        elif char == '\r':
            result.append('\\r')
        elif char == '\t':
            result.append('\\t')
        else:
            result.append(char)
    result.append('"')
    return ''.join(result)

def network_url_encode(args, context):
    return urllib.parse.quote(_text(args[0] if args else ''), safe = '')

def network_url_decode(args, context):
    return urllib.parse.unquote(_text(args[0] if args else ''))

def network_query_encode(args, context):
    return urllib.parse.urlencode(dict(args[0] if args else {}))

def security_hash(args, context):
    data = _text(args[0] if args else '')
    algorithm = _text(args[1] if len(args) > 1 else 'sha256', 'sha256')
    digest = hashlib.new(algorithm)
    digest.update(data.encode('utf-8'))
    return digest.hexdigest()

def security_hash_bytes(args, context):
    data = bytes(_integer(byte) & 255 for byte in (args[0] if args else []))
    algorithm = _text(args[1] if len(args) > 1 else 'sha256', 'sha256')
    digest = hashlib.new(algorithm)
    digest.update(data)
    return digest.hexdigest()

def security_hmac(args, context):
    data = _text(args[0] if args else '').encode('utf-8')
    key = _text(args[1] if len(args) > 1 else '').encode('utf-8')
    algorithm = _text(args[2] if len(args) > 2 else 'sha256', 'sha256')
    return hmac.new(key, data, algorithm).hexdigest()

def security_random_integer(args, context):
    lower = _integer(args[0] if args else 0)
    upper = _integer(args[1] if len(args) > 1 else 100)
    if upper <= lower:
        raise ValueError('上界必须大于下界')
    return lower + secrets.randbelow(upper - lower)

def security_random_bytes(args, context):
    count = _integer(args[0] if args else 16)
    if count < 0:
        raise ValueError('字节数不能为负')
    return list(secrets.token_bytes(count))

def security_compare_digest(args, context):
    return hmac.compare_digest(_text(args[0] if args else ''), _text(args[1] if len(args) > 1 else ''))

def security_uuid(args, context):
    return str(uuid.uuid4())

def i18n_utf_encode(args, context):
    return list(_text(args[0] if args else '').encode('utf-8'))

def i18n_utf_decode(args, context):
    data = bytes(_integer(byte) & 255 for byte in (args[0] if args else []))
    return data.decode('utf-8', errors = 'replace')

def i18n_upper(args, context):
    return _text(args[0] if args else '').upper()

def i18n_lower(args, context):
    return _text(args[0] if args else '').lower()

def i18n_title(args, context):
    return _text(args[0] if args else '').title()

def i18n_is_alpha(args, context):
    return _text(args[0] if args else '').isalpha()

def i18n_is_digit(args, context):
    return _text(args[0] if args else '').isdigit()

def i18n_is_space(args, context):
    return _text(args[0] if args else '').isspace()

def i18n_character(args, context):
    return chr(_integer(args[0] if args else 0))

def i18n_code_point(args, context):
    text = _text(args[0] if args else '')
    return ord(text[0]) if text else 0

def i18n_normalize(args, context):
    text = _text(args[0] if args else '')
    form = _text(args[1] if len(args) > 1 else 'NFC', 'NFC')
    return unicodedata.normalize(form, text)

def regex_compile(args, context):
    pattern = _text(args[0] if args else '')
    return re.compile(pattern, _flags(args[1] if len(args) > 1 else 0))

def regex_match_info(match):
    if match is None:
        return None
    return {
        'text': match.group(0),
        'start': match.start(),
        'end': match.end(),
        'groups': [group if group is not None else None for group in match.groups()]
    }

def regex_search(args, context):
    compiled = regex_compile(args[:2], context)
    return regex_match_info(compiled.search(_text(args[2] if len(args) > 2 else '')))

def regex_match(args, context):
    compiled = regex_compile(args[:2], context)
    return regex_match_info(compiled.match(_text(args[2] if len(args) > 2 else '')))

def regex_full_match(args, context):
    compiled = regex_compile(args[:2], context)
    return regex_match_info(compiled.fullmatch(_text(args[2] if len(args) > 2 else '')))

def regex_find_all(args, context):
    compiled = regex_compile(args[:2], context)
    text = _text(args[2] if len(args) > 2 else '')
    return [match.groups() if match.groups() else match.group(0) for match in compiled.finditer(text)]

def regex_sub(args, context):
    compiled = regex_compile(args[:2], context)
    replacement = _text(args[2] if len(args) > 2 else '')
    text = _text(args[3] if len(args) > 3 else '')
    count = _integer(args[4] if len(args) > 4 else 0)
    return compiled.sub(replacement, text, count = count)

def regex_split(args, context):
    compiled = regex_compile(args[:2], context)
    text = _text(args[2] if len(args) > 2 else '')
    limit = _integer(args[3] if len(args) > 3 else 0)
    return compiled.split(text, maxsplit = limit)

def regex_is_match(args, context):
    compiled = regex_compile(args[:2], context)
    return compiled.search(_text(args[2] if len(args) > 2 else '')) is not None

def regex_escape(args, context):
    return re.escape(_text(args[0] if args else ''))

def maths_unary(args, context):
    name = _text(args[0] if args else 'sqrt')
    value = _number(args[1] if len(args) > 1 else 0)
    table = {
        'sqrt': math.sqrt,
        'sin': math.sin,
        'cos': math.cos,
        'tan': math.tan,
        'asin': math.asin,
        'acos': math.acos,
        'atan': math.atan,
        'log': math.log,
        'log2': math.log2,
        'log10': math.log10,
        'exp': math.exp,
        'floor': math.floor,
        'ceil': math.ceil,
        'trunc': math.trunc,
        'fabs': math.fabs,
        'degrees': math.degrees,
        'radians': math.radians
    }
    function = table.get(name)
    if function is None:
        raise ValueError('未知数学函数: ' + name)
    return function(value)

def maths_round(args, context):
    value = decimal.Decimal(str(_number(args[0] if args else 0)))
    digits = _integer(args[1] if len(args) > 1 else 0)
    quantum = decimal.Decimal(1).scaleb(-digits)
    return float(value.quantize(quantum, rounding = decimal.ROUND_HALF_UP))

def maths_hypot(args, context):
    return math.hypot(_number(args[0] if args else 0), _number(args[1] if len(args) > 1 else 0))

def maths_constant(args, context):
    name = _text(args[0] if args else 'pi')
    table = {'pi': math.pi, 'e': math.e, 'tau': math.tau, 'inf': math.inf, 'nan': math.nan}
    if name not in table:
        raise ValueError('未知数学常量: ' + name)
    return table[name]

def test_equal(args, context):
    return args[0] == args[1]

def concurrency_cpu_count(args, context):
    return os.cpu_count() or 1

def concurrency_thread_id(args, context):
    return threading.get_ident()

def concurrency_active_count(args, context):
    return threading.active_count()

def concurrency_parallel_map(args, context):
    function = args[0] if args else None
    source = args[1] if len(args) > 1 else []
    workers = _integer(args[2] if len(args) > 2 else 0)
    items = list(source) if source else []
    if not items:
        return []
    if workers < 1:
        workers = min(len(items), concurrency_cpu_count(args, context))
    call = context['call']
    with ThreadPoolExecutor(max_workers = workers) as pool:
        futures = [pool.submit(call, function, [item]) for item in items]
        return [future.result() for future in futures]

handlers = {
    ('time', 'now'): time_now,
    ('time', 'timestamp'): time_timestamp,
    ('time', 'millis'): time_millis,
    ('time', 'sleep'): time_sleep,
    ('time', 'clock'): time_clock,
    ('time', 'format'): time_format,
    ('time', 'parse'): time_parse,
    ('time', 'utc_now'): time_utc_now,
    ('file_system', 'exists'): fs_exists,
    ('file_system', 'is_file'): fs_is_file,
    ('file_system', 'is_dir'): fs_is_dir,
    ('file_system', 'list_dir'): fs_list_dir,
    ('file_system', 'make_dir'): fs_make_dir,
    ('file_system', 'make_dirs'): fs_make_dirs,
    ('file_system', 'remove'): fs_remove,
    ('file_system', 'remove_dir'): fs_remove_dir,
    ('file_system', 'rename'): fs_rename,
    ('file_system', 'copy'): fs_copy,
    ('file_system', 'read_text'): fs_read_text,
    ('file_system', 'write_text'): fs_write_text,
    ('file_system', 'append_text'): fs_append_text,
    ('file_system', 'read_bytes'): fs_read_bytes,
    ('file_system', 'write_bytes'): fs_write_bytes,
    ('file_system', 'size'): fs_size,
    ('file_system', 'absolute_path'): fs_absolute_path,
    ('file_system', 'join_path'): fs_join_path,
    ('file_system', 'current_dir'): fs_current_dir,
    ('file_system', 'home_dir'): fs_home_dir,
    ('file_system', 'base_name'): fs_base_name,
    ('file_system', 'dir_name'): fs_dir_name,
    ('file_system', 'extension'): fs_extension,
    ('network', 'request'): network_request,
    ('network', 'url_encode'): network_url_encode,
    ('network', 'url_decode'): network_url_decode,
    ('network', 'query_encode'): network_query_encode,
    ('security', 'hash'): security_hash,
    ('security', 'hash_bytes'): security_hash_bytes,
    ('security', 'hmac'): security_hmac,
    ('security', 'random_integer'): security_random_integer,
    ('security', 'random_bytes'): security_random_bytes,
    ('security', 'compare_digest'): security_compare_digest,
    ('security', 'uuid'): security_uuid,
    ('unicode', 'utf_encode'): i18n_utf_encode,
    ('unicode', 'utf_decode'): i18n_utf_decode,
    ('unicode', 'upper'): i18n_upper,
    ('unicode', 'lower'): i18n_lower,
    ('unicode', 'title'): i18n_title,
    ('unicode', 'is_alpha'): i18n_is_alpha,
    ('unicode', 'is_digit'): i18n_is_digit,
    ('unicode', 'is_space'): i18n_is_space,
    ('unicode', 'character'): i18n_character,
    ('unicode', 'code_point'): i18n_code_point,
    ('unicode', 'normalize'): i18n_normalize,
    ('regular_expression', 'search'): regex_search,
    ('regular_expression', 'match'): regex_match,
    ('regular_expression', 'full_match'): regex_full_match,
    ('regular_expression', 'find_all'): regex_find_all,
    ('regular_expression', 'sub'): regex_sub,
    ('regular_expression', 'split'): regex_split,
    ('regular_expression', 'is_match'): regex_is_match,
    ('regular_expression', 'escape'): regex_escape,
    ('maths_extended', 'unary'): maths_unary,
    ('maths_extended', 'round'): maths_round,
    ('maths_extended', 'hypot'): maths_hypot,
    ('maths_extended', 'constant'): maths_constant,
    ('test', 'equal'): test_equal,
    ('concurrency', 'cpu_count'): concurrency_cpu_count,
    ('concurrency', 'thread_id'): concurrency_thread_id,
    ('concurrency', 'active_count'): concurrency_active_count,
    ('concurrency', 'parallel_map'): concurrency_parallel_map
}

def dispatch(module, operation, args, context):
    handler = handlers.get((module, operation))
    if handler is None:
        raise ValueError('未知系统 API: ' + module + '.' + operation)
    return handler(args, context)
