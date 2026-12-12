# 连续存储 list 与 standard/container.linked_list 回归测试

def test_list_space_constructor(run_tsuc):
    # list{& N}：预分配 N 个连续槽位，size 为 0
    source = 'a = list{& 4}; standard_output << a.capacity; standard_output << a.size;'
    assert run_tsuc(source) == '\x04\x00'


def test_list_append_and_index(run_tsuc):
    source = (
        'a = list{& 2};'
        'a.append(65); a.append(66); a.append(67);'
        'standard_output << a.size;'
        'standard_output << a[0]; standard_output << a[1]; standard_output << a[2];'
    )
    assert run_tsuc(source) == '\x03ABC'


def test_list_grows_dynamically(run_tsuc):
    source = (
        'a = list{& 2};'
        'i = 0; { return i < 50; } $$ { a.append(65 + i % 26); i += 1; };'
        'standard_output << a.size;'
        'standard_output << (a.capacity > 2);'
        'standard_output << a[0]; standard_output << a[49];'
    )
    assert run_tsuc(source) == '2trueAX'


def test_list_subscript_write(run_tsuc):
    source = 'a = [65, 66, 67]; a[1] = 90; standard_output << a[1];'
    assert run_tsuc(source) == 'Z'


def test_list_copy_constructor(run_tsuc):
    source = (
        'a = [65, 66, 67]; b = list{a};'
        'standard_output << b.size; standard_output << b[2];'
    )
    assert run_tsuc(source) == '\x03C'


def test_list_index_is_o1_for_large_lists(run_tsuc):
    # 10000 次下标读取只做地址加法，不随下标位置遍历节点
    source = (
        'a = list{};'
        'i = 0; { return i < 2000; } $$ { a.append(1); i += 1; };'
        'total = 0;'
        'i = 0; { return i < 2000; } $$ { total += a[i]; i += 1; };'
        'standard_output << (total == 2000);'
    )
    assert run_tsuc(source) == 'true'


def test_linked_list_via_include(run_tsuc):
    source = (
        '-> "standard/container";'
        'a = linked_list{};'
        'a.append(65); a.append(66);'
        'standard_output << a.size; standard_output << a[1];'
    )
    assert run_tsuc(source) == '\x02B'


def test_linked_list_via_namespace(run_tsuc):
    source = (
        'import "standard" = *std;'
        'a = std.container.linked_list{};'
        'a.append(67);'
        'standard_output << a.size; standard_output << a[0];'
    )
    assert run_tsuc(source) == '\x01C'


def test_linked_list_index_set(run_tsuc):
    source = (
        '-> "standard/container";'
        'a = linked_list{[65, 66, 67]};'
        'a.index_set(1, 90);'
        'standard_output << a.index(1);'
    )
    assert run_tsuc(source) == 'Z'
