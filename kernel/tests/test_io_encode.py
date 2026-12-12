import os

def _path(tmp_path, name):
    return str(tmp_path / name).replace('\\', '/')

def test_io_encode_defaults_to_utf8(run_tsuc, tmp_path):
    path = _path(tmp_path, 'utf8.txt')
    source = (
        '*** f = io{"' + path + '", none, "w"}; '
        'standard_output << ((f.encode == "utf-8") ? "ok" : "bad"); '
        'f << "中"; '
        '*** r = io{"' + path + '", none, "r"}; '
        'r >> * text; '
        'standard_output << ((text == "中") ? "ok" : "bad");'
    )
    assert run_tsuc(source) == 'okok'
    with open(path, 'rb') as f:
        assert f.read() == '中'.encode('utf-8')

def test_io_encode_custom_encoding(run_tsuc, tmp_path):
    path = _path(tmp_path, 'gbk.txt')
    source = (
        '*** f = io{"' + path + '", none, "w", "gbk"}; '
        'f << "中"; '
        '*** r = io{"' + path + '", none, "r", "gbk"}; '
        'r >> * text; '
        'standard_output << ((text == "中") ? "ok" : "bad");'
    )
    assert run_tsuc(source) == 'ok'
    with open(path, 'rb') as f:
        assert f.read() == '中'.encode('gbk')

def test_io_unknown_encoding(run_tsuc, tmp_path):
    path = _path(tmp_path, 'unknown.txt')
    source = (
        '*** f = io{"' + path + '", none, "w", "no-such-codec"}; '
        '* result = (f << "a") | * e : ((type_of(e) == io_error) ? "caught" : "wrong") : "missed"; '
        'standard_output << result;'
    )
    assert run_tsuc(source) == 'caught'

def test_io_encode_is_readonly(run_tsuc, tmp_path):
    path = _path(tmp_path, 'readonly.txt')
    source = (
        '*** f = io{"' + path + '", none, "w"}; '
        '* result = (f.encode = "gbk") | * e : "caught" : "missed"; '
        'standard_output << result;'
    )
    assert run_tsuc(source) == 'caught'

def test_io_binary_integer_round_trip(run_tsuc, tmp_path):
    path = _path(tmp_path, 'bin.dat')
    source = (
        'import "standard" = *std; '
        '*** f = io{"' + path + '", none, "w", ""}; '
        'f << 1; '
        'f << -1; '
        'f << 256; '
        '*** r = io{"' + path + '", none, "r", ""}; '
        'r >> * a; '
        'r >> * b; '
        'r >> * c; '
        'std.print_line(a, false); '
        'std.print_line(b, false); '
        'std.print_line(c, false);'
    )
    assert run_tsuc(source) == '1\n-1\n256\n'
    with open(path, 'rb') as f:
        data = f.read()
    assert data == b''.join((v.to_bytes(8, 'big', signed = True) for v in (1, -1, 256)))

def test_io_binary_rejects_non_integer(run_tsuc, tmp_path):
    path = _path(tmp_path, 'bad.dat')
    source = (
        '*** f = io{"' + path + '", none, "w", ""}; '
        '* result = (f << "abc") | * e : ((type_of(e) == type_error) ? "caught" : "wrong") : "missed"; '
        'standard_output << result;'
    )
    assert run_tsuc(source) == 'caught'
    assert not os.path.exists(path)

def test_io_binary_rejects_out_of_range(run_tsuc, tmp_path):
    path = _path(tmp_path, 'large.dat')
    source = (
        '*** f = io{"' + path + '", none, "w", ""}; '
        '* result = (f << (2 ^ 63)) | * e : ((type_of(e) == value_error) ? "caught" : "wrong") : "missed"; '
        'standard_output << result;'
    )
    assert run_tsuc(source) == 'caught'
    assert not os.path.exists(path)

def test_io_binary_short_read(run_tsuc, tmp_path):
    path = _path(tmp_path, 'short.dat')
    with open(path, 'wb') as f:
        f.write(b'\x00\x01\x02\x03')
    source = (
        '*** r = io{"' + path + '", none, "r", ""}; '
        '* v = 0; '
        '* result = (r >> v) | * e : ((type_of(e) == io_error) ? "caught" : "wrong") : "missed"; '
        'standard_output << result;'
    )
    assert run_tsuc(source) == 'caught'

def test_io_binary_console_rejected(run_tsuc):
    source = (
        '*** f = io{"console", none, "w", ""}; '
        '* result = (f << 1) | * e : ((type_of(e) == io_error) ? "caught" : "wrong") : "missed"; '
        'standard_output << result;'
    )
    assert run_tsuc(source) == 'caught'
