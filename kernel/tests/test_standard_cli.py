# standard/cli 子模块回归测试
# 覆盖子命令注册、带值选项、开关选项、位置参数、默认值回退与错误分支
import pytest
from runtime.values import runtime_error

# 每个用例都从同一份 demo 程序起步，避免各写一份定义
prefix = (
    'import "standard" = *std;\n'
    'import "standard/cli" = *cli;\n'
    '* app = cli.make_app("demo", "示例工具");\n'
    'app.command("build", "构建项目");\n'
    'app.option("build", "-o", "--output", "输出目录", "dist");\n'
    'app.flag("build", "-v", "--verbose", "输出详细日志");\n'
    'app.positional("build", "target", "构建目标", true);\n'
)


def test_help_text_lists_usage_options_and_positionals(run_tsuc):
    source = prefix + '* text = app.command_help_text("build");std.print_line(text);'
    output = run_tsuc(source)
    assert '用法: demo build [选项] <target>' in output
    assert '构建项目' in output
    assert '-o, --output <值>' in output
    assert '（默认 dist）' in output
    assert '-v, --verbose' in output
    assert '-h, --help' in output
    assert '（必填）' in output


def test_help_text_keeps_option_and_positional_sections_apart(run_tsuc):
    source = prefix + '* text = app.command_help_text("build");std.print_line(text);'
    output = run_tsuc(source)
    assert '选项:\n' in output
    assert '\n\n位置参数:\n' in output


def test_parse_reads_option_flag_and_positional(run_tsuc):
    source = (
        prefix
        + '* r = app.parse(["build", "-v", "main.tsuc"]);'
        + 'std.print_line(r.command_name);'
        + 'std.print_line(r.option("output"));'
        + 'std.print_line(r.flag("verbose"));'
        + 'std.print_line(r.argument("target"));'
    )
    assert run_tsuc(source) == 'build\ndist\ntrue\nmain.tsuc\n'


def test_option_value_can_be_attached_with_equals(run_tsuc):
    source = prefix + '* r = app.parse(["build", "--output=out", "t"]);std.print_line(r.option("output"));'
    assert run_tsuc(source) == 'out\n'


def test_option_value_can_follow_the_flag(run_tsuc):
    source = prefix + '* r = app.parse(["build", "-o", "out", "t"]);std.print_line(r.option("output"));'
    assert run_tsuc(source) == 'out\n'


def test_option_falls_back_to_default(run_tsuc):
    source = prefix + '* r = app.parse(["build", "t"]);std.print_line(r.option("output"));std.print_line(r.has("output"));'
    assert run_tsuc(source) == 'dist\nfalse\n'


def test_negative_number_is_treated_as_positional(run_tsuc):
    source = prefix + '* r = app.parse(["build", "-1"]);std.print_line(r.argument("target"));'
    assert run_tsuc(source) == '-1\n'


def test_extra_tokens_are_collected(run_tsuc):
    source = prefix + '* r = app.parse(["build", "t", "x", "y"]);std.print_line(std.to_string(r.extra.size));'
    assert run_tsuc(source) == '2\n'


def test_help_flag_sets_marker(run_tsuc):
    source = prefix + '* r = app.parse(["build", "-h"]);std.print_line(r.help_requested);'
    output = run_tsuc(source)
    assert output.startswith('用法: demo build')
    assert output.endswith('true\n')


def test_top_level_help_lists_commands(run_tsuc):
    source = prefix + '* text = app.help_text();std.print_line(text);'
    output = run_tsuc(source)
    assert '用法: demo [选项]' in output
    assert '子命令:' in output
    assert 'build' in output


def test_unknown_subcommand_raises(run_tsuc):
    source = prefix + 'app.parse(["nope"]);'
    with pytest.raises(runtime_error, match = '未知子命令'):
        run_tsuc(source)


def test_unknown_option_raises(run_tsuc):
    source = prefix + 'app.parse(["build", "--nope", "t"]);'
    with pytest.raises(runtime_error, match = '未知选项'):
        run_tsuc(source)


def test_missing_required_positional_raises(run_tsuc):
    source = prefix + 'app.parse(["build"]);'
    with pytest.raises(runtime_error, match = '缺少必填位置参数'):
        run_tsuc(source)


def test_option_without_value_raises(run_tsuc):
    source = prefix + 'app.parse(["build", "-o"]);'
    with pytest.raises(runtime_error, match = '缺少值'):
        run_tsuc(source)


def test_top_level_option_and_command_share_one_app(run_tsuc):
    source = (
        'import "standard" = *std;\n'
        'import "standard/cli" = *cli;\n'
        '* app = cli.make_app("demo", "");\n'
        'app.flag("", "-q", "--quiet", "静默");\n'
        'app.command("run", "运行");\n'
        '* r = app.parse(["-q", "run"]);\n'
        'std.print_line(r.flag("quiet"));\n'
        'std.print_line(r.command_name);\n'
    )
    assert run_tsuc(source) == 'true\nrun\n'


def test_optional_positional_can_be_absent(run_tsuc):
    source = (
        'import "standard" = *std;\n'
        'import "standard/cli" = *cli;\n'
        '* app = cli.make_app("demo", "");\n'
        'app.command("run", "");\n'
        'app.positional("run", "target", "目标", false);\n'
        '* r = app.parse(["run"]);\n'
        'std.print_line(r.has("target"));\n'
    )
    assert run_tsuc(source) == 'false\n'
