import os

def _path(tmp_path):
    return str(tmp_path).replace('\\', '/')

def test_time_module(run_tsuc):
    source = 'import "standard" = *std; std.print_line(std.time.timestamp() > 0); std.print_line(std.time.format_time(0, "%Y"));'
    assert run_tsuc(source) == 'true\n1970\n'

def test_fs_round_trip(run_tsuc, tmp_path):
    path = _path(tmp_path) + '/hello.txt'
    source = (
        'import "standard" = *std; '
        'std.file_system.write_text("' + path + '", "hello"); '
        'std.print_line(std.file_system.read_text("' + path + '")); '
        'std.file_system.append_text("' + path + '", " world"); '
        'std.print_line(std.file_system.read_text("' + path + '")); '
        'std.print_line(std.file_system.size("' + path + '"), false); '
        'std.print_line(std.file_system.base_name("' + path + '")); '
        'std.print_line(std.file_system.extension("' + path + '")); '
        'std.file_system.remove("' + path + '"); '
        'std.print_line(std.file_system.exists("' + path + '"));'
    )
    assert run_tsuc(source) == 'hello\nhello world\n11\nhello.txt\n.txt\nfalse\n'

def test_security_module(run_tsuc):
    source = 'import "standard" = *std; std.print_line(std.security.hash("abc")); std.print_line(std.security.compare_digest("a", "a")); * n = std.security.random_integer(5, 10); std.print_line(n >= 5 && n < 10); std.print_line(std.security.uuid().data.size, false);'
    output = run_tsuc(source).splitlines()
    assert output[0] == 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'
    assert output[1] == 'true'
    assert output[2] == 'true'
    assert output[3] == '36'

def test_unicode_module(run_tsuc):
    source = 'import "standard" = *std; std.print_line(std.unicode.upper("héllo")); std.print_line(std.unicode.lower("HÉLLO")); * data = std.unicode.utf_encode("中"); std.print_line(data.size, false); std.print_line(std.unicode.utf_decode(data));'
    assert run_tsuc(source) == 'HÉLLO\nhéllo\n3\n中\n'

def test_regex_module(run_tsuc):
    source = 'import "standard" = *std; * m = std.regular_expression.search("\\[a-z\\]+", "abc123"); std.print_line(m["text"]); std.print_line(m["start"], false); std.print_line(std.regular_expression.is_match("^a", "abc")); std.print_line(std.regular_expression.sub("\\[0-9\\]", "#", "a1b2")); std.print_line(std.regular_expression.split("\\[,;\\]", "a,b;c")[2]);'
    assert run_tsuc(source) == 'abc\n0\ntrue\na#b#\nc\n'

def test_text_module(run_tsuc):
    source = 'import "standard" = *std; std.print_line(std.text.trim("  hi  ")); std.print_line(std.text.starts_with("hello", "he")); std.print_line(std.text.ends_with("hello", "lo")); std.print_line(std.text.index_of("abcabc", "bc"), false); std.print_line(std.text.replace("a-b-a", "a", "X")); std.print_line(std.text.repeat("ab", 3)); std.print_line(std.text.pad_left("7", 3, "0")); std.print_line(std.text.count_of("abab", "ab"), false); std.print_line(std.text.to_number("3.14"));'
    assert run_tsuc(source) == 'hi\ntrue\ntrue\n1\nX-b-X\nababab\n007\n2\n3.14\n'

def test_serialization_module(run_tsuc):
    source = 'import "standard" = *std; std.print_line(std.serialization.csv_encode([["a", "b,c"], ["x", "y"]])); * rows = std.serialization.csv_decode("a,b\\n1,2\\n"); std.print_line(rows[1][1]); std.print_line(std.serialization.url_encode("a b"));'
    assert run_tsuc(source) == 'a,"b,c"\nx,y\n\n2\na%20b\n'

def test_maths_ext_module(run_tsuc):
    source = 'import "standard" = *std; std.print_line(std.maths.unary("sqrt", 9)); std.print_line(std.maths.floor(number{2, 9}), false); std.print_line(std.maths.ceil(number{2, 1}), false); std.print_line(std.maths.round_number(number{2, 345}, 2));'
    assert run_tsuc(source) == '3\n2\n3\n2.35\n'

def test_concurrency_module(run_tsuc):
    source = 'import "standard" = *std; std.print_line(std.concurrency.cpu_count() > 0); * doubled = std.concurrency.parallel_map([*x] => { $ x * 2; }, [1, 2, 3], 2); std.print_line(doubled[0], false); std.print_line(doubled[2], false);'
    assert run_tsuc(source) == 'true\n2\n6\n'

def test_test_module(run_tsuc):
    source = (
        'import "standard" = *std; '
        '* cases = [["pass", [] => { std.test.assert_true(true); }], '
        '["fail", [] => { std.test.assert_equal(1, 2); }], '
        '["raise", [] => { std.test.assert_raises([] => { <- error{"boom"}; }); }]]; '
        '* result = std.test.run(cases); '
        'std.print_line(result["passed"], false); '
        'std.print_line(result["failed"], false); '
        'std.print_line(result["total"], false);'
    )
    assert run_tsuc(source) == '2\n1\n3\n'

def test_submodule_path_import(run_tsuc):
    source = 'import "standard" = *std; import "standard/time" = *t; import "standard/text" = *x; std.print_line(x.trim("  ok  ")); std.print_line(t.timestamp() > 0);'
    assert run_tsuc(source) == 'ok\ntrue\n'

def test_full_name_modules(run_tsuc):
    source = (
        'import "standard" = *std; '
        'import "standard/file_system" = *file_system; '
        'import "standard/regular_expression" = *regular_expression; '
        'import "standard/maths" = *maths; '
        'std.print_line(regular_expression.is_match("^a", "abc")); '
        'std.print_line(file_system.base_name("/a/b.txt")); '
        'std.print_line(maths.unary("sqrt", 9)); '
        'std.print_line(maths.maths_constant("pi") > number{3, 14});'
    )
    assert run_tsuc(source) == 'true\nb.txt\n3\ntrue\n'
