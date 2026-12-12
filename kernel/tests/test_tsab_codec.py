import base64
import json
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cli_args import cli_parse_error
from cli_args import parse_argv
from compile.ast import ast_library
from compile.ast import document
from compile.ast_io import parse_compiled
from compile.main import compile_ast
from compile.main import compile_folder
from compile.main import compile_source
from compile.tsab_codec import decode_document
from compile.tsab_codec import decode_entry
from compile.tsab_codec import decode_library
from compile.tsab_codec import encode_document
from compile.tsab_codec import encode_library
from compile.tsab_codec import looks_like_tsab

# 旧版 BSON+zlib 产物样本，用于验证只读兼容仍可用
legacy_bson_sample = 'VFNCWjF42vvPwMDAEpKYl1qhEJxclFlQwnAUKMJswLAXRCUWF2em5+Wm5pUwrAHymfILUosSS/KLGJiAPFsG5pzUtBIGS5DKvMTcVAY9kJqyxJzSVAY2IBPCYinIL2YQBnIFDBgYQZQhAysDGDAXZaZnQPVn5pWkpqcWMWgjjGAGMs1MsennhejHIsPIADU6MS8vvySxJDM/r5hBCmEmF5D5bPryJ7uWP+9cCWQDAHYRMys='
legacy_json_sample = '{"Tanex Script": [{"integer": {"value": "7", "pos": [1, 1]}}], "annotations": {}}'


def _doc(source = '*** value = 65;'):
    return compile_ast(source, '<test>')


def test_compile_source_returns_tsab():
    blob = compile_source('*** value = 65;', '<test>')
    assert isinstance(blob, bytes)
    assert looks_like_tsab(blob)
    assert len(blob) < 200


def test_document_roundtrip():
    doc = _doc()
    back = decode_document(encode_document(doc))
    assert back == doc
    assert back.has_pos is True
    assert back.statements[0].kind == 'assignment'


def test_node_mapping_compatibility():
    doc = _doc()
    node = doc.statements[0]
    assert node['assignment']['operator'] == '='
    assert node['assignment']['left']['unary']['operand']['name']['value'] == 'value'
    assert 'assignment' in node
    assert next(iter(node)) == 'assignment'
    assert node.get('pos') == [1, 11]


def test_library_roundtrip_and_entry_access():
    doc = _doc()
    library = ast_library([('/main.tscc', doc), ('/util.tscc', _doc('*** u = 1;'))])
    blob = encode_library(library)
    back = decode_library(blob)
    assert back == library
    assert decode_entry(blob, '/util.tscc') == library['/util.tscc']


def test_min_mode_drops_positions():
    full = encode_document(_doc())
    mini_doc = compile_ast('*** value = 65;', '<test>', min_mode = True)
    mini = encode_document(mini_doc)
    assert len(mini) < len(full)
    back = decode_document(mini)
    assert back.has_pos is False
    assert back.statements[0].pos is None


def test_unknown_node_type_reports_clearly():
    blob = encode_document(_doc())
    broken = blob.replace(b'integer', b'integfr', 1)
    with pytest.raises(Exception) as info:
        decode_document(broken)
    assert '未知节点类型' in str(info.value) or '整数' in str(info.value)


def test_compile_folder_returns_tsab_library():
    library = tempfile.mkdtemp()
    with open(os.path.join(library, 'main.tsuc'), 'w', encoding = 'utf-8') as f:
        f.write('*** value = 65;')
    blob = compile_folder(library)
    assert looks_like_tsab(blob) and blob[5] & 2
    assert list(decode_library(blob).keys()) == ['/main.tscc']


def test_legacy_bson_is_still_readable():
    raw = base64.b64decode(legacy_bson_sample)
    data = parse_compiled(raw, '<legacy>')
    assert isinstance(data, document)
    assert data['Tanex Script'][0]['assignment']['operator'] == '='
    assert data.get('annotations') == {'value': '旧产物'}


def test_legacy_json_is_still_readable():
    data = parse_compiled(legacy_json_sample.encode('utf-8'), '<legacy>')
    assert data['Tanex Script'][0]['integer']['value'] == '7'


def test_document_is_not_a_dict():
    doc = _doc()
    assert not isinstance(doc.statements[0], dict)
    assert not isinstance(json.loads(json.dumps({})), type(doc))


def test_cli_rejects_mode_option():
    with pytest.raises(cli_parse_error):
        parse_argv(['-c', '-f=a.tsuc', '-m=json'])
    cfg = parse_argv(['-c', '-f=a.tsuc'])
    assert not hasattr(cfg, 'output_format')
