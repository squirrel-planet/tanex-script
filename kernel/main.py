import sys
import os
from errors import error
from errors import warning
from errors import output_message
from compile.main import compile_source
from compile.main import compile_folder
from compile.ast_io import write_file
from cli_args import parse_argv
from cli_args import cli_parse_error
from errors import tanex_script_error
from runtime.values import exit_signal
from runtime.values import runtime_error

# 打包成 exe 后标准输出默认走本地代码页，这里统一成 utf-8，与源码运行保持一致
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, 'reconfigure'):
        _stream.reconfigure(encoding = 'utf-8')

version = '0.20.0'

def _compile_file(tsuc_path: str, tscc_path: str | None = None, min_mode: bool = False):
    if not tsuc_path.endswith('.tsuc'):
        warning([f'{tsuc_path} 文件不是 .tsuc 文件'])
    try:
        with open(tsuc_path, 'r', encoding = 'utf-8') as f:
            source = f.read()
    except OSError:
        error([f'无法读取文件: {tsuc_path}'])
        raise
    result = compile_source(
        source,
        tsuc_path,
        min_mode = min_mode
    )
    if not tscc_path:
        tscc_path = tsuc_path.rsplit('.', 1)[0] + '.tscc'
    write_file(tscc_path, result)
    output_message([f'已编译: {tscc_path}'], False)

def _folder_tscl_path(folder_path: str) -> str:
    # 库名取目录名，产物写在目录旁边，避免下次编译时把自己打包进去
    abs_folder = os.path.abspath(folder_path)
    folder_name = os.path.basename(abs_folder) or 'library'
    target = os.path.join(os.path.dirname(abs_folder), folder_name + '.tscl')
    if os.path.isabs(folder_path):
        return target
    return os.path.relpath(target, os.getcwd())

def _compile_folder(folder_path: str, tscl_path: str | None = None, min_mode: bool = False):
    result = compile_folder(folder_path, min_mode = min_mode)
    if not tscl_path:
        tscl_path = _folder_tscl_path(folder_path)
    write_file(tscl_path, result)
    output_message([f'已编译库: {tscl_path}'], False)

def _has_invalid_path_char(path: str) -> bool:
    # Windows 文件名不允许 < > " | ? * 和控制字符。
    # 出现这些多半是把文档里的占位符 <path> 原样抄进命令行了
    return any((ord(c) < 32 or c in '<>"|?*' for c in path))

def _check_output_path(path: str) -> None:
    if _has_invalid_path_char(path):
        error(
            [
                f'产物路径不合法: {path}',
                '文件名不能包含 < > " | ? * 等字符，-o= 后面直接写路径，不要带尖括号'
            ]
        )
        raise SystemExit(1)

def _read_console_source() -> str:
    from runtime.repl import read_console_source

    return read_console_source()

def _compile_console_source(tscc_path: str, min_mode: bool = False):
    source = _read_console_source()
    result = compile_source(source, '<stdin>', min_mode = min_mode)
    write_file(tscc_path, result)
    output_message([f'已编译: {tscc_path}'], False)

def _run_temp_source(source: str, debug_lines: list[int] | None = None):

    # 内联代码只编译到内存并直接运行，不生成 .tscc 文件

    from errors import register_virtual_source
    from runtime.main import run_compiled_entry

    source_path = '<temp>'
    register_virtual_source(source_path, source)
    result = compile_source(source, source_path)
    output_message([f'开始运行 {source_path}'], False)
    run_compiled_entry(
        result,
        source_path,
        debug_lines = debug_lines if debug_lines else None,
        program_args = [],
        program_dir = os.getcwd()
    )

def _print_help():
    output_message(
        [
            '欢迎使用 Tanex Script',
            f'版本: {version}',
            '用法:',
            [
                'python main.py <path> [参数...]',
                'python main.py [选项]'
            ],
            '短命令:',
            [
                '<path> 是 .tsuc 时先编译成 .tscc 再运行，是 .tscc 时直接运行；',
                '<path> 之后的参数原样传给被运行的程序，可用 args 读取'
            ],
            '选项:',
            [
                '-c, --compile                     编译 .tsuc 文件为 .tscc 文件（默认输出到输入同名 .tscc）',
                '-r, --run                         运行 .tscc 文件，此选项后的所有参数原样传给被运行的程序；与 -c 组合时表示先编译后运行',
                '-q, --quiet                       抑制普通信息，仅保留错误和警告',
                '-f=<path>, --file=<path>          指定输入文件路径（只接受 = 形式）',
                '-t=<code>, --temp=<code>          直接编译并运行内联代码，不生成文件（与 -c/-r/-i/-s/-f/-o/--omitted 冲突）',
                '-o=<path>, --output=<path>        指定编译产物路径（只接受 = 形式）；目录编译默认输出到目录旁同名 .tscl',
                '--omitted=<bool>                  编译产物是否去掉 pos 与注解：true/1/t/T 或 false/0/f/F（默认 false；沿用原 min 行为）',
                '-i, --input                       从控制台输入代码，Ctrl+D 结束输入',
                '-s, --shell                       进入交互式环境，每条语句立即执行，Ctrl+D 进入菜单',
                '-d=<n>, --debug=<n>               以断点调试模式运行，可重复指定多个整数断点行号（只接受 = 形式）',
                '-a=<path>, --args=<path>          从 JSON 文件读取参数列表，插入到当前命令行（只接受 = 形式）',
                '-L=<path>, --library-path=<path>  追加库搜索目录，可重复；也支持 TANEX_SCRIPT_LIBRARY_PATH 环境变量',
                '-h, --help, -?                    显示帮助并退出（须单独使用）',
                '-v, --version                     获取版本信息（须单独使用）',
                '-A, --allow-remote-import         允许 import 从 http/https 下载模块（默认关闭，也可用环境变量开启）'
            ],
            '注: 带值选项只接受 = 形式；冲突组合会直接报错。'
        ],
        False,
        suppressible = False
    )

def main():
    print('\x1b[0m')
    args = sys.argv[1:]
    try:
        cfg = parse_argv(args)
    except cli_parse_error as e:
        error([str(e)])
        raise SystemExit(1)
    if cfg.help:
        _print_help()
        sys.exit(0)
    if cfg.version:
        output_message(
            [f'Tanex Script {version}'],
            False,
            suppressible = False
        )
        sys.exit(0)
    if cfg.quiet:
        import errors

        errors.clear_mode = True

    if cfg.allow_remote_import:
        from compile.preprocessor import remote_loader

        remote_loader.set_enabled(True)

    from compile.preprocessor.preprocessor import set_library_paths

    set_library_paths(cfg.library_paths)

    # -o / --omitted 仅编译生效；纯运行模式警告并忽略
    if cfg.run and (not cfg.compile) and (not cfg.input_mode) and ('o' in cfg.seen or 'omitted' in cfg.seen):
        error(['-o / --omitted 仅在编译模式下生效'])
    if cfg.output_path:
        _check_output_path(cfg.output_path)
    if cfg.shell_mode:
        from runtime.repl import repl_entry

        rc = None
        try:
            rc = repl_entry()
        except exit_signal as e:
            sys.exit(e.code)
        except KeyboardInterrupt:
            output_message(['已中断，正在退出'], False)
            sys.exit(0)
        except Exception as e:
            error(e)
        if rc is not None:
            sys.exit(rc)
        return
    try:
        if cfg.temp_source is not None:
            _run_temp_source(cfg.temp_source, cfg.debug_lines)
            return
        run_target = None
        if cfg.input_mode:
            # 输入模式：产物路径优先取 -o=<path>，兼容旧的 -f=<path> 写法
            tscc_path = cfg.output_path or cfg.file
            if not tscc_path:
                error(['输入模式必须指定产物文件路径（-o=<path> 或 --output=<path>）'])
                raise SystemExit(1)
            # 先校验再让用户输入，避免辛苦敲完代码才发现路径写不进去
            _check_output_path(tscc_path)
            _compile_console_source(
                tscc_path,
                min_mode = cfg.omitted
            )
            run_target = tscc_path
        elif cfg.compile:
            assert cfg.file is not None
            if os.path.isdir(cfg.file):
                _compile_folder(
                    cfg.file,
                    cfg.output_path,
                    min_mode = cfg.omitted
                )
            else:
                _compile_file(
                    cfg.file,
                    cfg.output_path,
                    min_mode = cfg.omitted
                )
                run_target = cfg.output_path or (cfg.file.rsplit('.', 1)[0] + '.tscc')
        else:
            run_target = cfg.file
        if cfg.run:
            if run_target is None:
                error(['编译目录没有生成可运行的程序产物（.tscc），无法继续运行'])
                raise SystemExit(1)
            if not (run_target.endswith('.tscc') or run_target.endswith('.tscl')):
                error(
                    [
                        f'{run_target} 不是编译产物文件（.tscc / .tscl），无法直接运行',
                        '请先编译得到 .tscc 后再运行'
                    ]
                )
            if run_target.endswith('.tscl'):
                warning([f'{run_target} 是库文件，正在尝试运行库'])
            output_message([f'开始运行 {run_target}'], False)

            from runtime.main import run_entry

            run_entry(
                run_target,
                debug_lines = cfg.debug_lines if cfg.debug_lines else None,
                program_args = cfg.program_args
            )
    except exit_signal as e:
        sys.exit(e.code)
    except KeyboardInterrupt:
        output_message(['已中断，正在退出'], False)
        sys.exit(0)
    except RecursionError:
        error(runtime_error('递归超限', type = 'control_error'))
    except tanex_script_error as err:
        error(err)
    except OSError as e:
        # 文件名非法 / 路径不存在 / 没权限都落这里，单独给个看得懂的提示
        error(['文件读写失败', str(e), '检查路径是否合法、目录是否存在'])
    except Exception as e:
        error(['解释器底层错误', str(e)])

if __name__ == '__main__':
    main()
