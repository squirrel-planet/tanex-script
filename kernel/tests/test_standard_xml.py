# standard/xml 子模块回归测试
# 映射规则与 xmltodict 对齐：元素映射为字典键、属性键前缀 @、文本键为 #text、
# 重复子元素并成列表、只有文本的元素直接返回字符串
import pytest
from runtime.values import runtime_error

# 两个句柄分别拿标准库根与 xml 子模块，避免只用展开写法掩盖薄入口的问题
prefix = 'import "standard" = *std;\nimport "standard/xml" = *xml;\n'


def test_parse_element_returns_single_key_dictionary(run_tsuc):
    source = prefix + 'std.print_line(xml.to_text(xml.parse_element("<leaf id=\\"1\\">x</leaf>")));'
    assert run_tsuc(source) == '<leaf id="1">x</leaf>\n'


def test_parse_keeps_attributes_and_repeated_children(run_tsuc):
    source = (
        prefix
        + '* doc = xml.parse("<root id=\\"7\\"><item>a</item><item>b</item></root>");'
        + 'std.print_line(xml.to_text(doc));'
    )
    assert run_tsuc(source) == '<root id="7"><item>a</item><item>b</item></root>\n'


def test_repeated_children_merge_into_list(run_tsuc):
    source = (
        prefix
        + '* doc = xml.parse("<root><item>a</item><item>b</item></root>");'
        + 'std.print_line(doc["root"]["item"].size == 2);'
    )
    assert run_tsuc(source) == 'true\n'


def test_mixed_content_joins_text(run_tsuc):
    source = (
        prefix
        + '* doc = xml.parse("<root>head<b />tail</root>");'
        + 'std.print_line(doc["root"]["#text"]);'
    )
    assert run_tsuc(source) == 'headtail\n'


def test_entities_are_decoded(run_tsuc):
    source = (
        prefix
        + '* doc = xml.parse("<root>&#65;&#x42;&unknown;</root>");'
        + 'std.print_line(xml.to_text(doc));'
    )
    assert run_tsuc(source) == '<root>AB&amp;unknown;</root>\n'


def test_stringify_escapes_attribute_values(run_tsuc):
    source = (
        prefix
        + '* value = dictionary{};'
        + '* body = dictionary{};'
        + 'body["@k"] = "a\\"b&c<d";'
        + 'value["root"] = body;'
        + 'std.print_line(xml.stringify(value));'
    )
    assert run_tsuc(source) == '<root k="a&quot;b&amp;c&lt;d" />\n'


def test_stringify_adds_declaration_on_request(run_tsuc):
    source = (
        prefix
        + '* value = dictionary{};'
        + 'value["root"] = "1";'
        + 'std.print_line(xml.stringify(value, true));'
    )
    assert run_tsuc(source) == '<?xml version="1.0" encoding="UTF-8"?>\n<root>1</root>\n'


def test_stringify_turns_repeated_children_into_repeated_tags(run_tsuc):
    source = (
        prefix
        + '* value = dictionary{};'
        + '* body = dictionary{};'
        + 'body["item"] = [1, 2];'
        + 'value["list"] = body;'
        + 'std.print_line(xml.stringify(value));'
    )
    assert run_tsuc(source) == '<list><item>1</item><item>2</item></list>\n'


def test_roundtrip_merges_mixed_text(run_tsuc):
    # 混合内容里的文本会合并成一个文本键并排在子元素之前，元素间顺序不保留
    source = (
        prefix
        + '* text = "<root id=\\"7\\">head<item>a</item>tail</root>";'
        + 'std.print_line(xml.to_text(xml.parse(text)));'
    )
    assert run_tsuc(source) == '<root id="7">headtail<item>a</item></root>\n'


def test_parse_rejects_mismatched_end_tag(run_tsuc):
    source = prefix + 'xml.parse("<root><a></root>");'
    with pytest.raises(runtime_error, match = '结束标签'):
        run_tsuc(source)


def test_parse_rejects_trailing_content(run_tsuc):
    source = prefix + 'xml.parse("<a>1</a><b>2</b>");'
    with pytest.raises(runtime_error, match = '根元素之后'):
        run_tsuc(source)


def test_parse_rejects_empty_text(run_tsuc):
    source = prefix + 'xml.parse("   ");'
    with pytest.raises(runtime_error, match = '内容为空'):
        run_tsuc(source)
