# 裸数字、单引号字符串与反引号特殊数字语法测试

import pytest

def test_bare_integer_stays_integer(run_tsuc):
    source = 'standard_output << (type_of(18) == integer);'
    assert run_tsuc(source) == 'true'

def test_bare_decimal_is_number(run_tsuc):
    source = 'a = 1.8;standard_output << (type_of(a) == number);standard_output << (a == 1.8);'
    assert run_tsuc(source) == 'truetrue'

def test_bare_decimal_arithmetic(run_tsuc):
    source = 'standard_output << (1.8 + 2.2 == 4.0);'
    assert run_tsuc(source) == 'true'

def test_negative_bare_decimal(run_tsuc):
    source = 'standard_output << (-1.5 == -1.5);'
    assert run_tsuc(source) == 'true'

def test_single_quote_is_string(run_tsuc):
    source = "standard_output << (type_of('1.8') == string);standard_output << '1.8';"
    assert run_tsuc(source) == 'true1.8'

def test_single_quote_escape_newline(run_tsuc):
    source = "standard_output << 'a\\nb';"
    assert run_tsuc(source) == 'a\nb'

def test_single_quote_escape_quote(run_tsuc):
    source = "standard_output << 'a\\'b';"
    assert run_tsuc(source) == "a'b"

def test_single_quote_interpolation(run_tsuc):
    source = "a = 5;standard_output << 'value=${a}';"
    assert run_tsuc(source) == 'value=5'

def test_single_quote_cannot_span_lines(run_tsuc):
    with pytest.raises(SystemExit):
        run_tsuc("a = 'x\ny';")

def test_single_quote_cannot_continue_lines(run_tsuc):
    with pytest.raises(SystemExit):
        run_tsuc("a = 'x\\\ny';")

def test_backtick_hex_integer(run_tsuc):
    source = 'a = `0x9178`;standard_output << (type_of(a) == integer);standard_output << (a == 37240);'
    assert run_tsuc(source) == 'truetrue'

def test_backtick_hex_uppercase(run_tsuc):
    source = 'standard_output << (`0XFF` == 255);'
    assert run_tsuc(source) == 'true'

def test_backtick_binary_integer(run_tsuc):
    source = 'a = `0b1010`;standard_output << (type_of(a) == integer);standard_output << (a == 10);'
    assert run_tsuc(source) == 'truetrue'

def test_backtick_octal_integer(run_tsuc):
    source = 'a = `0o17`;standard_output << (type_of(a) == integer);standard_output << (a == 15);'
    assert run_tsuc(source) == 'truetrue'

def test_backtick_explicit_decimal_integer(run_tsuc):
    source = 'a = `0d123`;standard_output << (type_of(a) == integer);standard_output << (a == 123);'
    assert run_tsuc(source) == 'truetrue'

def test_backtick_prefixed_negative(run_tsuc):
    source = 'standard_output << (`-0b1010` == -10);standard_output << (`+0d42` == 42);'
    assert run_tsuc(source) == 'truetrue'

def test_backtick_scientific_positive(run_tsuc):
    source = 'a = `1e8`;standard_output << (type_of(a) == number);standard_output << (a == 100000000);'
    assert run_tsuc(source) == 'truetrue'

def test_backtick_scientific_negative_exponent(run_tsuc):
    source = 'standard_output << (`1.25e-3` == 0.00125);standard_output << `1.25e-3`;'
    assert run_tsuc(source) == 'true0.00125'

def test_backtick_scientific_output_integer_part(run_tsuc):
    source = 'standard_output << `1.5e2`;'
    assert run_tsuc(source) == '150'

def test_backtick_with_sign(run_tsuc):
    source = 'standard_output << (`-0x10` == -16);standard_output << (`-2e2` == -200);'
    assert run_tsuc(source) == 'truetrue'

def test_backtick_invalid_format_rejected(run_tsuc):
    with pytest.raises(SystemExit):
        run_tsuc('a = `123`;')

def test_backtick_expression_rejected(run_tsuc):
    with pytest.raises(SystemExit):
        run_tsuc('a = `1e8+5`;')

def test_addition_outside_backtick(run_tsuc):
    source = 'standard_output << (`1e8` + 5);'
    assert run_tsuc(source) == '100000005'

def test_backtick_invalid_hex_rejected(run_tsuc):
    with pytest.raises(SystemExit):
        run_tsuc('a = `0xZZ`;')

def test_backtick_0a_rejected(run_tsuc):
    with pytest.raises(SystemExit):
        run_tsuc('a = `0a123`;')

def test_backtick_cannot_span_lines(run_tsuc):
    with pytest.raises(SystemExit):
        run_tsuc('a = `1e\n8`;')

def test_fraction_without_integer_part_rejected(run_tsuc):
    with pytest.raises(SystemExit):
        run_tsuc('a = .5;')

def test_fraction_without_digits_rejected(run_tsuc):
    with pytest.raises(SystemExit):
        run_tsuc('a = 5.;')

def test_member_access_on_integer_not_affected(run_tsuc):
    source = 'standard_output << ([1, 2].size == 2);'
    assert run_tsuc(source) == 'true'
