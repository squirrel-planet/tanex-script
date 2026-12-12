# 编译产物的统一读写入口
# 新产物一律 TSAB；旧的 BSON/zlib 与 JSON 产物保留只读兼容，读入后同样转成类型化节点

import json

import bson_codec
from compile.ast import ast_library
from compile.ast import document
from compile.ast import document_from_dict
from compile.ast import library_from_dict
from compile.tsab_codec import decode_any
from compile.tsab_codec import looks_like_tsab
from errors import tanex_script_error


def _error(message, path = None):
    raise tanex_script_error(message = message, file = path, code = 'ast_io')


def _document_of(data, path):
    if not isinstance(data, dict):
        _error(f'编译产物内容无效: {path}', path)
    if 'Tanex Script' in data:
        return document_from_dict(data)
    library = ast_library()
    for name, item in data.items():
        if isinstance(item, str):
            try:
                item = json.loads(item)
            except json.JSONDecodeError as exc:
                _error(f'库成员内容无效: {name}（{exc.msg}）', path)
        library.add(name, document_from_dict(item))
    return library


# 解析内存中的产物内容，返回 document 或 ast_library
def parse_compiled(content, path = '<compiled>'):
    if isinstance(content, (document, ast_library)):
        return content
    if isinstance(content, (bytes, bytearray, memoryview)):
        raw = bytes(content)
        if looks_like_tsab(raw):
            try:
                return decode_any(raw)
            except tanex_script_error:
                raise
        if bson_codec.looks_like_compressed_bson(raw):
            return _document_of(bson_codec.loads_compressed(raw), path)
        if bson_codec.looks_like_bson(raw):
            return _document_of(bson_codec.loads(raw), path)
        try:
            text = raw.decode('utf-8')
        except UnicodeDecodeError:
            _error(f'编译产物既不是 TSAB 也不是 UTF-8 文本: {path}', path)
        return _parse_text(text, path)
    if isinstance(content, str):
        return _parse_text(content, path)
    _error('无法识别的编译产物: ' + str(path), path)


def _parse_text(text, path):
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        _error(f'编译产物无法解析: {path}（第 {exc.lineno} 行 第 {exc.colno} 列）', path)
    return _document_of(data, path)


def read_bytes(path):
    with open(path, 'rb') as f:
        return f.read()


def load_any(path):
    return parse_compiled(read_bytes(path), path)


def load_document(path):
    data = load_any(path)
    if isinstance(data, ast_library):
        _error(f'这是库产物，需要按库读取: {path}', path)
    return data


def load_library(path):
    data = load_any(path)
    if not isinstance(data, ast_library):
        _error(f'这是单文件产物，不是库: {path}', path)
    return data


def write_file(path, blob):
    with open(path, 'wb') as f:
        f.write(blob)
