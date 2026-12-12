import os

from errors import error
from errors import tanex_script_error
from compile.ast import ast_library
from compile.ast import document
from compile.ast_io import load_any
from compile.parser import parser
from compile.preprocessor import preprocessor
from compile.tokenizer import tokenizer
from compile.tsab_codec import encode_document
from compile.tsab_codec import encode_library

# 编译为类型化 AST 文档
def compile_ast(source: str, file_path: str, exit_on_error: bool = True, min_mode: bool = False) -> document:
    try:
        tok = tokenizer(source, file_path)
        tokens = tok.tokenize()
        pp = preprocessor(tokens, file_path, min_mode = min_mode)
        pp_result = pp.process()
        merged_tokens = pp_result.tokens
        p = parser(merged_tokens)
        ast = p.parse()
        if min_mode:
            ast.strip_pos()
        return ast
    except Exception as e:
        if exit_on_error:
            error(e)
        raise

# 编译源码并编码为 TSAB 字节
def compile_source(source: str, file_path: str, exit_on_error: bool = True, min_mode: bool = False) -> bytes:
    ast = compile_ast(source, file_path, exit_on_error, min_mode)
    return encode_document(ast)

def _listdir_full(folder_path: str) -> list[str]:
    try:
        return sorted(os.listdir(folder_path))
    except PermissionError:
        return []

# 检查一个目录内是否有多个同名内容（如 main.tsuc main.tscc main/ main.tscl），
# 有则报错，避免歧义。同名 .tsuc/.tscc 也视为冲突，与运行时导入的判定保持一致。
def _check_no_ambiguous(folder_path: str) -> None:
    by_base: dict[str, list[str]] = {}
    for entry in _listdir_full(folder_path):
        full = os.path.join(folder_path, entry)
        base = entry.rsplit('.', 1)[0] if os.path.isfile(full) else entry
        by_base.setdefault(base, []).append(entry)
    conflicts = [entries for entries in by_base.values() if len(entries) > 1]
    if not conflicts:
        return
    detail_parts = [f'库中不能有多个同名内容，避免歧义:']
    for entries in conflicts:
        detail_parts.append(
            '  - ' + ', '.join(
                (os.path.join(folder_path, e) for e in entries)
            )
        )
    raise tanex_script_error(
        message = '\n'.join(detail_parts),
        file = folder_path
    )

# 展开已编译库(.tscl)，把内部文件按新的相对路径重新挂进结果库
def _extract_tscl_entries(tscl_path: str, base_rel: str) -> ast_library:
    data = load_any(tscl_path)
    if isinstance(data, document):
        raise tanex_script_error(
            message = f'库文件内容无效: {tscl_path}',
            file = tscl_path
        )
    result = ast_library()
    for name, item in data.items():
        result.add('/' + (base_rel + name).lstrip('/'), item)
    return result

# 在目录中查找库配置 config，语义与查找 main 一致：
# 同层出现多个候选（config.tsuc / config.tscc / config.tscl / config/）报错，
# 唯一候选是 config/ 目录时递归到最深层。返回相对 folder_path 的路径，找不到返回 None。
def _find_config(folder_path: str) -> str | None:
    candidates: list[tuple[str, str]] = []
    for ext in ('tsuc', 'tscc', 'tscl'):
        name = 'config.' + ext
        if os.path.isfile(os.path.join(folder_path, name)):
            candidates.append((name, 'file'))
    if os.path.isdir(os.path.join(folder_path, 'config')):
        candidates.append(('config', 'folder'))
    if len(candidates) > 1:
        names = ', '.join(name for name, _ in candidates)
        raise tanex_script_error(
            message = f'库 "{folder_path}" 中存在多个库配置: {names}；不能有多个 config，请移除多余的',
            file = folder_path
        )
    if not candidates:
        return None
    name, kind = candidates[0]
    if kind == 'folder':
        nested = _find_config(os.path.join(folder_path, name))
        return os.path.join(name, nested).replace('\\', '/') if nested else None
    return name

# 递归收集库内文件：.tsuc 逐个编译为文档，.tscl 展开为内部文件，每个目录检查同名歧义。
# config_path 是 _find_config 找到的配置相对路径，收集时跳过它原位，统一写成 /config.tscc。
def _collect_folder_entries(folder_path: str, base_rel: str, min_mode: bool = False, config_path: str | None = None) -> ast_library:
    _check_no_ambiguous(folder_path)
    result = ast_library()
    for entry in _listdir_full(folder_path):
        full = os.path.join(folder_path, entry)
        rel = (os.path.join(base_rel, entry) if base_rel else entry).replace('\\', '/')
        if rel == config_path:
            continue
        if os.path.isdir(full):
            if entry.endswith('.tscl'):
                continue
            for name, item in _collect_folder_entries(full, rel, min_mode, config_path).items():
                result.add(name, item)
        elif entry.endswith('.tsuc'):
            with open(full, 'r', encoding = 'utf-8') as f:
                source = f.read()
            compiled = compile_ast(source, full, min_mode = min_mode)
            tscc_name = rel.rsplit('.', 1)[0] + '.tscc'
            result.add('/' + tscc_name, compiled)
        elif entry.endswith('.tscl'):
            base_name = rel[:-5]

            # ..tscl 这类点开头的文件名没有有效库名，直接展平到当前目录
            if not os.path.basename(base_name).strip('.'):
                base_name = os.path.dirname(base_name)
            for name, item in _extract_tscl_entries(full, base_name).items():
                result.add(name, item)
    return result

# 编译文件夹为库，返回 TSAB 字节
def compile_folder(folder_path: str, min_mode: bool = False) -> bytes:
    try:
        folder_path = os.path.normpath(folder_path)
        config_path = _find_config(folder_path)
        library = _collect_folder_entries(folder_path, '', min_mode, config_path)
        if config_path:
            config_abs = os.path.join(folder_path, config_path)
            if config_path.endswith('.tsuc'):
                with open(config_abs, 'r', encoding = 'utf-8') as f:
                    config_source = f.read()
                config_data = compile_ast(config_source, config_abs, min_mode = min_mode)
            elif config_path.endswith('.tscc'):
                config_data = load_any(config_abs)
            else:
                entries = _extract_tscl_entries(config_abs, '')
                config_data = entries.get('/config.tscc')
                if config_data is None:
                    config_data = next(iter(entries.values()), None)
            library.add('/config.tscc', config_data)
        if min_mode:
            library.strip_pos()
        return encode_library(library)
    except Exception as e:
        error(e)
        raise
