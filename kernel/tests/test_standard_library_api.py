import io
import sys

def test_string_length_and_to_string(run_tsuc):
    source = '-> "standard"; print_line(string_length("hello"), false); print_line(to_string(42)); print_line(to_string(none));'
    assert run_tsuc(source) == '5\n42\nnone\n'

def test_string_substring_upper_and_lower(run_tsuc):
    source = '-> "standard"; print_line(string_substring("hello", 1, 4)); print_line(string_upper("HeLLo")); print_line(string_lower("HeLLo"));'
    assert run_tsuc(source) == 'ell\nHELLO\nhello\n'

def test_string_split_and_join(run_tsuc):
    source = '-> "standard"; * parts = string_split("a,b,c", ","); print_line(parts.size, false); print_line(parts[0]); print_line(parts[1]); print_line(parts[2]); print_line(string_join(["x", "y"], "-"));'
    assert run_tsuc(source) == '3\na\nb\nc\nx-y\n'

def test_list_operations(run_tsuc):
    source = '-> "standard"; print_line(list_map([1, 2, 3], [*x] => { $ x * 2; })[0], false); print_line(list_filter([1, 2, 3, 4], [*x] => { $ x % 2 == 0; }).size, false); print_line(list_reduce([1, 2, 3], [*acc, *x] => { $ acc + x; }, 0), false); print_line(list_find([1, 2, 3], [*x] => { $ x > 1; }), false); print_line(list_reverse([1, 2, 3])[0], false); print_line(list_slice([1, 2, 3, 4], 1, 3)[0], false); print_line(list_contains([1, 2, 3], 2)); print_line(list_sort([3, 1, 2])[0], false); print_line(list_length([1, 2, 3]), false);'
    assert run_tsuc(source) == '2\n2\n6\n2\n3\n2\ntrue\n1\n3\n'

def test_reflection(run_tsuc):
    source = '-> "standard"; print_line(type_name(42)); print_line(type_name("x")); print_line(has_member("x", "data")); print_line(has_member("x", "missing")); print_line(get_member("x", "data").size, false);'
    assert run_tsuc(source) == 'integer\nstring\ntrue\nfalse\n1\n'

def test_control_flow_helpers(run_tsuc):
    source = '-> "standard"; times(2, [] => { print_line(100, false); }); until([] => { $ true; }, [] => { print_line(200, false); }); print_line(retry(3, [] => { <- error{"boom"}; }));'
    assert run_tsuc(source) == '100\n100\nfalse\n'

def test_functional_tools(run_tsuc):
    source = '-> "standard"; print_line(identity(5), false); * five = constant(5); print_line(five(), false); * pipeline = pipe([[*x] => { $ x + 1; }, [*x] => { $ x * 2; }]); print_line(pipeline(5), false);'
    assert run_tsuc(source) == '5\n5\n12\n'

def test_read_line_and_read_all(run_tsuc, monkeypatch):
    monkeypatch.setattr(sys, 'stdin', io.StringIO('hello\nworld\n'))
    source = '-> "standard"; print_line(read_line()); print_line(read_all());'
    assert run_tsuc(source) == 'hello\nworld\n\n'
