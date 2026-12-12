# 旧版编译产物的只读解码器
# 新产物统一使用 TSAB（compile/tsab_codec.py），此模块仅保留读取能力，
# 用于兼容历史上以 BSON+zlib 或 JSON 落盘的 .tscc / .tscl

import struct
import zlib

bson_magic = b'TSBZ1'

int32_min = -2 ** 31
int32_max = 2 ** 31 - 1
int64_min = -2 ** 63
int64_max = 2 ** 63 - 1

class bson_error(ValueError):
    pass

def _read_cstring(data: bytes, offset: int):
    end = data.find(b'\x00', offset)
    if end < 0:
        raise bson_error('BSON 字符串缺少结束符')
    return data[offset:end].decode('utf-8'), end + 1

def _read_string(data: bytes, offset: int):
    if offset + 4 > len(data):
        raise bson_error('BSON 字符串长度不完整')
    length = struct.unpack_from('<i', data, offset)[0]
    start = offset + 4
    end = start + length
    if length < 1 or end > len(data) or data[end - 1] != 0:
        raise bson_error('BSON 字符串长度或结束符无效')
    return data[start:end - 1].decode('utf-8'), end

def _read_document(data: bytes, offset: int):
    if offset + 4 > len(data):
        raise bson_error('BSON 文档长度不完整')
    total = struct.unpack_from('<i', data, offset)[0]
    if total < 5 or offset + total > len(data):
        raise bson_error('BSON 文档长度无效')
    end = offset + total - 1
    if data[end] != 0:
        raise bson_error('BSON 文档缺少结束符')
    pos = offset + 4
    result = {}
    while pos < end:
        type_byte = data[pos]
        pos += 1
        name, pos = _read_cstring(data, pos)
        if type_byte == 0x01:
            result[name] = struct.unpack_from('<d', data, pos)[0]
            pos += 8
        elif type_byte in (0x02, 0x0E):
            result[name], pos = _read_string(data, pos)
        elif type_byte == 0x03:
            result[name], pos = _read_document(data, pos)
        elif type_byte == 0x04:
            table, pos = _read_document(data, pos)
            try:
                keys = sorted(table, key = int)
            except (TypeError, ValueError) as exc:
                raise bson_error('BSON 数组下标无效') from exc
            result[name] = [table[key] for key in keys]
        elif type_byte == 0x08:
            result[name] = bool(data[pos])
            pos += 1
        elif type_byte == 0x0A:
            result[name] = None
        elif type_byte == 0x10:
            result[name] = struct.unpack_from('<i', data, pos)[0]
            pos += 4
        elif type_byte == 0x12:
            result[name] = struct.unpack_from('<q', data, pos)[0]
            pos += 8
        else:
            raise bson_error(f'不支持的 BSON 类型标记: 0x{type_byte:02x}')
    if pos != end:
        raise bson_error('BSON 文档解析位置不一致')
    return result, end + 1

def loads(data: bytes) -> dict:
    if isinstance(data, (bytearray, memoryview)):
        data = bytes(data)
    if not isinstance(data, bytes):
        raise bson_error('BSON 内容必须是 bytes')
    result, _ = _read_document(data, 0)
    return result

def looks_like_compressed_bson(data) -> bool:
    if not isinstance(data, (bytes, bytearray, memoryview)):
        return False
    return bytes(data[:len(bson_magic)]) == bson_magic

def loads_compressed(data) -> dict:
    if not looks_like_compressed_bson(data):
        raise bson_error('不是压缩 BSON 产物')
    raw = bytes(data)
    try:
        return loads(zlib.decompress(raw[len(bson_magic):]))
    except zlib.error as exc:
        raise bson_error('压缩 BSON 解压失败: ' + str(exc)) from exc

def looks_like_bson(data: bytes) -> bool:
    if len(data) < 5 or data[-1] != 0:
        return False
    try:
        total = struct.unpack_from('<i', data, 0)[0]
    except struct.error:
        return False
    return total == len(data)
