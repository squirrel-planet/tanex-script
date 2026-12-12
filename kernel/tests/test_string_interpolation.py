# 字符串插值语法测试：
# 拍板设计（11 月 29 日）："hello ${a}" 等价 "hello " + a.string；
# 花括号内为完整表达式；插值符是 ${ 与 } 这一对，前缀 $ 使其与
# \N{CJK UNIFIED IDEOGRAPH-4E2D} 这类 Unicode 名称转义的花括号互不干涉。
# ${ 与 } 不配对时整段按字面文本处理，不产生插入。
# \$ 输出字面 $；\{ \} \[ \] 输出对应字面字符（兼容旧写法）。
# 实现落点：parser 把插值字符串拆成 + 拼接链，解释器零新语义（复用 string.addition）。

import pytest

from compile.ast_io import parse_compiled

def _ast(source, exit_on_error = True):
    from compile.main import compile_source

    return parse_compiled(
        compile_source(
            source,
            'main.tsuc',
            exit_on_error = exit_on_error
        )
    )

def _stmt(source):
    return _ast(source)['Tanex Script'][0]

def _is_binary_plus(node):
    return 'binary' in node and node['binary']['operator'] == '+'

def test_interpolation_simple_ast():
    stmt = _stmt('x = "hello ${a}";')
    right = stmt['assignment']['right']
    assert _is_binary_plus(right)
    assert right['binary']['left']['string']['value'] == '"hello "'
    assert right['binary']['right']['name']['value'] == 'a'

def test_interpolation_no_interp_ast():
    # 无插值时保持旧行为：直接返回 string 节点
    stmt = _stmt('x = "plain";')
    right = stmt['assignment']['right']
    assert 'string' in right
    assert right['string']['value'] == '"plain"'

def test_brackets_and_braces_are_literal_ast():
    # 方括号与裸花括号都不是插值符，原样成为普通字符
    stmt = _stmt('x = "[a] {a}";')
    right = stmt['assignment']['right']
    assert 'string' in right
    assert right['string']['value'] == '"[a] {a}"'

def test_dollar_without_brace_ast():
    # 单独的 $ 不是插值符
    stmt = _stmt('x = "cost: $5";')
    right = stmt['assignment']['right']
    assert 'string' in right
    assert right['string']['value'] == '"cost: $5"'

def test_interpolation_simple_run(run_tsuc):
    source = '*** main = [] => {\na = 42;\nstandard_output << "hello ${a}";\n};\nmain();'
    assert run_tsuc(source) == 'hello 42'

def test_interpolation_multi_run(run_tsuc):
    source = '*** main = [] => {\na = 1;\nb = 2;\nstandard_output << "${a} and ${b}";\n};\nmain();'
    assert run_tsuc(source) == '1 and 2'

def test_interpolation_pure_run(run_tsuc):
    # 纯插值串以空串开头拼接，结果必须是 string 类型
    source = '*** main = [] => {\na = 42;\nstandard_output << "${a}";\n};\nmain();'
    assert run_tsuc(source) == '42'

def test_interpolation_adjacent_run(run_tsuc):
    source = '*** main = [] => {\na = 1;\nb = 2;\nstandard_output << "${a}${b}";\n};\nmain();'
    assert run_tsuc(source) == '12'

def test_interpolation_expression_run(run_tsuc):
    # 花括号内是完整表达式
    source = '*** main = [] => {\na = 1;\nb = 2;\nstandard_output << "${a + b}";\n};\nmain();'
    assert run_tsuc(source) == '3'

def test_interpolation_function_call_run(run_tsuc):
    source = '*** main = [] => {\ndouble = [*n] => { return n * 2; };\nstandard_output << "${double(21)}";\n};\nmain();'
    assert run_tsuc(source) == '42'

def test_interpolation_mixed_types_run(run_tsuc):
    # int 与 string 混合：string.addition 对任意值转字符串
    source = '*** main = [] => {\na = 42;\nb = "!";\nstandard_output << "x${a}${b}";\n};\nmain();'
    assert run_tsuc(source) == 'x42!'

def test_interpolation_single_quote_run(run_tsuc):
    # 单引号串同样插值
    source = "*** main = [] => {\na = 7;\nstandard_output << 'n=${a}';\n};\nmain();"
    assert run_tsuc(source) == 'n=7'

def test_interpolation_nested_braces_run(run_tsuc):
    # 表达式内的花括号（字典字面量）按深度配对，不提前结束插值
    source = '*** main = [] => {\na = 1;\nstandard_output << "${ {a: 5}[a] }";\n};\nmain();'
    assert run_tsuc(source) == '5'

def test_interpolation_brackets_run(run_tsuc):
    # 方括号在字符串里是普通字符，插值表达式里再用也不需转义
    source = '*** main = [] => {\na = [1, 2];\nstandard_output << "a[0]=${a[0]}";\n};\nmain();'
    assert run_tsuc(source) == 'a[0]=1'

def test_interpolation_escaped_dollar_run(run_tsuc):
    # \$ 输出字面 $，整段不插入
    source = '*** main = [] => {\na = 1;\nstandard_output << "\\${a}";\n};\nmain();'
    assert run_tsuc(source) == '${a}'

def test_interpolation_escaped_brackets_run(run_tsuc):
    # \[ 与 \] 仍输出字面方括号，兼容旧写法
    source = '*** main = [] => {\nstandard_output << "\\[a\\]";\n};\nmain();'
    assert run_tsuc(source) == '[a]'

def test_interpolation_escaped_braces_run(run_tsuc):
    # \{ 与 \} 仍输出字面花括号，兼容旧写法
    source = '*** main = [] => {\nstandard_output << "\\{a\\}";\n};\nmain();'
    assert run_tsuc(source) == '{a}'

# ${ 与 } 不配对时不插入，整段按字面文本原样输出
@pytest.mark.parametrize(
    'literal, expect',
    [
        ('${', '${'),
        ('${a', '${a'),
        ('${a + b', '${a + b'),
        ('x${y', 'x${y'),
        ('$', '$'),
        ('$ {a}', '$ {a}'),
        ('price=$${', 'price=$${')
    ]
)
def test_unmatched_insertion_literal(run_tsuc, literal, expect):
    source = f'*** main = [] => {{\na = 1;\nb = 2;\nstandard_output << "{literal}";\n}};\nmain();'
    assert run_tsuc(source) == expect

def test_interpolation_trailing_brace_run(run_tsuc):
    # 插值后的裸 } 原样输出
    source = '*** main = [] => {\na = 5;\nstandard_output << "${a}}";\n};\nmain();'
    assert run_tsuc(source) == '5}'

def test_interpolation_escaped_newline_run(run_tsuc):
    # 非插值符转义原样保留
    source = '*** main = [] => {\nstandard_output << "a\\nb";\n};\nmain();'
    assert run_tsuc(source) == 'a\nb'

def test_interpolation_named_escape_run(run_tsuc):
    # \N{名称} 的花括号属于转义本身，不会被当作插值
    source = '*** main = [] => {\na = "值";\nstandard_output << "${a}\\N{CJK UNIFIED IDEOGRAPH-4E2D}";\n};\nmain();'
    assert run_tsuc(source) == '值中'

def test_interpolation_empty_expr_error():
    from errors import tanex_script_error

    with pytest.raises(tanex_script_error):
        _ast('x = "${}";', exit_on_error = False)

def test_interpolation_import_path_run(tmp_path, run_tsuc):
    # 用户核心场景：插值字符串作为 import 路径（运行时求值）
    lib = tmp_path / 'hello_world.tsuc'
    lib.write_text('*** msg = "hi";', encoding = 'utf-8')
    dir_path = str(tmp_path).replace('\\', '/')
    source = f'*** main = [] => {{\n# 插值路径作为 import 动态路径（运行时求值） #;\np = "{dir_path}";\nimport "${{p}}/hello_world.tsuc" = *hw;\nstandard_output << hw.msg;\n}};\nmain();'
    assert run_tsuc(source).strip().endswith('hi')
