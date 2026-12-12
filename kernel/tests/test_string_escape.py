# 字符串转义校验测试
# 无效转义在编译期报 Tanex 错误，合法转义用 \\ 引导反斜杠字面量。

import warnings

import pytest

from compile.main import compile_source


def _compile(source: str):
    return compile_source(source, '<test>', exit_on_error = False)


@pytest.mark.parametrize('raw', ['standard\\maths', 'a\\p', 'a\\8', 'a\\9'])
def test_invalid_escape_is_compile_error(raw):
    source = f'* s = "{raw}";'
    with pytest.raises(Exception) as info:
        _compile(source)
    message = str(info.value)
    assert '无效的字符串转义序列' in message
    assert '字面反斜杠' in message


def test_double_backslash_keeps_literal(run_tsuc):
    source = (
        'import "standard" = *std;'
        'standard_output << (std.length_of("a\\\\b") == 3);'
    )
    assert run_tsuc(source) == 'true'


def test_double_backslash_before_letter(run_tsuc):
    source = (
        'import "standard/maths" = *math;'
        'standard_output << (math.gcd(2, 4) == 2);'
    )
    assert run_tsuc(source) == 'true'


@pytest.mark.parametrize('literal, length', [
    ('a\\nb', 3),
    ('a\\tb', 3),
    ('a\\rb', 3),
    ('a\\bb', 3),
    ('a\\fb', 3),
    ('a\\vb', 3),
    ('a\\"b', 3),
    ('a\\\\b', 3),
    ('a\\{b\\}', 4)
])
def test_valid_escapes(run_tsuc, literal, length):
    source = (
        'import "standard" = *std;'
        f'standard_output << (std.length_of("{literal}") == {length});'
    )
    assert run_tsuc(source) == 'true'


def test_number_literal_unaffected(run_tsuc):
    source = 'standard_output << (1_000 == 1000);'
    assert run_tsuc(source) == 'true'


# CPython 兼容的扩展转义：定长 Unicode 转义、八进制、\x、\a
@pytest.mark.parametrize('literal, expect', [
    ('"\\u4E2D"', '中'),
    ('"\\u4e2d"', '中'),
    ('"\\U00004E2D"', '中'),
    ('"\\U0001F514"', '\U0001F514'),
    ('"\\N{CJK UNIFIED IDEOGRAPH-4E2D}"', '中'),
    ('"\\N{RIGHT DOUBLE QUOTATION MARK}"', '”'),
    ('"\\x41\\x42"', 'AB'),
    ('"\\101\\102"', 'AB'),
    ('"\\0"', '\x00'),
    ('"\\a"', '\x07'),
    ('"a\\047b"', "a'b"),
    ('"a\\N{APOSTROPHE}b"', "a'b"),
    ('"a\\u0062c"', 'abc')
])
def test_cpython_compatible_escapes(run_tsuc, literal, expect):
    assert run_tsuc(f'standard_output << {literal};') == expect


# 反斜杠加换行：续行，与 CPython 一致，二者一并删除
def test_backslash_newline_continuation(run_tsuc):
    source = 'standard_output << "a\\\nb";'
    assert run_tsuc(source) == 'ab'


# 单引号字符串不能跨行，反斜杠加换行同样被拒绝；只有双引号允许续行
def test_single_quote_continuation_error():
    with pytest.raises(Exception) as info:
        _compile("x = 'a\\\nb';")
    assert '单引号' in str(info.value)


# \N{...} 名称中的花括号属于转义本身，不得被当作插值
def test_named_escape_not_interpolated(run_tsuc):
    source = 'standard_output << "\\N{LEFT CURLY BRACKET}x\\N{RIGHT CURLY BRACKET}";'
    assert run_tsuc(source) == '{x}'


# \N 转义与 ${} 插值可以在同一串中共存
def test_named_escape_with_interpolation(run_tsuc):
    source = 'standard_output << "值=${1}\\N{CJK UNIFIED IDEOGRAPH-4E2D}";'
    assert run_tsuc(source) == '值=1中'


# 转义形态错误一律在编译期报错，错误文案给出具体成因
@pytest.mark.parametrize('literal, hint', [
    ('"\\u12"', '4 位十六进制'),
    ('"\\x4"', '2 位十六进制'),
    ('"\\U00004E2"', '8 位十六进制'),
    ('"\\U00110000"', '上限'),
    ('"\\777"', '0-0o377'),
    ('"\\N{NOPE}"', '未知的 Unicode 字符名称'),
    ('"\\Nx"', '必须跟'),
    ('"\\N{}"', '不能为空'),
    ('"\\N{LATIN SMALL LETTER A WITH MACRON AND GRAVE}"', '命名序列'),
    (r'"C:\Users"', '8 位十六进制')
])
def test_malformed_escape_message(literal, hint):
    with pytest.raises(Exception) as info:
        _compile(f'standard_output << {literal};')
    assert hint in str(info.value)


def test_no_python_syntax_warning(run_tsuc):
    source = (
        'import "standard/maths" = *math;'
        'standard_output << (math.gcd(12, 18) == 6);'
    )
    with warnings.catch_warnings(record = True) as caught:
        warnings.simplefilter('always', SyntaxWarning)
        assert run_tsuc(source) == 'true'
    assert not [w for w in caught if issubclass(w.category, SyntaxWarning)]
