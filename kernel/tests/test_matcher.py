# 匹配器回归测试
# 语法：类型名(值...) 调用类型的 match 特殊成员，返回 boolean；
#       matcher_of(类型, 参数...) 在普通表达式中构造嵌套匹配器；
#       match_value(值, 匹配器) 执行匹配判定。
# 定类声明中的类型标注支持：类型名、多类型列表、嵌套匹配器、混合列表。

import pytest

from runtime.interpreter import runtime_error

type_mismatch = '类型不匹配'


# ---- 1. 类型名(值) 作为匹配检查，返回 boolean ----

def test_integer_match_true(run_tsuc):
    assert run_tsuc('standard_output << integer(1);') == 'true'

def test_integer_match_false(run_tsuc):
    assert run_tsuc('standard_output << integer(1.5);') == 'false'

def test_string_match_true(run_tsuc):
    assert run_tsuc('standard_output << string("abc");') == 'true'

def test_string_match_false(run_tsuc):
    assert run_tsuc('standard_output << string(1);') == 'false'

def test_list_match_true(run_tsuc):
    assert run_tsuc('standard_output << list([1]);') == 'true'

def test_list_match_false(run_tsuc):
    assert run_tsuc('standard_output << list(1);') == 'false'


# ---- 2. match_value 内置函数 ----

def test_match_value_bare_type_true(run_tsuc):
    assert run_tsuc('standard_output << match_value(1, integer);') == 'true'

def test_match_value_bare_type_false(run_tsuc):
    assert run_tsuc('standard_output << match_value("a", integer);') == 'false'

def test_match_value_none_wildcard(run_tsuc):
    assert run_tsuc('standard_output << match_value(1, none);') == 'true'


# ---- 3. matcher_of 内置函数（普通表达式中构造嵌套匹配器）----

def test_matcher_of_basic(run_tsuc):
    source = 'standard_output << match_value([1], matcher_of(list, integer));'
    assert run_tsuc(source) == 'true'

def test_matcher_of_basic_false(run_tsuc):
    source = 'standard_output << match_value(["a"], matcher_of(list, integer));'
    assert run_tsuc(source) == 'false'

def test_matcher_of_nested(run_tsuc):
    source = 'standard_output << match_value([["a"]], matcher_of(list, matcher_of(list, string)));'
    assert run_tsuc(source) == 'true'

def test_matcher_of_nested_false(run_tsuc):
    source = 'standard_output << match_value([[1]], matcher_of(list, matcher_of(list, string)));'
    assert run_tsuc(source) == 'false'

def test_matcher_of_union(run_tsuc):
    source = 'standard_output << match_value([1], matcher_of(list, [integer, string]));'
    assert run_tsuc(source) == 'true'

def test_matcher_of_union_false(run_tsuc):
    source = 'standard_output << match_value([1.5], matcher_of(list, [integer, string]));'
    assert run_tsuc(source) == 'false'

def test_matcher_of_requires_type(run_tsuc):
    with pytest.raises(runtime_error, match = '必须是类型'):
        run_tsuc('standard_output << matcher_of(1, integer);')


# ---- 4. 定类声明中的匹配器 ----

def test_typed_list_of_string(run_tsuc):
    source = "a: list(string) = [\"Hello\", 'World'];\nstandard_output << \"ok\";"
    assert run_tsuc(source) == 'ok'

def test_typed_list_of_string_reject(run_tsuc):
    with pytest.raises(runtime_error, match = type_mismatch):
        run_tsuc('a: list(string) = ["a", 1];')

def test_typed_list_union(run_tsuc):
    source = 'a: list([string, integer]) = ["x", 1];\nstandard_output << "ok";'
    assert run_tsuc(source) == 'ok'

def test_typed_list_union_reject(run_tsuc):
    with pytest.raises(runtime_error, match = type_mismatch):
        run_tsuc('a: list([string, integer]) = ["x", 1.5];')

def test_typed_nested_matcher(run_tsuc):
    source = 'a: list(list(string)) = [["x"]];\nstandard_output << "ok";'
    assert run_tsuc(source) == 'ok'

def test_typed_nested_matcher_reject(run_tsuc):
    with pytest.raises(runtime_error, match = type_mismatch):
        run_tsuc('a: list(list(string)) = [[1]];')

def test_typed_mixed_list(run_tsuc):
    source = 'a: [string, list(integer)] = [1];\nstandard_output << "ok";'
    assert run_tsuc(source) == 'ok'

def test_typed_mixed_list_reject(run_tsuc):
    with pytest.raises(runtime_error, match = type_mismatch):
        run_tsuc('a: [string, list(integer)] = 1.5;')

def test_typed_matcher_reassign(run_tsuc):
    source = 'a: list(string) = ["x"];\na = ["y", "z"];\nstandard_output << "ok";'
    assert run_tsuc(source) == 'ok'

def test_typed_matcher_reassign_reject(run_tsuc):
    with pytest.raises(runtime_error, match = type_mismatch):
        run_tsuc('a: list(string) = ["x"];\na = [1];')


# ---- 5. 无 match 成员时回退精确类型检查 ----

def test_fallback_custom_type_ok(run_tsuc):
    source = '*** MyType = type_type{};\n*** obj = MyType{};\nx: MyType = obj;\nstandard_output << "ok";'
    assert run_tsuc(source) == 'ok'

def test_fallback_custom_type_reject(run_tsuc):
    with pytest.raises(runtime_error, match = type_mismatch):
        run_tsuc('*** MyType = type_type{};\nx: MyType = 1;')

def test_fallback_custom_match_value(run_tsuc):
    source = '*** MyType = type_type{};\n*** obj = MyType{};\nstandard_output << match_value(obj, MyType);'
    assert run_tsuc(source) == 'true'
