# 定类声明回归测试
# 语法：[声明符] 名字 : 类型 [= 表达式];
# 语义：类型约束挂在存储单元上，声明后任何写入都要命中声明类型；
#       类型严格比较（integer 与 number 不互认），联合类型按列表声明。

import pytest

from compile.main import compile_source
from compile.ast_io import parse_compiled
from runtime.interpreter import runtime_error

type_mismatch = '类型不匹配'
redeclare_type = '需先 delete 再声明'

def test_declarator_kept(run_tsuc):
    assert run_tsuc('* my_var: integer = 65;\nstandard_output << my_var;') == 'A'

def test_declarator_omitted(run_tsuc):
    source = 'other_var: string = "123";\nstandard_output << other_var;'
    assert run_tsuc(source) == '123'

def test_space_before_colon(run_tsuc):
    assert run_tsuc('* x : integer = 66;\nstandard_output << x;') == 'B'

def test_reassign_same_type(run_tsuc):
    source = '* x: integer = 1;\nx = 67;\nstandard_output << x;'
    assert run_tsuc(source) == 'C'

def test_initializer_type_mismatch(run_tsuc):
    with pytest.raises(runtime_error, match = type_mismatch):
        run_tsuc('x: integer = "abc";')

def test_reassign_type_mismatch(run_tsuc):
    with pytest.raises(runtime_error, match = type_mismatch):
        run_tsuc('x: integer = 1;\nx = "abc";')

def test_compound_assign_keeps_type(run_tsuc):
    source = 'x: integer = 1;\nx += 1;\nstandard_output << x;'
    assert run_tsuc(source) == '\x02'

def test_compound_assign_with_wrong_operand_rejected(run_tsuc):
    # 复合赋值先做运算，运算阶段就会因类型不符报错，不会把异类值写进定类单元
    with pytest.raises(runtime_error):
        run_tsuc('x: integer = 1;\nx += "abc";')

def test_integer_and_number_not_interchangeable(run_tsuc):
    with pytest.raises(runtime_error, match = type_mismatch):
        run_tsuc('x: integer = 1.5;')
    with pytest.raises(runtime_error, match = type_mismatch):
        run_tsuc('x: number = 1;')

def test_number_declaration_accepts_number(run_tsuc):
    source = 'x: number = 1.5;\nstandard_output << "ok";'
    assert run_tsuc(source) == 'ok'

def test_union_type(run_tsuc):
    source = 'x: [integer, string] = 1;\nx = "a";\nstandard_output << x;'
    assert run_tsuc(source) == 'a'

def test_union_type_rejects_other_type(run_tsuc):
    with pytest.raises(runtime_error, match = type_mismatch):
        run_tsuc('x: [integer, string] = 1.5;')

def test_unknown_type(run_tsuc):
    with pytest.raises(runtime_error, match = '类型未定义'):
        run_tsuc('x: no_such_type = 1;')

def test_annotation_must_be_type(run_tsuc):
    with pytest.raises(runtime_error, match = '类型标注必须是类型'):
        run_tsuc('*** not_a_type = 1;\nx: not_a_type = 1;')

def test_declaration_without_initializer(run_tsuc):
    source = 'x: integer;\nx = 68;\nstandard_output << x;'
    assert run_tsuc(source) == 'D'

def test_declaration_without_initializer_checks_later_write(run_tsuc):
    with pytest.raises(runtime_error, match = type_mismatch):
        run_tsuc('x: integer;\nx = "abc";')

def test_const_declaration(run_tsuc):
    assert run_tsuc('*** C: integer = 72;\nstandard_output << C;') == 'H'

def test_const_declaration_is_readonly(run_tsuc):
    with pytest.raises(Exception, match = '常量不可修改'):
        run_tsuc('*** C: integer = 72;\nC = 73;')

def test_typed_ref_binds_value(run_tsuc):
    source = '* my_var: integer = 1;\n** sth: integer = my_var;\nstandard_output << /sth;'
    assert run_tsuc(source) == '\x01'

def test_typed_ref_type_mismatch(run_tsuc):
    source = '* my_var: integer = 1;\n** sth: string = my_var;'
    with pytest.raises(runtime_error, match = type_mismatch):
        run_tsuc(source)

def test_typed_ref_deref_write_checked(run_tsuc):
    source = '* v = 1;\n** r: integer = /*v;\n/r = "abc";'
    with pytest.raises(runtime_error, match = type_mismatch):
        run_tsuc(source)

def test_typed_ref_deref_write_applies(run_tsuc):
    source = '* v = 1;\n** r: integer = /*v;\n/r = 69;\nstandard_output << v;'
    assert run_tsuc(source) == 'E'

def test_typed_ref_requires_target(run_tsuc):
    with pytest.raises(runtime_error, match = '必须给出绑定目标'):
        run_tsuc('** r: string;')

def test_redeclare_with_other_type_rejected(run_tsuc):
    with pytest.raises(runtime_error, match = redeclare_type):
        run_tsuc('x: integer = 1;\nx: string = "abc";')

def test_redeclare_with_same_type_allowed(run_tsuc):
    source = 'x: integer = 1;\nx: integer = 70;\nstandard_output << x;'
    assert run_tsuc(source) == 'F'

def test_delete_then_redeclare(run_tsuc):
    source = 'x: integer = 1;\ndelete x;\nx: string = "ok";\nstandard_output << x;'
    assert run_tsuc(source) == 'ok'

def test_declaration_as_first_statement_of_function_body(run_tsuc):
    source = '*** f = [] => { y: integer = 66; standard_output << y; };\nf();'
    assert run_tsuc(source) == 'B'

def test_declaration_as_first_statement_of_bare_block(run_tsuc):
    source = '*** f = [] => { * y: integer = 66; standard_output << y; };\nf();'
    assert run_tsuc(source) == 'B'

def test_dict_literal_not_broken(run_tsuc):
    source = '* d = {"k": "v"};\nstandard_output << d["k"];'
    assert run_tsuc(source) == 'v'

def test_ternary_not_broken(run_tsuc):
    source = '* a = 1;\nstandard_output << (a == 1 ? "y" : "n");'
    assert run_tsuc(source) == 'y'

def test_declaration_as_bracket_expression(run_tsuc):
    source = '(* s: integer = 65);\nstandard_output << s;'
    assert run_tsuc(source) == 'A'

def test_lambda_typed_param_expression_form(run_tsuc):
    source = '* f = [* s: integer] => { $ s + 1; };\nstandard_output << f(65);'
    assert run_tsuc(source) == 'B'

def test_address_value_as_lambda_param(run_tsuc):
    source = 'a = &1:integer;\na = a[0];\nfunc = [a] => {};\nstandard_output << "ok";'
    assert run_tsuc(source) == 'ok'

def test_ast_shape():
    ast = parse_compiled(compile_source('* my_var: integer = 1;', 'main.tsuc'))
    node = ast['Tanex Script'][0]
    assert list(node) == ['typed_declaration']
    info = node['typed_declaration']
    assert info['declarator'] == '*'
    assert info['name'] == 'my_var'
    assert info['type']['name']['value'] == 'integer'
    assert info['value']['integer']['value'] == '1'
    assert info['pos'] == [1, 1]

def test_ast_shape_without_initializer():
    ast = parse_compiled(compile_source('x: [integer, string];', 'main.tsuc'))
    info = ast['Tanex Script'][0]['typed_declaration']
    assert info['declarator'] == ''
    assert info['value'] is None
    items = info['type']['list']['items']
    assert [item['name']['value'] for item in items] == ['integer', 'string']

def test_parse_error_when_annotation_items_are_not_names():
    with pytest.raises(Exception, match = '类型标注必须是类型名或匹配器'):
        compile_source('x: [1] = 1;', 'main.tsuc', exit_on_error = False)

def test_parse_error_when_annotation_is_empty():
    with pytest.raises(Exception, match = '类型标注不能为空'):
        compile_source('x: [] = 1;', 'main.tsuc', exit_on_error = False)
