# 引导库类型文件级 readonly 回归测试
# 语义：引导库类型（list/string/integer 等）的成员由引导库文件独占，
#       外部文件不可改写其方法成员与 readonly 名单本身；
#       实例的数据成员仍可写；本文件定义的子类型可覆盖继承来的方法。

import pytest

from runtime.interpreter import runtime_error

def test_external_cannot_rewrite_bootstrap_type_method(run_tsuc):
    # 外部文件改写 list.append 被拒
    source = 'list.append = [*self] => { return 1; };\nstandard_output << "ok";'
    with pytest.raises(runtime_error, match = '成员外部只读'):
        run_tsuc(source)

def test_external_cannot_rewrite_string_method(run_tsuc):
    # 外部文件改写 string.index 被拒
    source = 'string.index = [*self, *i] => { return 0; };\nstandard_output << "ok";'
    with pytest.raises(runtime_error, match = '成员外部只读'):
        run_tsuc(source)

def test_external_cannot_disable_readonly_list(run_tsuc):
    # 不允许外部清空 readonly 名单绕过保护
    source = 'list.readonly = [];\nstandard_output << "ok";'
    with pytest.raises(runtime_error, match = '成员外部只读'):
        run_tsuc(source)

def test_external_cannot_rewrite_instance_method_member(run_tsuc):
    # 实例上的方法名成员同样受保护
    source = 'l = list{};\nl.append = 9;\nstandard_output << "ok";'
    with pytest.raises(runtime_error, match = '成员外部只读'):
        run_tsuc(source)

def test_external_can_write_instance_data_member(run_tsuc):
    # 数据成员（head 等非 readonly 名单成员）仍可写
    source = 'l = list{};\nl.head = 9;\nstandard_output << "ok";'
    assert run_tsuc(source) == 'ok'

def test_local_subtype_can_override_inherited_method(run_tsuc):
    # 本文件定义的子类型可覆盖从引导类型继承的方法
    source = 'my_exit = type_type{exit};\nmy_exit.initialize = [**self, [*c, integer, 0]] => { self.exit_code = c; };\nstandard_output << "ok";'
    assert run_tsuc(source) == 'ok'
