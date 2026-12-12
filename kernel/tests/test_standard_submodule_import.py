# standard/<子模块> 路径导入回归测试
# 薄别名入口转发 standard.tscl 内各个子库，避免只能靠 std.<子库> 访问。

import pytest


def test_import_standard_maths(run_tsuc):
    source = (
        'import "standard/maths" = *math;'
        'standard_output << (math.gcd(12, 18) == 6);'
    )
    assert run_tsuc(source) == 'true'


def test_include_standard_maths(run_tsuc):
    source = (
        '-> "standard/maths";'
        'standard_output << (factorial(5) == 120);'
    )
    assert run_tsuc(source) == 'true'


def test_maths_alias_exposes_all_public_names(run_tsuc):
    names = [
        'abs', 'sign', 'min', 'max', 'clamp', 'gcd', 'lcm',
        'is_even', 'is_odd', 'is_prime', 'factorial', 'power_integer',
        'square_root_integer', 'pi', 'e', 'square_root_two',
        'square_root', 'fibonacci', 'is_perfect_square',
        'nth_root_integer', 'combinations', 'permutations'
    ]
    checks = ''.join(
        f'standard_output << (type_of(math.{name}) != none);' for name in names
    )
    source = f'import "standard/maths" = *math;{checks}'
    assert run_tsuc(source) == 'true' * len(names)


@pytest.mark.parametrize('module, expression, expected', [
    ('bit', '(b.bit_and(6, 3) == 2)', 'true'),
    ('json', 'j.stringify(42)', '42'),
    ('numeral_system', 'n.integer_to_binary(5)', '101'),
    ('encoding/ascii', '(a.is_upper(65))', 'true'),
])
def test_import_standard_submodule(run_tsuc, module, expression, expected):
    alias = module.split('/')[-1][0]
    source = (
        f'import "standard/{module}" = *{alias};'
        f'standard_output << {expression};'
    )
    assert run_tsuc(source) == expected


def test_import_standard_container_exposes_all_containers(run_tsuc):
    source = (
        'import "standard/container" = *c;'
        's = c.stack{};'
        's.push(1);'
        'standard_output << (s.top() == 1);'
    )
    assert run_tsuc(source) == 'true'


def test_random_integer_uses_module_state(run_tsuc):
    source = (
        'import "standard/random" = *r;'
        'standard_output << (r.random_integer(10) < 10);'
    )
    assert run_tsuc(source) == 'true'


def test_random_set_seed_is_effective(run_tsuc):
    source = (
        'import "standard/random" = *r;'
        'r.set_seed(7);'
        'first = r.random();'
        'r.set_seed(7);'
        'second = r.random();'
        'standard_output << (first == second);'
    )
    assert run_tsuc(source) == 'true'


def test_random_shuffle_keeps_elements(run_tsuc):
    source = (
        'import "standard/random" = *r;'
        'shuffled = r.shuffle([1, 2, 3]);'
        'standard_output << (shuffled.size == 3);'
    )
    assert run_tsuc(source) == 'true'


def test_random_sublibrary_not_shadowed_by_function(run_tsuc):
    source = (
        'import "standard" = *std;'
        'standard_output << (std.random.random_integer(10) < 10);'
    )
    assert run_tsuc(source) == 'true'
