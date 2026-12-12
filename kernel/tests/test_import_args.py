import os
import subprocess
import sys

core_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
main_path = os.path.join(core_dir, 'main.py')


def _run_cli(*argv):
    # 以真实 CLI 进程运行，覆盖命令行解析、编译与运行的完整链路
    env = dict(os.environ)
    env['PYTHONPATH'] = core_dir
    return subprocess.run(
        [sys.executable, main_path, *argv],
        cwd = core_dir,
        env = env,
        capture_output = True,
        encoding = 'utf-8'
    )


def _prepare_case(directory):
    # 构造用户描述的目录：main.tsuc 传入参数并 import "a"，a.tsuc 读取参数
    main_source = 'import "a";\n'
    a_source = (
        'standard_output << "args=";\n'
        'standard_output << _convert_to_string(args.size);\n'
        'standard_output << ":";\n'
        '* i = 0;\n'
        '{ return i < args.size; } $$ {\n'
        '    standard_output << args[i];\n'
        '    standard_output << ",";\n'
        '    i = i + 1;\n'
        '};\n'
    )
    main_file = directory / 'main.tsuc'
    main_file.write_text(main_source, encoding = 'utf-8')
    (directory / 'a.tsuc').write_text(a_source, encoding = 'utf-8')
    return str(main_file).replace('\\', '/')


def test_import_module_reads_cli_args(tmp_path):
    # 短命令传入的参数，被 import 的 a.tsuc 应能读取到同一份 args
    main_file = _prepare_case(tmp_path)
    proc = _run_cli(main_file, 'hello', 'world')
    assert proc.returncode == 0, proc.stdout
    assert 'args=2:hello,world,' in proc.stdout


def test_import_module_reads_args_with_explicit_compile_run(tmp_path):
    # 显式 -c 编译后 -r 运行，import 模块同样应读到透传参数
    main_file = _prepare_case(tmp_path)
    proc = _run_cli('-c', f'-f={main_file}', '-r', 'alpha', 'beta')
    assert proc.returncode == 0, proc.stdout
    assert 'args=2:alpha,beta,' in proc.stdout
