import os
import sys
from dataclasses import dataclass
from dataclasses import field
from compile.ast_io import write_file
from compile.preprocessor.source_map import source_map
from compile.preprocessor import remote_loader

sys.path.append('..')

from errors import *

# 额外的库搜索根目录，由 -L / --library-path 注入
_library_roots: list[str] = []

def add_library_path(path: str) -> None:
    root = os.path.normpath(os.path.abspath(path))
    if root not in _library_roots:
        _library_roots.append(root)

def set_library_paths(paths: list[str]) -> None:
    _library_roots.clear()
    for path in paths:
        add_library_path(path)

def clear_library_paths() -> None:
    _library_roots.clear()

# 环境变量 TANEX_SCRIPT_LIBRARY_PATH 使用平台路径分隔符，与命令行路径合并
def _library_roots_from_env() -> list[str]:
    raw = os.environ.get('TANEX_SCRIPT_LIBRARY_PATH', '')
    return [item for item in raw.split(os.pathsep) if item.strip()]

def library_roots() -> list[str]:
    roots = list(_library_roots)
    for path in _library_roots_from_env():
        root = os.path.normpath(os.path.abspath(path))
        if root not in roots:
            roots.append(root)
    return roots

# 点开头的文件名（如 ..tscl）用 splitext 会丢掉扩展名，这里取最后一个非首位 dot
def _file_extension(path: str) -> str:
    name = os.path.basename(path)
    dot = name.rfind('.')
    if dot <= 0:
        return ''
    return name[dot:].lower()

# 预处理器的输出结果，包含合并后的 token 流和源映射信息
@dataclass
class preprocessor_result(object):
    tokens: list
    source_map: source_map

# 预处理器，在 tokenizer 之后运行：保留 import/-> 原始 token 序列，只维护源映射
class preprocessor(object):

    def __init__(self, tokens: list, file_path: str, imported_paths: set[tuple[str, str]] | None = None, min_mode: bool = False):
        # 原始输入
        self._tokens = tokens
        self._min_mode = min_mode
        self._file_path = os.path.abspath(file_path)
        self._file_dir = os.path.dirname(self._file_path)
        self._file_name = os.path.basename(self._file_path)

        # 输出缓冲区
        self._output_tokens: list = []
        self._source_map = source_map()

        # 已导入 (路径, 名称) 集合，用于去重
        self._imported_paths: set[tuple[str, str]] = imported_paths if imported_paths is not None else set()

    # 执行预处理，返回结果
    def process(self) -> preprocessor_result:
        self._merge_tokens()
        self._build_source_map()
        return preprocessor_result(
            tokens = self._output_tokens,
            source_map = self._source_map
        )

    # 主合并循环：import / -> 一律保留原始 token 序列，
    # 路径在运行时求值并解析；预编译阶段不解析路径、不编译依赖文件。
    # 注解由 parser 在解析阶段收集，这里只维护 token 流与源映射。
    def _merge_tokens(self):
        i = 0
        while i < len(self._tokens):
            tok = self._tokens[i]
            if tok[0] in ('import', '->'):
                i = self._emit_import_raw(i)
            else:
                self._output_tokens.append(tok)
                i += 1

    # 原样输出 import / -> 表达式语句（含分号），不静态解析依赖。
    # import（动态路径/列表）与 ->（动态路径/列表/= name 写法）
    # 都会走到这里；感知 () [] {} 嵌套深度，避免块内分号提前终止。
    def _emit_import_raw(self, i: int) -> int:
        start = i
        depth = 0
        while i < len(self._tokens):
            val = self._tokens[i][0]
            if val in ('{', '[', '('):
                depth += 1
            elif val in ('}', ']', ')'):
                depth -= 1
            elif val == ';' and depth == 0:
                break
            i += 1
        if i >= len(self._tokens):
            tok = self._tokens[start]
            raise self._make_error(
                'import 语句格式错误: 缺少结束的分号',
                tok[1],
                tok[2],
                tok[3]
            )

        # 消费分号
        i += 1
        for k in range(start, i):
            self._output_tokens.append(self._tokens[k])
        return i

    # 把导入目标解析为可被运行时 import 的 .tscc/.tscl 文件，
    # 文件夹取主内容；.tsuc 先编译再使用；.py 模块直接返回
    def _resolve_to_runtime_file(self, abs_path: str, import_type: str, tok: tuple) -> str | None:
        if import_type == 'folder':
            main_path = self._find_main_in_folder(abs_path, tok)
            if main_path is None:
                return None
            abs_path, import_type = main_path
        if import_type == 'tsuc':
            resolved = abs_path.rsplit('.', 1)[0] + '.tscc'
            if not os.path.exists(resolved):
                self._compile_tsuc(abs_path, tok)
            return resolved
        if import_type == 'py':
            # Python 模块直接返回路径，运行时特殊处理
            return abs_path
        return abs_path

    # 根据合并后的 token 流构建行级源映射
    def _build_source_map(self):
        resolved = 1
        prev = None
        for tok in self._output_tokens:
            file_name, line = tok[3], tok[1]
            if prev is None:
                resolved = 1
            elif file_name == prev[0]:
                resolved += max(0, line - prev[1])
            else:
                resolved += 1
            if resolved not in self._source_map._map:
                self._source_map.set_line(resolved, file_name, line)
            prev = (file_name, line)

    # 编译 .tsuc 为 .tscc
    def _compile_tsuc(self, abs_path: str, tok: tuple):
        from compile.main import compile_source

        try:
            with open(abs_path, 'r', encoding = 'utf-8') as f:
                source = f.read()
        except Exception as e:
            raise self._make_error(
                f'读取导入文件失败: {abs_path} ({e})',
                tok[1],
                tok[2],
                tok[3]
            )
        try:
            compiled = compile_source(
                source,
                abs_path,
                min_mode = self._min_mode
            )
        except Exception as e:
            raise self._make_error(
                f'编译导入文件失败: {abs_path} ({e})',
                tok[1],
                tok[2],
                tok[3]
            )
        tscc_path = abs_path.rsplit('.', 1)[0] + '.tscc'
        write_file(tscc_path, compiled)

        # import 路径统一在运行时解析，自动编译也发生在运行时；
        # 此处不输出警告，避免混入用户程序的标准输出

    # 构造预处理器错误
    def _make_error(self, message: str | list, line: int = 1, col: int = 1, file: str | None = None):
        return tanex_script_error(
            message = message,
            file = file or self._file_path,
            line = line,
            col = col,
            code = 'preprocessor'
        )

    # 标准库根路径（编译器安装目录）
    @staticmethod
    def _stdlib_root() -> str:
        compiler_dir = os.path.dirname(os.path.abspath(__file__))
        return os.path.normpath(os.path.join(compiler_dir, '..', '..'))

    # library 库目录根路径（编译器安装目录下的 library/）
    @staticmethod
    def _library_root() -> str:
        return os.path.normpath(
            os.path.join(
                preprocessor._stdlib_root(),
                'library'
            )
        )

    # 在指定根路径下搜索导入候选
    # 候选类型：.tsuc / .tscc / .tscl 库文件、文件夹、以及 .py Python 模块。
    # Python 包（含 __init__.py 的文件夹）同样按文件夹候选登记，
    # 由 _find_main_in_folder 把 __init__.py 视作该文件夹的 py 主入口。
    @staticmethod
    def _search_candidates(base: str) -> list[tuple[str, str]]:
        result: list[tuple[str, str]] = []
        if os.path.isfile(base):
            ext = _file_extension(base)
            if ext == '.tsuc':
                result.append((base, 'tsuc'))
            elif ext == '.tscc':
                result.append((base, 'tscc'))
            elif ext == '.tscl':
                result.append((base, 'tscl'))
            elif ext == '.py':
                result.append((base, 'py'))
        tsuc_path = base + '.tsuc'
        if os.path.isfile(tsuc_path):
            result.append((tsuc_path, 'tsuc'))
        tscc_path = base + '.tscc'

        # 同名 .tsuc/.tscc 视为两个独立内容，可能因歧义报错
        if os.path.isfile(tscc_path):
            result.append((tscc_path, 'tscc'))
        tscl_path = base + '.tscl'
        if os.path.isfile(tscl_path):
            result.append((tscl_path, 'tscl'))
        py_path = base + '.py'
        if os.path.isfile(py_path):
            result.append((py_path, 'py'))
        if os.path.isdir(base):
            result.append((base, 'folder'))
        return result

    # 解析导入路径，返回绝对路径和导入类型
    def _resolve_import_path(self, raw_path: str, error_line: int, error_col: int, error_file: str):
        # 远程地址先下载到工作目录缓存，再按嗅探出的类型走本地加载管线
        if remote_loader.is_remote_url(raw_path):
            local_path = remote_loader.resolve(raw_path)
            suffix = os.path.splitext(local_path)[1].lower().lstrip('.')
            kind = suffix if suffix in ('tsuc', 'tscc', 'tscl', 'py') else 'tscc'
            return (local_path, kind)

        # 以 / 或 \ 结尾的路径只匹配文件夹（文件夹加 / 避免歧义）
        wants_folder = raw_path.endswith('/') or raw_path.endswith('\\')
        clean_path = raw_path.rstrip('/\\')
        if os.path.isabs(clean_path):
            base = clean_path
            local_candidates = self._search_candidates(base)
            extra_candidates: list[tuple[str, str]] = []
            library_candidates: list[tuple[str, str]] = []
        else:
            base = os.path.normpath(os.path.join(self._file_dir, clean_path))
            local_candidates = self._search_candidates(base)

            # 搜索 -L / --library-path / TANEX_SCRIPT_LIBRARY_PATH 追加的根目录
            extra_candidates = []
            for root in library_roots():
                extra_base = os.path.normpath(os.path.join(root, clean_path))
                extra_candidates.extend(self._search_candidates(extra_base))

            # 搜索 library 库目录
            library_base = os.path.normpath(
                os.path.join(
                    self._library_root(),
                    clean_path
                )
            )
            library_candidates = self._search_candidates(library_base)
        if wants_folder:
            local_candidates = [c for c in local_candidates if c[1] == 'folder']
            extra_candidates = [c for c in extra_candidates if c[1] == 'folder']
            library_candidates = [c for c in library_candidates if c[1] == 'folder']

        # 合并候选并去重（多个搜索根可能指向同一路径）
        seen: set[str] = set()
        all_candidates: list[tuple[str, str]] = []
        for path, typ in local_candidates + extra_candidates + library_candidates:
            if path not in seen:
                seen.add(path)
                all_candidates.append((path, typ))
        if not wants_folder:
            # .tscl 优先：同名文件夹是 .tscl 的编译来源，不算独立内容
            tscl_bases: set[str] = {path[:-5] for path, typ in all_candidates if typ == 'tscl'}
            all_candidates = [(path, typ) for path, typ in all_candidates if typ != 'folder' or path not in tscl_bases]
        if len(all_candidates) > 1:
            raise self._make_error(
                [
                    f'导入 "{raw_path}" 存在多个可引用的内容，避免歧义:',
                    [f'{path} (类型: {typ})' for path, typ in all_candidates],
                    '可以加后缀避免歧义（文件夹加 /，文件加后缀名如 .tscl / .py），也可以直接写绝对路径'
                ],
                error_line,
                error_col,
                error_file
            )
        if all_candidates:
            return all_candidates[0]
        raise self._make_error(
            f'无法找到导入目标: {raw_path}',
            error_line,
            error_col,
            error_file
        )

    # 检查一个目录内是否有多个同名内容，有则报错，避免歧义。
    # 同名 .tsuc/.tscc 视为两个独立内容（编译产物关系也计入）。
    def _check_folder_no_ambiguous(self, dir_path: str, tok: tuple) -> None:
        try:
            entries = os.listdir(dir_path)
        except OSError:
            return
        by_base: dict[str, list[str]] = {}
        for entry in entries:
            full = os.path.join(dir_path, entry)
            base = entry.rsplit('.', 1)[0] if os.path.isfile(full) else entry
            by_base.setdefault(base, []).append(entry)
        conflicts = [value for value in by_base.values() if len(value) > 1]
        if not conflicts:
            return
        detail_parts: list[str] = [f'库 "{dir_path}" 中不能有多个同名内容，避免歧义:']
        for entries in conflicts:
            detail_parts.append('  - ' + ', '.join(sorted(entries)))
        raise self._make_error(
            '\n'.join(detail_parts),
            tok[1],
            tok[2],
            tok[3]
        )

    # 在文件夹中查找 main 入口文件，支持递归嵌套。
    # 没有 main.* 的 Python 包用 __init__.py 作为主入口（py 类型）。
    def _find_main_in_folder(self, dir_path: str, tok: tuple) -> tuple[str, str] | None:
        self._check_folder_no_ambiguous(dir_path, tok)
        candidates: list[tuple[str, str]] = []
        for ext, typ in [('tsuc', 'tsuc'), ('tscc', 'tscc'), ('tscl', 'tscl')]:
            p = os.path.join(dir_path, f'main.{ext}')
            if os.path.isfile(p):
                candidates.append((p, typ))
        init_path = os.path.join(dir_path, '__init__.py')
        if os.path.isfile(init_path):
            candidates.append((init_path, 'py'))
        main_dir = os.path.join(dir_path, 'main')
        if os.path.isdir(main_dir):
            candidates.append((main_dir, 'folder'))
        if len(candidates) > 1:
            raise self._make_error(
                [
                    f'文件夹 "{dir_path}" 中存在多个主内容:',
                    [f'{path} (类型: {typ})' for path, typ in candidates],
                    '不能有多个主内容，请移除多余的 main'
                ],
                tok[1],
                tok[2],
                tok[3]
            )
        if not candidates:
            return None
        path, typ = candidates[0]
        if typ == 'folder':
            # 递归查找最深层 main
            return self._find_main_in_folder(path, tok)
        return (path, typ)

    # 在文件夹中查找库配置文件 config，语义与 _find_main_in_folder 一致：
    # 同层出现多个候选（config.tsuc / config.tscc / config.tscl / config/）报错，
    # 唯一候选是 config/ 目录时递归到最深层。找不到返回 None。
    def _find_config_in_folder(self, dir_path: str, tok: tuple) -> tuple[str, str] | None:
        candidates: list[tuple[str, str]] = []
        for ext, typ in [('tsuc', 'tsuc'), ('tscc', 'tscc'), ('tscl', 'tscl')]:
            p = os.path.join(dir_path, f'config.{ext}')
            if os.path.isfile(p):
                candidates.append((p, typ))
        config_dir = os.path.join(dir_path, 'config')
        if os.path.isdir(config_dir):
            candidates.append((config_dir, 'folder'))
        if len(candidates) > 1:
            raise self._make_error(
                [
                    f'文件夹 "{dir_path}" 中存在多个库配置:',
                    [f'{path} (类型: {typ})' for path, typ in candidates],
                    '不能有多个库配置，请移除多余的 config'
                ],
                tok[1],
                tok[2],
                tok[3]
            )
        if not candidates:
            return None
        path, typ = candidates[0]
        if typ == 'folder':
            return self._find_config_in_folder(path, tok)
        return (path, typ)
