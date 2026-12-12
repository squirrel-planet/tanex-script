# delete 运算符 + free 成员机制回归测试
# 语义：delete x / delete a.b / delete arr[0]；引用只删自身；free 自动"删全"

import pytest

from runtime.interpreter import runtime_error

def test_delete_local_var_then_undefined(run_tsuc):
    # 删除普通变量后标识符消失，再次访问报未定义
    source = 'a = 42;\ndelete a;\nstandard_output << /(a);'
    with pytest.raises(runtime_error):
        run_tsuc(source)

def test_delete_local_var_member_kept_sibling(run_tsuc):
    # 删除成员只删该成员，兄弟成员保留
    source = '*** obj = type_type{};\n*** obj.x = 9;\n*** obj.y = 5;\ndelete obj.x;\nstandard_output << obj.y;'
    assert run_tsuc(source) == '\x05'

def test_delete_const_ok(run_tsuc):
    # 常量允许 delete
    source = '*** k = 7;\ndelete k;\nstandard_output << "ok";'
    assert run_tsuc(source) == 'ok'

def test_delete_subscript(run_tsuc):
    # 下标走 index 定位再删
    source = '*** lst = [1, 2, 3];\nstandard_output << lst[0];\ndelete lst[0];\nstandard_output << "ok";'
    assert run_tsuc(source) == '\x01ok'

def test_delete_ref_keeps_target(run_tsuc):
    # 引用变量 delete：只解绑 x 标识符 + 删自己 cell，目标 y 及空间不动
    source = '*** target = 5;\n*** ref = *target;\ndelete ref;\nstandard_output << target;'
    assert run_tsuc(source) == '\x05'

def test_delete_ref_after_ref_undefined(run_tsuc):
    # 引用标识符删除后再访问报未定义
    source = '*** target = 5;\n*** ref = *target;\ndelete ref;\nstandard_output << /(ref);'
    with pytest.raises(runtime_error):
        run_tsuc(source)

def test_delete_free_auto_called(run_tsuc):
    # 有 free 成员时自动调用（用共享对象成员验证），再解绑
    source = '*** flag = type_type{};\nflag.value = 0;\n*** box = type_type{};\n*** box.free = [**self] => { flag.value = 1; };\n*** b = box{};\ndelete b;\nstandard_output << flag.value;'
    assert run_tsuc(source) == '\x01'

def test_delete_renounce_no_longer_called(run_tsuc):
    # 不兼容旧写法：只有 renounce 时不再触发钩子（标志保持 0），delete 仍正常解绑
    source = '*** flag = type_type{};\nflag.value = 0;\n*** box = type_type{};\n*** box.renounce = [**self] => { flag.value = 1; };\n*** b = box{};\ndelete b;\nstandard_output << flag.value;'
    assert run_tsuc(source) == '\x00'
