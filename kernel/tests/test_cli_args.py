import os
import sys
import tempfile

sys.path.insert(0, '..')

from cli_args import cli_parse_error, parse_argv

def test_parse_compile_short():
    cfg = parse_argv(['-c', '-f=a.tsuc'])
    assert cfg.compile is True
    assert cfg.file == 'a.tsuc'

def test_parse_compile_long():
    cfg = parse_argv(['--compile', '--file=a.tsuc'])
    assert cfg.compile is True
    assert cfg.file == 'a.tsuc'

def test_parse_run_boundary():
    cfg = parse_argv(['-f=a.tsuc', '-r', 'x', 'y'])
    assert cfg.run is True
    assert cfg.program_args == ['x', 'y']

def test_parse_run_long_boundary():
    cfg = parse_argv(['-f=a.tsuc', '--run', '-c'])
    assert cfg.run is True
    assert cfg.program_args == ['-c']

def test_parse_quiet():
    cfg = parse_argv(['-c', '-f=a.tsuc', '-q'])
    assert cfg.quiet is True

def test_parse_help_alone():
    cfg = parse_argv(['-h'])
    assert cfg.help is True

def test_parse_version_alone():
    cfg = parse_argv(['-v'])
    assert cfg.version is True

def test_help_conflicts():
    try:
        parse_argv(['-h', '-c'])
    except cli_parse_error as e:
        assert '-h 与 -c 冲突' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_version_conflicts():
    try:
        parse_argv(['-v', '-f=a.tsuc'])
    except cli_parse_error as e:
        assert '-v 与 -f 冲突' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_help_version_conflict():
    try:
        parse_argv(['-h', '-v'])
    except cli_parse_error as e:
        assert '-h 与 -v 冲突' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_compile_run_combined():
    # -c 与 -r 可组合：语义为先编译后运行（-r 后无参数时 program_args 为空）
    cfg = parse_argv(['-c', '-f=a.tsuc', '-r'])
    assert cfg.compile is True
    assert cfg.run is True
    assert cfg.program_args == []

def test_duplicate_simple_flag():
    try:
        parse_argv(['-c', '-c'])
    except cli_parse_error as e:
        assert '重复选项: -c' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_duplicate_short_and_long():
    try:
        parse_argv(['-c', '--compile'])
    except cli_parse_error as e:
        assert '重复选项: -c' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_duplicate_run_passthrough():
    # -r 是参数边界，之后的全部 argv 原样透传，不参与重复检测
    cfg = parse_argv(['-f=a.tsuc', '-r', 'a', '-r'])
    assert cfg.run is True
    assert cfg.program_args == ['a', '-r']

def test_no_input_file():
    try:
        parse_argv(['-c'])
    except cli_parse_error as e:
        assert '未提供输入文件' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_nothing_to_do():
    try:
        parse_argv(['-q'])
    except cli_parse_error as e:
        assert '未指定任何操作' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_empty_argv():
    try:
        parse_argv([])
    except cli_parse_error as e:
        assert '未指定任何操作' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_unknown_option():
    try:
        parse_argv(['-z'])
    except cli_parse_error as e:
        assert '未知选项: -z' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def _existing_path(suffix, content = 'standard_output << 65;'):
    d = tempfile.mkdtemp()
    p = os.path.join(d, 'm' + suffix)
    with open(p, 'w', encoding = 'utf-8') as f:
        f.write(content)
    return p

def test_short_command_tsuc():
    p = _existing_path('.tsuc')
    cfg = parse_argv([p])
    assert cfg.short_command is True
    assert cfg.file == p
    assert cfg.compile is True
    assert cfg.run is True
    assert cfg.program_args == []

def test_short_command_tscc_run_only():
    p = _existing_path('.tsuc')
    tscc = p[:-5] + '.tscc'
    with open(tscc, 'w', encoding = 'utf-8') as f:
        f.write('{}')
    cfg = parse_argv([tscc, 'x', '-y'])
    assert cfg.short_command is True
    assert cfg.file == tscc
    assert cfg.compile is False
    assert cfg.run is True
    assert cfg.program_args == ['x', '-y']

def test_short_command_bad_suffix():
    # 首个参数是已存在的文件但后缀不支持，按短命令仍报错
    p = _existing_path('.txt', 'x')
    try:
        parse_argv([p])
    except cli_parse_error as e:
        assert '短命令只接受' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_short_command_nonexistent_is_long_then_error():
    # 首个参数不是已存在的文件 → 按长命令处理，位置参数报错
    try:
        parse_argv(['missing.tsuc'])
    except cli_parse_error as e:
        assert '意外的位置参数' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_long_command_rejects_positional():
    # -c 之后若给位置参数（非 -f 形式），长命令下报错
    try:
        parse_argv(['-c', 'some.tsuc'])
    except cli_parse_error as e:
        assert '意外的位置参数' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_short_command_conflicts_with_file():
    # -f 之后又出现位置参数，长命令下报错
    try:
        parse_argv(['-f=some.tsuc', 'def.tsuc'])
    except cli_parse_error as e:
        assert '意外的位置参数' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_positional_argument_after_compile():
    # 输入文件已指定（-f 之后又出现第二个位置参数）时报错
    try:
        parse_argv(['-f=some.tsuc', 'def.tsuc'])
    except cli_parse_error as e:
        assert '意外的位置参数' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_output_path_short():
    cfg = parse_argv(['-c', '-f=a.tsuc', '-o=out.tscc'])
    assert cfg.output_path == 'out.tscc'

def test_output_path_long():
    cfg = parse_argv(['--compile', '--file=a.tsuc', '--output=out.tscc'])
    assert cfg.output_path == 'out.tscc'

def test_output_path_empty():
    try:
        parse_argv(['-c', '-f=a.tsuc', '-o='])
    except cli_parse_error as e:
        assert '-o= 需要提供路径' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_output_path_twice():
    try:
        parse_argv(['-c', '-f=a.tsuc', '-o=a.tscc', '--output=b.tscc'])
    except cli_parse_error as e:
        assert '输出路径指定了两次' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_omitted_true_values():
    for value in ('true', '1', 't', 'T', 'TRUE'):
        cfg = parse_argv(['-c', '-f=a.tsuc', f'--omitted={value}'])
        assert cfg.omitted is True

def test_omitted_false_values():
    for value in ('false', '0', 'f', 'F', 'FALSE'):
        cfg = parse_argv(['-c', '-f=a.tsuc', f'--omitted={value}'])
        assert cfg.omitted is False

def test_omitted_empty():
    try:
        parse_argv(['-c', '-f=a.tsuc', '--omitted='])
    except cli_parse_error as e:
        assert '--omitted= 需要提供布尔值' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_omitted_invalid():
    try:
        parse_argv(['-c', '-f=a.tsuc', '--omitted=yes'])
    except cli_parse_error as e:
        assert '无效的布尔值' in str(e)
        assert 'true/1/t/T 或 false/0/f/F' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_omitted_twice():
    try:
        parse_argv(['-c', '-f=a.tsuc', '--omitted=true', '--omitted=false'])
    except cli_parse_error as e:
        assert '重复选项: --omitted' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_file_twice():
    try:
        parse_argv(['-c', '-f=a.tsuc', '-f=b.tsuc'])
    except cli_parse_error as e:
        assert '输入文件指定了两次' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_file_empty():
    try:
        parse_argv(['-f='])
    except cli_parse_error as e:
        assert '-f= 需要提供路径' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_debug_lines_collected():
    cfg = parse_argv(['-c', '-f=a.tsuc', '-d=3', '-d=5'])
    assert cfg.debug_lines == [3, 5]

def test_debug_line_invalid():
    try:
        parse_argv(['-c', '-f=a.tsuc', '-d=x'])
    except cli_parse_error as e:
        assert '无效的断点行号' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_args_expand(tmp_path):
    args_file = tmp_path / 'args.json'
    args_file.write_text('["-c", "-f=b.tsuc"]', encoding = 'utf-8')
    cfg = parse_argv(['-a=' + str(args_file)])
    assert cfg.compile is True
    assert cfg.file == 'b.tsuc'

def test_args_missing_path():
    try:
        parse_argv(['-a='])
    except cli_parse_error as e:
        assert '-a= 需要提供路径' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_args_expand_cycle(tmp_path, monkeypatch):
    import cli_args

    monkeypatch.setattr(cli_args, '_max_expand_rounds', 2)
    args_file = tmp_path / 'args.json'
    args_file.write_text(
        '["-a=' + str(args_file).replace('\\', '/') + '"]',
        encoding = 'utf-8'
    )
    try:
        parse_argv(['-a=' + str(args_file)])
    except cli_parse_error as e:
        assert '展开层数过多' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_input_mode_without_file():
    cfg = parse_argv(['-i'])
    assert cfg.input_mode is True

def test_shell_mode():
    cfg = parse_argv(['-s'])
    assert cfg.shell_mode is True

def test_temp_short():
    cfg = parse_argv(['-t=standard_output << 65;'])
    assert cfg.temp_source == 'standard_output << 65;'

def test_temp_long():
    cfg = parse_argv(['--temp=standard_output << 65;'])
    assert cfg.temp_source == 'standard_output << 65;'

def test_temp_empty():
    try:
        parse_argv(['-t='])
    except cli_parse_error as e:
        assert '-t= 需要提供代码' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_temp_twice():
    try:
        parse_argv(['-t=a;', '--temp=b;'])
    except cli_parse_error as e:
        assert '内联代码指定了两次' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_temp_conflicts_with_compile():
    try:
        parse_argv(['-c', '-t=a;'])
    except cli_parse_error as e:
        assert '-t 与 -c 冲突' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_temp_conflicts_with_run():
    try:
        parse_argv(['-t=a;', '-r'])
    except cli_parse_error as e:
        assert '-t 与 -r 冲突' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_temp_conflicts_with_shell():
    try:
        parse_argv(['-s', '-t=a;'])
    except cli_parse_error as e:
        assert '-t 与 -s 冲突' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_temp_conflicts_with_file():
    try:
        parse_argv(['-f=a.tsuc', '-t=a;'])
    except cli_parse_error as e:
        assert '-t 与 -f 冲突' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_temp_conflicts_with_input():
    try:
        parse_argv(['-i', '-t=a;'])
    except cli_parse_error as e:
        assert '-t 与 -i 冲突' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_temp_conflicts_with_output():
    try:
        parse_argv(['-o=x.tscc', '-t=a;'])
    except cli_parse_error as e:
        assert '-t 与 -o 冲突' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_temp_conflicts_with_omitted():
    try:
        parse_argv(['--omitted=true', '-t=a;'])
    except cli_parse_error as e:
        assert '-t 与 --omitted 冲突' in str(e)
    else:
        raise AssertionError('should raise cli_parse_error')

def test_temp_with_quiet():
    cfg = parse_argv(['-q', '-t=a;'])
    assert cfg.temp_source == 'a;'
    assert cfg.quiet is True
