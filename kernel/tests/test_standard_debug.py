# standard/debug 子模块回归测试
# 两套开关：库根路径可直接写布尔量 debug，子模块薄入口下用 enable() / disable()
import pytest
from runtime.values import runtime_error

prefix = 'import "standard" = *std;\nimport "standard/debug" = *dbg;\n'


def test_log_is_silent_when_switch_off(run_tsuc):
    source = prefix + 'dbg.log("不该出现");std.print_line("done");'
    assert run_tsuc(source) == 'done\n'


def test_enable_turns_log_on(run_tsuc):
    source = prefix + 'dbg.enable();dbg.log("出现了");'
    assert run_tsuc(source) == '出现了\n'


def test_disable_turns_log_off_again(run_tsuc):
    source = prefix + 'dbg.enable();dbg.log("一次");dbg.disable();dbg.log("二次");'
    assert run_tsuc(source) == '一次\n'


def test_is_enabled_reports_switch(run_tsuc):
    source = prefix + 'std.print_line(dbg.is_enabled());dbg.enable();std.print_line(dbg.is_enabled());'
    assert run_tsuc(source) == 'false\ntrue\n'


def test_set_enabled_returns_new_state(run_tsuc):
    source = prefix + 'std.print_line(dbg.set_enabled(true));std.print_line(dbg.set_enabled(false));'
    assert run_tsuc(source) == 'true\nfalse\n'


def test_root_path_can_write_boolean_switch(run_tsuc):
    source = (
        'import "standard" = *std;'
        + 'std.debug.debug = true;'
        + 'std.debug.log("硬开关");'
    )
    assert run_tsuc(source) == '硬开关\n'


def test_log_value_and_dump_prefix_output(run_tsuc):
    source = prefix + 'dbg.enable();dbg.log_value("answer", 42);dbg.dump("raw");dbg.todo("补测试");dbg.checkpoint("阶段一");'
    assert run_tsuc(source) == 'answer=42\nraw\nTODO: 补测试\n·· 阶段一\n'


def test_time_test_prints_cost_and_returns_milliseconds(run_tsuc):
    source = (
        prefix
        + 'dbg.enable();'
        + '* cost = dbg.time_test("计数", [] => { * i = 0; { return i < 100; } $$ { i = i + 1; }; });'
        + 'std.print_line(cost >= 0);'
    )
    output = run_tsuc(source)
    assert output.startswith('计数 用时 ')
    assert output.endswith(' ms\ntrue\n')


def test_time_test_is_quiet_when_switch_off(run_tsuc):
    source = prefix + '* cost = dbg.time_test("计数", [] => { });std.print_line(cost >= 0);'
    assert run_tsuc(source) == 'true\n'


def test_bench_prints_total_and_average(run_tsuc):
    source = prefix + 'dbg.enable();dbg.bench("批量", 2, [] => { * i = 0; { return i < 10; } $$ { i = i + 1; }; });'
    output = run_tsuc(source)
    assert output.startswith('批量 共 ')
    assert '平均' in output


def test_assert_equal_passes_silently(run_tsuc):
    source = prefix + 'dbg.assert_equal(1, 1);dbg.assert_not_equal(1, 2);dbg.assert_true(true);dbg.assert_false(false);std.print_line("ok");'
    assert run_tsuc(source) == 'ok\n'


def test_assert_true_raises_with_message(run_tsuc):
    source = prefix + 'dbg.assert_true(false, "断言失败信息");'
    with pytest.raises(runtime_error, match = '断言失败信息'):
        run_tsuc(source)


def test_assert_equal_raises_on_mismatch(run_tsuc):
    source = prefix + 'dbg.assert_equal(1, 2);'
    with pytest.raises(runtime_error, match = 'assert_equal 失败'):
        run_tsuc(source)


def test_assert_raises_returns_caught_message(run_tsuc):
    source = prefix + '* report = dbg.assert_raises([] => { <- error{"boom"}; });std.print_line(report);'
    assert run_tsuc(source) == 'boom\n'


def test_mark_prefixes_timestamp(run_tsuc):
    source = prefix + 'dbg.enable();dbg.mark("标记");'
    output = run_tsuc(source)
    assert output.startswith('[')
    assert output.endswith('] 标记\n')
