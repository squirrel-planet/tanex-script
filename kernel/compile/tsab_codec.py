# Tanex Script 编译产物的 TSAB 二进制编解码器
# 无压缩：靠 schema 驱动、字段名零开销、字符串池前缀共享、位置增量编码压体积

from errors import tanex_script_error
from compile.ast import ast_library
from compile.ast import document
from compile.ast.node import ast_node
from compile.ast.node import field_node
from compile.ast.node import field_nodes
from compile.ast.node import field_text
from compile.ast.node import field_flag
from compile.ast.node import field_pairs
from compile.ast.node import field_map
from compile.ast.node import field_value
from compile.ast.node import node_types

magic = b'TSAB'
version = 1

flag_has_pos = 1
flag_library = 2

tag_null = 0
tag_escape = 0xF0
max_type_id = 0xEF
direct_strings = 128

value_int = 1
value_text = 2
value_map = 3
value_list = 4
value_flag = 5
value_null = 6
value_node = 8

map_marker = 0x53


class tsab_error(tanex_script_error):

    def __init__(self, message, file = None):
        super().__init__(message = message, file = file, code = 'tsab')


def _fail(message, path = None):
    raise tsab_error(message, path)


class writer:

    def __init__(self, strings, types, has_pos = True):
        self.out = bytearray()
        self.strings = strings
        self.types = types
        self.has_pos = has_pos
        self.last_line = 0
        self.last_col = 0

    # 每写一块正文前重置位置基准，块与块之间互不影响，支持按块懒解码
    def reserve_pos(self):
        self.last_line = 0
        self.last_col = 0

    def varint(self, value):
        if value < 0:
            _fail('varint 不能编码负数: ' + str(value))
        out = self.out
        while True:
            byte = value & 0x7F
            value >>= 7
            if value:
                out.append(byte | 0x80)
            else:
                out.append(byte)
                return

    def zigzag(self, value):
        self.varint((value << 1) ^ (value >> 63))

    def byte(self, value):
        self.out.append(value)

    def text_ref(self, value):
        position = self.strings.get(value)
        if position is None:
            _fail('字符串不在池中: ' + repr(value)[:80])
        self.varint(position)

    def pos(self, node):
        if not self.has_pos:
            return
        value = node.pos
        if value is None:
            value = (self.last_line, self.last_col)
        self.zigzag(value[0] - self.last_line)
        self.zigzag(value[1] - self.last_col)
        self.last_line = value[0]
        self.last_col = value[1]

    def node(self, node):
        if node is None:
            self.varint(tag_null)
            return
        type_id = self.types.get(node.kind)
        if type_id is None:
            _fail('节点类型未登记: ' + node.kind)
        self.varint(type_id + 1)
        self.pos(node)
        for name, kind in node.fields:
            value = getattr(node, name)
            if kind == field_node:
                if name in node.optional and value is None:
                    self.varint(tag_null)
                else:
                    self.node(value)
            elif kind == field_nodes:
                items = value or ()
                self.varint(len(items))
                for item in items:
                    self.node(item)
            elif kind == field_text:
                self.text_ref(value if value is not None else '')
            elif kind == field_flag:
                self.byte(1 if value else 0)
            elif kind == field_pairs:
                pairs = value or ()
                self.varint(len(pairs))
                for pair in pairs:
                    self.varint(len(pair))
                    for item in pair:
                        self.node(item)
            elif kind == field_map:
                self.map(value or {})
            elif kind == field_value:
                self.generic(value)

    def map(self, mapping):
        self.byte(map_marker)
        self.varint(len(mapping))
        for key, value in mapping.items():
            self.text_ref(key)
            self.generic(value)

    def generic(self, value):
        if value is None:
            self.byte(value_null)
        elif isinstance(value, bool):
            self.byte(value_flag)
            self.byte(1 if value else 0)
        elif isinstance(value, int):
            self.byte(value_int)
            self.zigzag(value)
        elif isinstance(value, str):
            self.byte(value_text)
            self.text_ref(value)
        elif isinstance(value, ast_node):
            self.byte(value_node)
            self.node(value)
        elif isinstance(value, dict):
            self.byte(value_map)
            self.map(value)
        elif isinstance(value, (list, tuple)):
            self.byte(value_list)
            self.varint(len(value))
            for item in value:
                self.generic(item)
        else:
            _fail('无法编码的值类型: ' + type(value).__name__)

    def body(self, item):
        self.reserve_pos()
        self.varint(len(item.statements))
        for stmt in item.statements:
            self.node(stmt)
        annotations = item.annotations or {}
        self.varint(len(annotations))
        for key, text in annotations.items():
            self.text_ref(key)
            self.text_ref(text)
        if item.annotation is None:
            self.byte(0)
        else:
            self.byte(1)
            self.text_ref(item.annotation)
        if item.source_file is None:
            self.byte(0)
        else:
            self.byte(1)
            self.text_ref(item.source_file)
        extras = item.extras or {}
        self.varint(len(extras))
        for key, value in extras.items():
            self.text_ref(key)
            self.generic(value)
        return bytes(self.out)


class reader:

    def __init__(self, data, at = 0):
        self.data = data
        self.at = at
        self.strings = []
        self.types = []
        self.has_pos = True
        self.last_line = 0
        self.last_col = 0

    def byte(self):
        if self.at >= len(self.data):
            _fail('TSAB 数据提前结束')
        value = self.data[self.at]
        self.at += 1
        return value

    def varint(self):
        result = 0
        shift = 0
        while True:
            byte = self.byte()
            result |= (byte & 0x7F) << shift
            if not byte & 0x80:
                return result
            shift += 7
            if shift > 63:
                _fail('TSAB varint 过长')

    def zigzag(self):
        value = self.varint()
        return (value >> 1) ^ -(value & 1)

    def text_ref(self):
        position = self.varint()
        if position >= len(self.strings):
            _fail('TSAB 字符串下标越界: ' + str(position))
        return self.strings[position]

    def pos(self):
        if not self.has_pos:
            return None
        line = self.last_line + self.zigzag()
        col = self.last_col + self.zigzag()
        self.last_line = line
        self.last_col = col
        return [line, col]

    def node(self):
        tag = self.varint()
        if tag == tag_null:
            return None
        if tag == tag_escape:
            return self.map()
        if tag > len(self.types):
            _fail('TSAB 节点类型下标越界: ' + str(tag))
        kind = self.types[tag - 1]
        cls = node_types.get(kind)
        if cls is None:
            _fail(f'产物使用了未知节点类型 {kind}，请升级解释器或重新编译')
        pos = self.pos()
        values = {}
        for name, fkind in cls.fields:
            if fkind == field_node:
                values[name] = self.node()
            elif fkind == field_nodes:
                count = self.varint()
                values[name] = [self.node() for _ in range(count)]
            elif fkind == field_text:
                values[name] = self.text_ref()
            elif fkind == field_flag:
                values[name] = bool(self.byte())
            elif fkind == field_pairs:
                count = self.varint()
                pairs = []
                for _ in range(count):
                    inner = self.varint()
                    pairs.append([self.node() for _ in range(inner)])
                values[name] = pairs
            elif fkind == field_map:
                values[name] = self.map()
            elif fkind == field_value:
                values[name] = self.generic()
        return cls(pos = pos, **values)

    def map(self):
        if self.byte() != map_marker:
            _fail('TSAB 字典标记无效')
        count = self.varint()
        result = {}
        for _ in range(count):
            key = self.text_ref()
            result[key] = self.generic()
        return result

    def generic(self):
        tag = self.byte()
        if tag == value_null:
            return None
        if tag == value_flag:
            return bool(self.byte())
        if tag == value_int:
            return self.zigzag()
        if tag == value_text:
            return self.text_ref()
        if tag == value_node:
            return self.node()
        if tag == value_map:
            return self.map()
        if tag == value_list:
            count = self.varint()
            return [self.generic() for _ in range(count)]
        _fail('TSAB 值标记无效: 0x%02x' % tag)

    def body(self):
        self.last_line = 0
        self.last_col = 0
        statements = [self.node() for _ in range(self.varint())]
        annotations = {}
        for _ in range(self.varint()):
            key = self.text_ref()
            annotations[key] = self.text_ref()
        annotation = None
        if self.byte():
            annotation = self.text_ref()
        source_file = None
        if self.byte():
            source_file = self.text_ref()
        extras = {}
        for _ in range(self.varint()):
            key = self.text_ref()
            extras[key] = self.generic()
        return document(
            statements = statements,
            annotations = annotations,
            annotation = annotation,
            source_file = source_file,
            has_pos = self.has_pos,
            extras = extras
        )


# 统计字符串与节点频次：高频串占短下标，尾部按字典序做共享前缀压缩
def _collect(value, strings, types):
    if isinstance(value, ast_node):
        types[value.kind] = types.get(value.kind, 0) + 1
        strings[value.kind] = strings.get(value.kind, 0) + 1
        for name, kind in value.fields:
            item = getattr(value, name)
            if kind == field_text:
                strings[item or ''] = strings.get(item or '', 0) + 1
            elif kind == field_map:
                for key, text in (item or {}).items():
                    strings[key] = strings.get(key, 0) + 1
                    if isinstance(text, str):
                        strings[text] = strings.get(text, 0) + 1
            elif kind == field_value:
                _collect_generic(item, strings, types)
            elif kind == field_flag:
                continue
            elif item is None:
                continue
            elif isinstance(item, (list, tuple)):
                for sub in item:
                    if isinstance(sub, (list, tuple)):
                        for deep in sub:
                            _collect(deep, strings, types)
                    else:
                        _collect(sub, strings, types)
            else:
                _collect(item, strings, types)
    return strings, types


def _collect_generic(value, strings, types):
    if isinstance(value, str):
        strings[value] = strings.get(value, 0) + 1
    elif isinstance(value, ast_node):
        _collect(value, strings, types)
    elif isinstance(value, dict):
        for key, item in value.items():
            strings[key] = strings.get(key, 0) + 1
            _collect_generic(item, strings, types)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _collect_generic(item, strings, types)


def _collect_document(item, strings, types):
    for stmt in item.statements:
        _collect(stmt, strings, types)
    for key, text in (item.annotations or {}).items():
        strings[key] = strings.get(key, 0) + 1
        strings[text] = strings.get(text, 0) + 1
    if item.annotation is not None:
        strings[item.annotation] = strings.get(item.annotation, 0) + 1
    if item.source_file is not None:
        strings[item.source_file] = strings.get(item.source_file, 0) + 1
    for key, value in (item.extras or {}).items():
        strings[key] = strings.get(key, 0) + 1
        _collect_generic(value, strings, types)


def _order_strings(strings):
    by_freq = sorted(strings, key = lambda text: (-strings[text], text))
    head = by_freq[:direct_strings]
    tail = sorted(by_freq[direct_strings:])
    return head + tail


def _write_pool(ordered, out):
    direct = min(direct_strings, len(ordered))
    body = bytearray()
    w = writer({}, {})
    w.out = body
    w.varint(len(ordered))
    w.varint(direct)
    for text in ordered[:direct]:
        raw = text.encode('utf-8')
        w.varint(len(raw))
        body.extend(raw)
    previous = b''
    for text in ordered[direct:]:
        raw = text.encode('utf-8')
        shared = 0
        limit = min(len(raw), len(previous))
        while shared < limit and raw[shared] == previous[shared]:
            shared += 1
        w.varint(shared)
        w.varint(len(raw) - shared)
        body.extend(raw[shared:])
        previous = raw
    out.extend(body)


def _read_pool(r):
    total = r.varint()
    direct = r.varint()
    if direct > total:
        _fail('TSAB 字符串池直存数量无效')
    for _ in range(direct):
        length = r.varint()
        text = r.data[r.at:r.at + length]
        if len(text) != length:
            _fail('TSAB 字符串池数据提前结束')
        r.at += length
        r.strings.append(text.decode('utf-8'))
    previous = b''
    for _ in range(total - direct):
        shared = r.varint()
        length = r.varint()
        raw = r.data[r.at:r.at + length]
        if len(raw) != length or shared > len(previous):
            _fail('TSAB 字符串池前缀数据无效')
        r.at += length
        previous = previous[:shared] + raw
        r.strings.append(previous.decode('utf-8'))


def _prepare(items, names):
    strings = {}
    types = {}
    for item in items:
        _collect_document(item, strings, types)
    for name in names or ():
        strings[name] = strings.get(name, 0) + 1
    ordered_strings = _order_strings(strings)
    ordered_types = sorted(types, key = lambda kind: (-types[kind], kind))
    if len(ordered_types) > max_type_id:
        _fail('节点类型超过 TSAB 上限: ' + str(len(ordered_types)))
    string_ids = {text: index for index, text in enumerate(ordered_strings)}
    type_ids = {kind: index for index, kind in enumerate(ordered_types)}
    return ordered_strings, ordered_types, string_ids, type_ids


def _encode(items, names, flags):
    modes = {item.has_pos for item in items}
    if len(modes) > 1:
        _fail('库内各块的 pos 模式必须一致')
    ordered_strings, ordered_types, string_ids, type_ids = _prepare(items, names)
    bodies = []
    for item in items:
        w = writer(string_ids, type_ids, has_pos = item.has_pos)
        bodies.append(w.body(item))
    head = bytearray(magic)
    head.append(version)
    head.append(flags)
    _write_pool(ordered_strings, head)
    w = writer(string_ids, type_ids)
    w.out = head
    w.varint(len(ordered_types))
    for kind in ordered_types:
        w.varint(string_ids[kind])
    if names is not None:
        w.varint(len(names))
        for name, body in zip(names, bodies):
            w.varint(string_ids[name])
            w.varint(len(body))
    head.extend(b''.join(bodies))
    return bytes(head)


def encode_document(item):
    if not isinstance(item, document):
        item = document(statements = list(item or ()))
    return _encode([item], None, flag_has_pos if item.has_pos else 0)


def encode_library(library):
    if not isinstance(library, ast_library):
        library = ast_library(library.items() if hasattr(library, 'items') else library)
    names = library.keys()
    flags = flag_library
    if library.has_pos():
        flags |= flag_has_pos
    return _encode(library.values(), names, flags)


def _header(data):
    if not isinstance(data, (bytes, bytearray, memoryview)):
        _fail('TSAB 内容必须是 bytes')
    if len(data) < 6 or bytes(data[:4]) != magic:
        _fail('不是 TSAB 产物')
    r = reader(data, 4)
    if r.byte() != version:
        _fail('TSAB 版本不支持，请升级解释器')
    flags = r.byte()
    r.has_pos = bool(flags & flag_has_pos)
    _read_pool(r)
    type_count = r.varint()
    r.types = [r.text_ref() for _ in range(type_count)]
    return r, flags


def decode_document(data):
    r, flags = _header(data)
    if flags & flag_library:
        _fail('这是库产物，不是单文件产物')
    return r.body()


def decode_library(data):
    r, flags = _header(data)
    if not flags & flag_library:
        _fail('这是单文件产物，不是库产物')
    count = r.varint()
    table = [(r.text_ref(), r.varint()) for _ in range(count)]
    library = ast_library()
    start = r.at
    for name, length in table:
        sub = reader(data, start)
        sub.strings = r.strings
        sub.types = r.types
        sub.has_pos = r.has_pos
        library.add(name, sub.body())
        start += length
    return library


# 只解码单个块，库内其它块完全不参与解析
def decode_entry(data, name):
    r, flags = _header(data)
    if not flags & flag_library:
        _fail('这是单文件产物，不能按块读取')
    count = r.varint()
    table = [(r.text_ref(), r.varint()) for _ in range(count)]
    start = r.at
    for key, length in table:
        if key == name:
            sub = reader(data, start)
            sub.strings = r.strings
            sub.types = r.types
            sub.has_pos = r.has_pos
            return sub.body()
        start += length
    raise KeyError(name)


def looks_like_tsab(data):
    if not isinstance(data, (bytes, bytearray, memoryview)):
        return False
    return bytes(data[:4]) == magic


def decode_any(data):
    if not looks_like_tsab(data):
        _fail('不是 TSAB 产物')
    if bytes(data[5:6]) and data[5] & flag_library:
        return decode_library(data)
    return decode_document(data)


def read_file(path):
    with open(path, 'rb') as f:
        return f.read()


def write_file(path, blob):
    with open(path, 'wb') as f:
        f.write(blob)


# 便于调试与测试：把 AST 还原成旧字典结构
def to_dict(value):
    if isinstance(value, document):
        result = {'Tanex Script': [stmt.to_dict() for stmt in value.statements]}
        result['annotations'] = dict(value.annotations)
        if value.annotation is not None:
            result['annotation'] = value.annotation
        if value.source_file is not None:
            result['source_file'] = value.source_file
        for key, item in value.extras.items():
            result[key] = item
        return result
    if isinstance(value, ast_library):
        return {name: to_dict(item) for name, item in value.items()}
    if isinstance(value, ast_node):
        return value.to_dict()
    return value
