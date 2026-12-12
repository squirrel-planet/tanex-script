# 运行时解释器

import os
import sys
import json
import types
import hashlib
import importlib
import importlib.util
import unicodedata
from collections.abc import Iterator
from bson_codec import bson_error
from compile.ast import ast_library
from compile.ast_io import parse_compiled
from errors import warning, output_message
from runtime.environment import address_space
from runtime.environment import scope
from runtime.environment import storage_cell
from runtime.values import type_object
from runtime.values import instance
from runtime.values import code_value
from runtime.values import builtin_function
from runtime.values import python_function
from runtime.values import python_lazy_module
from runtime.values import matcher_value
from runtime.values import runtime_error
from runtime.values import throw_signal
from runtime.values import exit_signal
from runtime.values import return_signal
from runtime.values import break_signal
from runtime.values import contiune_signal
from runtime import system_api

# 语言层递归上限：按 Tanex Script 函数调用的嵌套层数计算，与 Python 栈帧数无关
tanex_recursion_limit = 1000

# 每层 Tanex Script 调用大致占用 10~20 个 Python 栈帧（含控制流库函数的
# 转发与实参深拷贝）；给足余量，保证语言层的计数先触发，而不是先抛
# Python RecursionError 让递归次数判定失真。
_python_frames_per_ts_call = 40

def ensure_python_recursion_limit():
    needed = tanex_recursion_limit * _python_frames_per_ts_call
    if sys.getrecursionlimit() < needed:
        sys.setrecursionlimit(needed)

_arith_slot = {
    '+': 'addition',
    '-': 'subtract',
    '*': 'multiply',
    '/': 'divide',
    '\\': 'exactly_divisible',
    '%': 'modulo',
    '^': 'power'
}
_cmp_slot = {
    '>': 'greater',
    '<': 'less',
    '>=': 'greater_equal',
    '<=': 'less_equal',
    '==': 'equal',
    '!=': 'not_equal'
}
_fallback_map = {
    '>': [['less', 'equal'], 'or'],
    '<': [['greater', 'equal'], 'or'],
    '>=': [['less'], 'not'],
    '<=': [['greater'], 'not'],
    '==': [['not_equal'], 'not'],
    '!=': [['equal'], 'not']
}

# 运算符反向兜底映射：左操作数无对应方法时，尝试右操作数的 other_<method>
# 例如 a + b：先试 a.addition(b)，失败则试 b.other_addition(a)
_other_arith_slot = {op: 'other_' + method for op, method in _arith_slot.items()}
_other_cmp_slot = {op: 'other_' + method for op, method in _cmp_slot.items()}

# 引导库中可投出的错误类型名，顶层未捕获的 <- 抛出值按这些名字标注错误类型
_error_type_names = frozenset(
    {
        'error',
        'warning',
        'type_error',
        'name_error',
        'import_error',
        'index_error',
        'arg_error',
        'value_error',
        'arith_error',
        'control_error',
        'io_error',
        'key_error',
        'zero_division_error',
        'attribute_error',
        'keyboard_interrupt'
    }
)

# python_api 桥接：不能用作 TanexScript 成员名的保留词。
# 与 tokenizer 的 _non_value_words / _keyword_aliases 保持一致，避免
# python_api.foo.return 这类成员名在解析阶段被当成关键字。
_py_reserved_names = frozenset(
    {
        'return',
        'break',
        'contiune',
        'in',
        'type_of',
        'import',
        'and',
        'or',
        'not',
        'is',
        'delete',
        'help',
        'self',
        'true',
        'false',
        'none',
        'public'
    }
)

# 写回失败回滚时用来区分「属性原本不存在」与「属性值恰好是 None」
_py_missing = object()

# 投影时不能展开的 Python 内部对象：generator.gi_frame -> f_globals -> 整个
# 模块命名空间这类对象图会无限 / 爆炸式展开，曾导致解释器卡死。
_py_internal_types = tuple(
    (t for t in (
        getattr(types, 'ModuleType', None),
        getattr(types, 'FrameType', None),
        getattr(types, 'CodeType', None),
        getattr(types, 'TracebackType', None),
        getattr(types, 'GeneratorType', None),
        getattr(types, 'CoroutineType', None),
        getattr(types, 'AsyncGeneratorType', None)
    ) if t is not None)
)

# 一次转换最多产生的投影节点数 / 迭代器最多物化的元素数（兜底，防卡死）
_py_max_projection_nodes = 2000
_py_max_iter_items = 10000
_copy_skip = frozenset(
    {
        'addable',
        'external_read_only',
        'inherit',
        'parents',
        'readonly',
        'sealed',
        'closed'
    }
)
_dump_skip = frozenset(
    {
        'inherit',
        'initialize',
        'boolean',
        'string',
        'index',
        'addition',
        'subtract',
        'multiply',
        'divide',
        'exactly_divisible',
        'modulo',
        'power',
        'greater',
        'less',
        'greater_equal',
        'less_equal',
        'equal',
        'not_equal',
        'compare',
        'positive',
        'negative',
        'addable',
        'external_read_only',
        'public'
    }
)

class interpreter(object):

    def __init__(self):
        ensure_python_recursion_limit()

        # 语言层递归深度：execute_function 每进入一层 +1、退出 -1，
        # 到 tanex_recursion_limit 时抛「递归超限」，与 Python 栈帧数无关。
        self._ts_call_depth = 0
        self.address_space = address_space()
        self.global_scope = scope()
        self.type_type: type_object | None = None
        self._none_fallback: instance | None = None
        self._core_placeholders = {}

        # 对象 → 存储地址缓存：类型匹配要按地址比较父子关系，避免每次线性扫描
        # address_space。缓存里保留对象强引用，防止 id 被复用后错配。
        self._address_cache = {}

        # 成员赋值目标暂存：_assign_target 记下 (对象, 成员名)，
        # 赋值写完后由 _apply_member_write_hook 补上 inherit 的继承语义
        self._member_target = None

        # python_api 桥接：Python 对象 → TanexScript wrapper 的缓存。
        # {id(py_obj): (py_obj, wrapper)}，强引用 py_obj 防止 id 被复用；
        # 保证同一 Python 对象始终映射为同一个 wrapper（身份一致）。
        self._py_obj_cache = {}

        # 实时投影刷新时的重入保护：记录正在同步的 wrapper id，
        # 避免 Python 侧循环引用（a.b -> b.a）造成无限递归。
        self._py_sync_active = set()

        # 执行容器自身的方法（list.append / dictionary.index_set 等）期间，
        # 必须暂停该容器的读时同步：引导库会先改 head/tail 再改 size，
        # 中途同步会把半完成的结构当成「TS 侧写入」提前吸收，破坏 size。
        self._py_sync_suppressed = {}

        # 单次 Python→TanexScript 转换的投影节点计数（防对象图爆炸卡死）
        self._py_projection_count = 0
        self.annotations = {}
        self._public_names = set()
        self._bootstrap_names = set()
        self._outside_bootstrap = False
        self._io_type: instance | None = None
        self._loaded_libs: dict[str, instance] = {}

        # 库注解空间：{导入名: {目标: 注解内容}}，import 时单独存放，不污染全局
        self.lib_annotations: dict[str, dict[str, str]] = {}

        # 按库路径暂存注解表，供 eval_import 绑定到导入名
        self._lib_annotation_tables: dict[str, dict[str, str]] = {}

        # 运行时错误定位上下文：当前正在执行的源文件与最近求值节点位置
        self._current_file: str | None = None
        self._current_pos: list | None = None

        # 调用链回溯帧栈：[(文件, 行, 列, 描述)]，进入函数/代码块时压帧，退出时弹帧
        self._frame_stack: list[tuple] = []

        # 断点调试器：-d/--debug 启动时注入
        self._debugger = None

        # -r 透传的程序参数：set_program_args 注入，运行用户程序前生成 args 引导库
        self.program_args: list | None = None

        # 程序目录：set_program_dir 注入，运行用户程序前生成 path 引导库
        self._program_dir: str | None = None

    # 接收 -r 后透传的程序参数（list[str]），供 args 引导库使用
    def set_program_args(self, program_args):
        self.program_args = list(program_args or [])

    # 接收用户程序所在目录（绝对路径），供 path 引导库使用
    def set_program_dir(self, program_dir):
        self._program_dir = os.path.abspath(program_dir) if program_dir else None

    # 在当前文件上下文执行语句列表；错误冒泡出边界时补上定位信息
    def _run_in_file(self, statements, file):
        saved_file = self._current_file
        saved_pos = self._current_pos
        if file:
            self._current_file = file
        self._current_pos = None
        self._push_frame('<模块>')
        try:
            return self.run_statements(statements)
        except throw_signal as signal:
            # 未被 | 捕获的抛出值：转成带类型的运行时错误再冒泡，避免顶层显示 <throw>
            err = self._thrown_to_runtime_error(signal.value)
            self._attach_trace(err)
            err.annotate(self._current_file, self._current_pos)
            raise err
        except runtime_error as e:
            self._attach_trace(e)
            e.annotate(self._current_file, self._current_pos)
            raise
        finally:
            self._pop_frame()
            self._current_file = saved_file
            self._current_pos = saved_pos

    # 调用链回溯：压入一帧（用进入前的文件与最近求值位置作为调用点）
    def _push_frame(self, label):
        pos = self._current_pos
        self._frame_stack.append(
            (
                self._current_file,
                pos[0] if pos else None,
                pos[1] if pos else None,
                label
            )
        )

    # 调用链回溯：弹出最外层帧
    def _pop_frame(self):
        if self._frame_stack:
            self._frame_stack.pop()

    # 异常冒泡时挂一次完整调用链快照（只挂首次，避免外层覆盖）
    def _attach_trace(self, e):
        if getattr(e, 'trace', None) is None:
            e.trace = list(self._frame_stack)

    # 从函数调用表达式提取回溯帧描述（foo 或 obj.method）
    def _frame_label_from_call(self, name_node):
        if next(iter(name_node)) == 'name':
            return name_node['name']['value']
        if next(iter(name_node)) == 'member':
            left = name_node['member']['left']
            right = name_node['member']['right']
            if next(iter(left)) == 'name' and next(iter(right)) == 'name':
                return left['name']['value'] + '.' + right['name']['value']
            return '<方法>'
        return '<调用>'

    # 在指定文件上下文中求值单个节点（如函数默认值表达式），求值后恢复上下文
    def _eval_in_file(self, node, env, file):
        saved_file = self._current_file
        saved_pos = self._current_pos
        if file:
            self._current_file = file
        self._current_pos = None
        try:
            return self.eval_node(node, env)
        finally:
            self._current_file = saved_file
            self._current_pos = saved_pos

    # 从编译产物路径推导同名源码路径（.tscc/.tscl -> .tsuc），
    # 源码存在时优先指向源码，便于错误展示代码行
    @staticmethod
    def _resolve_source_path(compiled_path):
        if compiled_path.endswith('.tsuc'):
            return compiled_path
        if compiled_path.endswith(('.tscc', '.tscl')):
            cand = compiled_path[:-5] + '.tsuc'
            if os.path.exists(cand):
                return cand
        return compiled_path

    # 启动阶段：建立核心类型骨架
    def init_core(self):
        self.type_type = type_object('type_type')
        self.type_type.inherit = self.type_type

        # type_type 自身没有继承目标；list 类型由 bootstrap 定义，此时只能记
        # Python 属性，等首次访问 parents 时再补建常量成员
        self.type_type._parent_addresses = []
        self.type_type.members['addable'] = self.address_space.allocate(1)
        self.type_type.members['initialize'] = self.address_space.allocate(
            builtin_function(self._builtin_type_initialize, 'type_type.initialize')
        )
        cell = self.address_space.allocate(self.type_type)
        cell.is_const = True
        self.global_scope.declare('type_type', cell)
        for name in (
            'integer',
            'string',
            'number',
            'boolean',
            'none_type',
            'infinite_type',
            'nan_type',
            'list',
            'code',
            'address',
            'error',
            'warning',
            'library'
        ):
            typ = instance(self.type_type)
            typ.inherit = self.type_type
            cell = self.address_space.allocate(typ)
            cell.is_const = True
            self.global_scope.declare(name, cell)
            self._core_placeholders[name] = typ
        self._none_fallback = instance(self._core_placeholders['none_type'])
        import_fn = builtin_function(self._builtin_import, 'import')
        cell = self.address_space.allocate(import_fn)
        cell.is_const = True
        self.global_scope.declare('import', cell)

        # poly_function 分派辅助：读取函数（lambda / code_value）的参数类型标注，
        # 返回“参数类型列表的列表”，每个元素是该位置参数允许的类型对象列表。
        param_types_fn = builtin_function(self._builtin_param_types, 'param_types')
        cell = self.address_space.allocate(param_types_fn)
        cell.is_const = True
        self.global_scope.declare('param_types', cell)

        # poly_function 分派辅助：把列表元素作为位置参数展开调用函数，
        # 即 invoke(func, args_list) 等价于 func(args_list[0], args_list[1], ...)。
        invoke_fn = builtin_function(self._builtin_invoke, 'invoke')
        cell = self.address_space.allocate(invoke_fn)
        cell.is_const = True
        self.global_scope.declare('invoke', cell)

        # poly_function 分派辅助：判断实参值是否匹配某位置的声明类型列表。
        # 在解释器内部按类型名比较（带 integer/number 互认），不依赖 TanexScript 层 == 身份。
        arg_matches_fn = builtin_function(self._builtin_arg_matches, 'arg_matches_type')
        cell = self.address_space.allocate(arg_matches_fn)
        cell.is_const = True
        self.global_scope.declare('arg_matches_type', cell)

        # 匹配器辅助：match_value(值, 匹配器) -> boolean，供类型 match 成员调用
        match_fn = builtin_function(self._builtin_match_value, 'match_value')
        cell = self.address_space.allocate(match_fn)
        cell.is_const = True
        self.global_scope.declare('match_value', cell)

        # 匹配器构造：matcher_of(类型, 参数...)
        maker_fn = builtin_function(self._builtin_matcher_of, 'matcher_of')
        cell = self.address_space.allocate(maker_fn)
        cell.is_const = True
        self.global_scope.declare('matcher_of', cell)

        # 连续空间分配辅助：~alloc_space(n) 返回 n 个连续空间的起始地址整数。
        # 仅供引导库实现 list 的动态扩容使用，不是语言语法的一部分。
        alloc_fn = builtin_function(self._builtin_alloc_space, 'alloc_space')
        cell = self.address_space.allocate(alloc_fn)
        cell.is_const = True
        self.global_scope.declare('alloc_space', cell)

        # 标准库辅助：库层无法直接完成的转换、反射与控制台整段读取。
        standard_helpers = (
            ('_convert_to_string', self._builtin_convert_to_string),
            ('_reflect_type_name', self._builtin_reflect_type_name),
            ('_reflect_member_names', self._builtin_reflect_member_names),
            ('_reflect_has_member', self._builtin_reflect_has_member),
            ('_reflect_get_member', self._builtin_reflect_get_member),
            ('_read_standard_input_all', self._builtin_read_standard_input_all)
        )
        for name, handler in standard_helpers:
            cell = self.address_space.allocate(builtin_function(handler, name))
            cell.is_const = True
            self.global_scope.declare(name, cell)

        system_fn = builtin_function(self._builtin_system_call, '_system_call')
        cell = self.address_space.allocate(system_fn)
        cell.is_const = True
        self.global_scope.declare('_system_call', cell)

    def _builtin_system_call(self, interp, receiver, args):
        module = self._ts_to_py(receiver)
        if not args:
            raise runtime_error('_system_call 缺少操作名', type = 'arg_error')
        operation = self._ts_to_py(args[0])
        py_args = []
        if len(args) > 1 and isinstance(args[1], instance) and self._is_current('list', args[1].type):
            for value in self._list_to_py(args[1]):
                callable_value = isinstance(value, (code_value, builtin_function, python_function))
                if isinstance(value, instance):
                    callable_value = callable_value or self._is_current('function_type', value.type)
                    callable_value = callable_value or self._find_method(value, 'apply') is not None
                py_args.append(value if callable_value else self._ts_to_py(value))
        else:
            converted = self._ts_to_py(args[1]) if len(args) > 1 else []
            py_args = converted if isinstance(converted, list) else [converted]
        context = {
            'call': lambda function, values: self._call(
                function,
                [self.address_space.allocate(value) for value in values]
            )
        }
        try:
            result = system_api.dispatch(module, operation, py_args, context)
        except runtime_error:
            raise
        except Exception as error:
            raise runtime_error(
                '系统 API ' + str(module) + '.' + str(operation) + ' 调用失败: ' + type(error).__name__ + ': ' + str(error)
            )
        return self._py_to_ts(result)

    def _builtin_param_types(self, interp, receiver, args):
        func = receiver
        cv = self._as_code_value(func)
        name_lists = []
        for i in range(len(cv.params)):
            names = self._declared_type_names(cv, i)
            name_lists.append(
                self._build_list([self._build_string_from_py(n) for n in names])
            )
        return self._build_list(name_lists)

    def _declared_type_names(self, cv, index):
        # param_types 对外给的是类型名字符串列表（poly_function 按名分派），
        # 因此从已解析的类型值反查名称，而不是让调用方依赖类型对象身份。
        names = []
        for spec in self._declared_types(cv, index):
            if isinstance(spec, matcher_value):
                raise runtime_error('类型标注必须是类型名或类型名列表', type = 'type_error')
            name = self._type_name(spec)
            if name != '<未知类型>':
                names.append(name)
        return names

    def _as_code_value(self, func):
        if isinstance(func, code_value):
            return func
        if isinstance(func, instance) and self._is_current('function_type', func.type):
            code_cell = func.members.get('code')
            if code_cell is None or not isinstance(code_cell.value, code_value):
                raise runtime_error('function 值缺少 code', type = 'type_error')
            return code_cell.value
        raise runtime_error('param_types 仅支持函数（lambda / code_value / function_type 实例）', type = 'type_error')

    def _builtin_invoke(self, interp, receiver, args):
        func = receiver
        if not args:
            raise runtime_error('invoke 需要两个参数：函数与实参列表', type = 'arg_error')
        arg_list = args[0]
        if not (isinstance(arg_list, instance) and self._is_current('list', arg_list.type)):
            raise runtime_error('invoke 第二个参数必须是列表', type = 'type_error')
        py_args = self._list_to_py(arg_list)
        cells = [self.address_space.allocate(v) for v in py_args]
        return self._call(func, cells)

    def _builtin_arg_matches(self, interp, receiver, args):
        # receiver：实际实参值；args[0]：该位置声明的类型名字符串列表（list of string）。
        # 在解释器内部用 _type_of 取实参类型名，再与声明类型名逐个比较（含 integer/number 互认），
        # 不依赖类型对象身份或 TanexScript 层 ==，分派稳健。
        actual = self._type_of(receiver)
        actual_name = self._type_name(actual)
        if not args:
            raise runtime_error('arg_matches_type 需要两个参数：实参与声明类型名称列表', type = 'arg_error')
        decl_list = args[0]
        if not (isinstance(decl_list, instance) and self._is_current('list', decl_list.type)):
            raise runtime_error('arg_matches_type 第二个参数必须是类型名称列表', type = 'type_error')
        for item in self._list_to_py(decl_list):
            decl_name = self._string_to_py(item) if isinstance(item, instance) else str(item)
            if self._type_name_equal(actual_name, decl_name):
                return True
        return False

    def _builtin_convert_to_string(self, interp, receiver, args):
        if isinstance(receiver, int) and (not isinstance(receiver, bool)):
            return self._build_string_from_py(str(receiver))
        return self._build_string_from_py(self._string_to_py(receiver))

    def _builtin_reflect_type_name(self, interp, receiver, args):
        return self._build_string_from_py(self._type_name(self._type_of(receiver)))

    def _builtin_reflect_member_names(self, interp, receiver, args):
        names = []
        seen_names = set()
        seen_objects = set()
        current = receiver
        while current is not None and id(current) not in seen_objects:
            seen_objects.add(id(current))
            if isinstance(current, (instance, type_object)):
                for name in current.members:
                    if name not in seen_names:
                        seen_names.add(name)
                        names.append(name)
            current = self._get_inherit(current)
        return self._build_list([self._build_string_from_py(name) for name in names])

    def _builtin_reflect_has_member(self, interp, receiver, args):
        if not args:
            raise runtime_error('reflect_has_member 需要成员名参数', type = 'arg_error')
        name = self._string_to_py(args[0])
        return self._boolean(self._find_member_cell(receiver, name) is not None)

    def _builtin_reflect_get_member(self, interp, receiver, args):
        if not args:
            raise runtime_error('reflect_get_member 需要成员名参数', type = 'arg_error')
        name = self._string_to_py(args[0])
        cell = self._find_member_cell(receiver, name)
        if cell is None:
            raise runtime_error('成员不存在: ' + name, type = 'attribute_error')
        return cell.value

    def _builtin_read_standard_input_all(self, interp, receiver, args):
        return self._build_string_from_py(sys.stdin.read())

    # 把 Tanex 侧的 integer 值转成 Python int，供连续空间分配使用。
    def _as_py_int(self, value):
        if isinstance(value, bool):
            raise runtime_error('alloc_space: 数量必须是整数', type = 'type_error')
        if isinstance(value, int):
            return value
        if isinstance(value, instance):
            cell = value.members.get('value')
            if cell is not None and isinstance(cell.value, int):
                return cell.value
        raise runtime_error('alloc_space: 数量必须是整数', type = 'type_error')

    # 引导库专用：分配 n 个连续存储单元，返回首单元地址整数。
    def _builtin_alloc_space(self, interp, receiver, args):
        # 普通函数调用时第一个实参落在 receiver 上（与 param_types 等内置函数一致）
        value = args[0] if args else receiver
        if value is None:
            raise runtime_error('alloc_space: 缺少数量参数', type = 'arg_error')
        count = self._as_py_int(value)
        if count < 1:
            raise runtime_error('alloc_space: 数量必须 >= 1', type = 'value_error')
        cells = [self.address_space.allocate() for _ in range(count)]
        return cells[0].address

    def _type_name_equal(self, a, b):
        # 类型名相容：同名，或 integer/number 互认
        if a == b:
            return True
        if a == 'integer' and b == 'number' or (a == 'number' and b == 'integer'):
            return True
        return False

    def _builtin_type_initialize(self, interp, receiver, args):
        # 构造可带多个继承目标：type_type{a, b} 表示同时继承 a 与 b，
        # 成员冲突时按继承表顺序取靠前者（a 优先于 b）
        parents = []
        for arg in args:
            if not isinstance(arg, (instance, type_object)):
                raise runtime_error('type_type: 继承必须是类型', type = 'type_error')
            if isinstance(arg, instance) and arg.type is not self.type_type:
                raise runtime_error('type_type: 继承必须是类型', type = 'type_error')
            parents.append(arg)

        # 无参构造保持原语义：隐式继承 type_type，parents 为空表
        if not parents:
            self.set_member(receiver, 'inherit', self.type_type)
            self._set_type_parents(receiver, [])
            return receiver

        for parent in parents:
            self._check_inherit_allowed(parent)

        # inherit 记录继承表的第一项；全部继承目标另记在常量成员 parents（地址表）
        self._set_own_member(receiver, 'inherit', parents[0])
        self._inherit_members(receiver, parents)
        self._set_type_parents(receiver, parents)
        return receiver

    # 解析编译产物，兼容 BSON 字节、JSON 文本与已解析的对象
    def _parse_json_or_raise(self, content, path):
        try:
            return parse_compiled(content, path)
        except (bson_error, TypeError, ValueError) as e:
            raise runtime_error(
                f'无法解析文件: {path}，无法运行（{e}）',
                type = 'io_error'
            )

    # 读取并解析编译产物文件，失败时给出中文报错
    def _load_json_file(self, path):
        with open(path, 'rb') as f:
            content = f.read()
        return self._parse_json_or_raise(content, path)

    # 运行用户程序前注入运行时引导常量（在 init_core / load_bootstrap 之后调用）。
    # 注入三件套：
    #   args          仅当已接收 program_args（-r 透传）时注入，list of string，
    #                 argv[0] 为程序名，其余为 -r 后透传的参数；长度用 args.size，
    #                 按下标 args[i] 取第 i 个参数。
    #   path          程序目录（用户程序所在目录），string；未显式设置时回退当前工作目录。
    #                 REPL 模式下没有用户程序，填充为 none。
    #   program_path  TanexScript 安装目录，string；用于 import program_path + "/libary/xxx"
    #                 以绝对路径引入库文件，适配不同环境。
    def inject_args(self, repl_mode = False):
        # program_path：优先复用预编译器的安装目录解析（libary 所在上级），
        # 失败时回退为解释器所在目录的上级
        here = os.path.dirname(os.path.abspath(__file__))
        try:
            from compile.preprocessor.preprocessor import preprocessor

            program_path = preprocessor._stdlib_root()
        except Exception:
            program_path = os.path.normpath(os.path.join(here, '..'))
        if self.program_args is not None:
            args = self._build_list([self._build_string_from_py(a) for a in self.program_args])
            cell = self.address_space.allocate(args)
            cell.is_const = True
            cell.initialized = True
            self.global_scope.declare('args', cell)
        if repl_mode:
            # REPL 没有"用户程序目录"，path 填充为 none（而非字符串）
            cell = self.address_space.allocate(self._get_none())
            cell.is_const = True
            cell.initialized = True
            self.global_scope.declare('path', cell)
        else:
            self._declare_const_string('path', self._program_dir or os.getcwd())
        self._declare_const_string('program_path', program_path)

    # 以 string 常量形式声明全局引导库
    def _declare_const_string(self, name, text):
        obj = self._build_string_from_py(text)
        cell = self.address_space.allocate(obj)
        cell.is_const = True
        cell.initialized = True
        self.global_scope.declare(name, cell)

    # python_api 桥接层
    # 目标：把 核心/python_api/ 下的 .py 文件投影成 TanexScript 可访问的
    # python_api 标识符，并支持 Python 值与 TanexScript 值双向转换。
    # 约定：
    #   - 文件名（去 .py）与目录名即成员名，必须是合法 TanexScript 标识符，
    #     非法或大小写折叠冲突时立即报错中止。
    #   - 每个 .py 模块投影为 library 类型的容器，成员来自 __all__，
    #     未定义 __all__ 时取 dir() 的公开名 + obj.__dict__ 的公开键。
    #   - Python 可调用对象 → python_function；其余对象 → object 类型投影。
    #   - 投影对象持有 py_obj 引用，ts_to_py 时直接还原原 Python 对象。
    # TanexScript 标识符规则与 tokenizer 完全一致：每个字符都必须是
    # isalpha() / '_' / 非 ASCII（ord > 127），数字一律不允许。
    def _py_valid_identifier(self, name):
        if not isinstance(name, str) or not name:
            return False
        for ch in name:
            if not (ch.isalpha() or ch == '_' or ord(ch) > 127):
                return False
        return name not in _py_reserved_names

    # 取一个 Python 对象应暴露的成员名（__all__ 优先，否则公开名 + __dict__）
    def _py_member_names(self, obj):
        all_names = getattr(obj, '__all__', None)
        if isinstance(all_names, (list, tuple)) and all((isinstance(n, str) for n in all_names)):
            for n in all_names:
                if not self._py_valid_identifier(n):
                    raise runtime_error('python_api: __all__ 中的名字不是合法标识符: ' + n, type = 'import_error')
            return list(all_names)
        names = set()

        # dir() 已涵盖类属性、方法、继承成员；再跳过「模块 / frame / code /
        # generator」这类内部对象，否则展开 os/sys 或 gi_frame 会派生出
        # 成百上千个成员甚至无限递归。__all__ 分支不做过滤（尊重显式导出）。
        try:
            dir_names = dir(obj)
        except Exception:
            dir_names = []
        for n in dir_names:
            if not isinstance(n, str) or n.startswith('_'):
                continue
            try:
                if isinstance(getattr(obj, n), _py_internal_types):
                    continue
            except Exception:
                continue
            names.add(n)

        # 动态注入的实例属性（某些对象不出现在 dir() 中）
        try:
            d = getattr(obj, '__dict__', None)
        except Exception:
            d = None
        if isinstance(d, dict):
            names.update(
                (k for k in d if isinstance(k, str) and (not k.startswith('_')) and (not isinstance(d[k], _py_internal_types)))
            )

        # __slots__ 类没有 __dict__，显式沿继承链收集槽名
        try:
            for cls in type(obj).__mro__:
                slots = cls.__dict__.get('__slots__')
                if slots is None:
                    continue
                if isinstance(slots, str):
                    slots = (slots,)
                try:
                    names.update(
                        (s for s in slots if isinstance(s, str) and (not s.startswith('_')))
                    )
                except TypeError:
                    continue
        except Exception:
            pass
        return sorted((n for n in names if self._py_valid_identifier(n)))

    # 引导库里 `*** object = type_type{}` 定义的类型。
    # bootstrap.tscc 已与 bootstrap.tsuc 同步、包含该声明；这里保留兜底：
    # 若使用者换回旧版编译产物或自行裁剪引导库，仍按同样语义补建，
    # 保证投影挂在 object 类型上，而不是悄悄退化成 type_type。
    def _py_ensure_object_type(self):
        typ = self._resolve_global('object')
        if typ is not None:
            return typ
        typ = instance(self.type_type)
        typ.inherit = self.type_type
        cell = self.address_space.allocate(typ)
        cell.is_const = True
        cell.initialized = True
        self.global_scope.declare('object', cell)
        return typ

    # 建一个「透明句柄」实例：值传递时不被深拷贝，并持有原始 Python 对象
    def _py_make_object(self, obj, type_name = 'object'):
        if type_name == 'object':
            typ = self._py_ensure_object_type()
        else:
            typ = self._resolve_global(type_name)
        if typ is None:
            typ = self.type_type
        wrapper = instance(typ)
        wrapper._py_opaque = True
        wrapper.py_obj = obj
        return wrapper

    # python_api / 子包 / 模块容器统一用 library 类型（库语义 + 调用时不注入 receiver）
    def _py_make_container(self, obj = None):
        return self._py_make_object(obj, 'library')

    def _py_merge_module(self, container, mod, _seen = None):
        if mod is None:
            return container
        if _seen is None:
            _seen = {}
        for name in self._py_member_names(mod):
            try:
                attr = getattr(mod, name)
            except Exception:
                continue
            self._set_own_member(container, name, self._py_to_ts(attr, _seen))
        return container

    def _py_wrap_module(self, mod):
        key = id(mod)
        cached = self._py_obj_cache.get(key)
        if cached is not None and cached[0] is mod:
            return cached[1]
        wrapper = self._py_make_container(mod)
        self._py_obj_cache[key] = (mod, wrapper)
        self._py_merge_module(wrapper, mod, {key: wrapper})
        self._py_mark_live(wrapper, mod, 'named')
        return wrapper

    # 投影「惰性实时读取」
    # 静态快照的问题：投影生成之后，Python 侧再修改 list / dict / 对象属性 /
    # 模块成员时，TanexScript 侧看到的仍是旧值。这里改成「读时同步」：
    # 投影 wrapper 打 _py_live 标记，每次成员 / 方法 / 下标访问之前，
    # 才按 Python 侧当前状态按需刷新，而不是转换时一次性复制全部内容。
    #   named    : 对象 / 模块，逐成员 getattr 实时取值，支持新增 / 移除成员
    #   sequence : list / tuple / set，签名变化时才重建 TS 链表 head/tail/size
    #   mapping  : dict，签名变化时才重建 TS dictionary 的 buckets/size
    # 刷新只覆盖已有 cell 的 value，不替换 cell 对象，因此引用别名、
    # _py_writeback 标记都不会丢失。
    def _py_same(self, a, b):
        if a is b:
            return True
        try:
            eq = a == b
            return isinstance(eq, bool) and eq
        except Exception:
            return False

    # 容器签名：标量按值、其它对象按 id。这样既能在 append / 替换 / 删除时
    # 触发重建，又能在「同一个嵌套对象原地改属性」时不必重建（嵌套对象
    # 自己也是 named 投影，其成员访问会各自实时同步）。
    def _py_scalar_signature(self, v):
        name = type(v).__name__
        if v is None or isinstance(v, (bool, int, float, str, bytes)):
            try:
                hash(v)
            except Exception:
                return (name, id(v))
            return (name, v)
        return (name, id(v))

    def _py_container_signature(self, raw, kind):
        try:
            if kind == 'sequence':
                return tuple((self._py_scalar_signature(v) for v in raw))
            return tuple(
                ((self._py_scalar_signature(k), self._py_scalar_signature(v)) for k, v in raw)
            )
        except Exception:
            return None

    def _py_mark_live(self, wrapper, py_obj, kind):
        # 透明句柄：值传递不克隆，ts_to_py 直接还原原 Python 对象
        wrapper._py_opaque = True
        wrapper.py_obj = py_obj
        wrapper._py_live = kind
        wrapper._py_live_names = set()
        wrapper._py_live_values = {}
        wrapper._py_live_sig = None
        if kind in ('sequence', 'mapping'):
            # 首次登记时记下签名，避免第一次访问就做一次无意义的重建
            try:
                raw = tuple(py_obj) if kind == 'sequence' else tuple(py_obj.items())
                wrapper._py_live_sig = self._py_container_signature(raw, kind)
            except Exception:
                pass

            # 记录「上一次同步后 TS 侧的内容」，用于识别 TS 侧是否发生了写入
            wrapper._py_live_ts_snapshot = self._py_ts_container_values(wrapper, kind)
        return wrapper

    def _py_sync_live(self, obj):
        if not isinstance(obj, instance):
            return
        kind = getattr(obj, '_py_live', None)
        if kind is None:
            return
        key = id(obj)
        if key in self._py_sync_active or self._py_sync_suppressed.get(key, 0):
            return
        py_obj = getattr(obj, 'py_obj', None)
        if py_obj is None:
            return
        self._py_sync_active.add(key)
        try:
            if kind == 'named':
                self._py_sync_named(obj, py_obj)
            elif kind in ('sequence', 'mapping'):
                self._py_sync_container(obj, py_obj, kind)
        finally:
            self._py_sync_active.discard(key)

    # 只写 value，保留 cell 身份（引用别名 / 写回标记都挂在 cell 上）
    def _py_write_live_cell(self, obj, name, value):
        cell = obj.members.get(name)
        if cell is None:
            cell = self.address_space.allocate()
            obj.members[name] = cell
        try:
            self.address_space.write(cell, value)
        except Exception:
            cell.value = value
        return cell

    def _py_sync_named(self, obj, py_obj):
        try:
            names = self._py_member_names(py_obj)
        except Exception:
            return
        prev_values = getattr(obj, '_py_live_values', None)
        if prev_values is None:
            prev_values = {}
            obj._py_live_values = prev_values
        current = set()
        for name in names:
            try:
                attr = getattr(py_obj, name)
            except Exception:
                continue
            current.add(name)

            # 值未变化时不做转换、也不重写 cell，避免每次访问都产生新 wrapper；
            # 但成员本身若是容器投影，仍需单独同步（TS 侧可能刚写过它）
            if name in prev_values and self._py_same(prev_values[name], attr):
                projected = obj.members.get(name)
                if projected is not None and isinstance(projected.value, instance) and (getattr(projected.value, '_py_live', None) is not None):
                    self._py_sync_live(projected.value)
                continue
            try:
                value = self._py_to_ts(attr)
            except Exception:
                continue
            self._py_write_live_cell(obj, name, value)
            prev_values[name] = attr
        prev_names = getattr(obj, '_py_live_names', None) or set()
        for name in prev_names - current:
            if obj.members.get(name) is not None:
                self._py_write_live_cell(obj, name, self._get_none())
            prev_values.pop(name, None)
        obj._py_live_names = current

    # 读取 TanexScript 侧容器当前内容，转换成 Python 值，用于判断 TS 侧是否改写过。
    # 注意必须直接读 members，不能走 _find_member_cell，否则会重入同步。
    def _py_ts_container_values(self, obj, kind):
        try:
            if kind == 'sequence':
                return [self._ts_to_py(v) for v in self._list_to_py(obj)]
            return self._ts_dict_to_py(obj)
        except Exception:
            return None

    # TanexScript 侧写过容器时，把内容写回原 Python 容器（list / dict 原地更新）。
    # tuple / set 等不可变容器保持只读语义：TS 侧的改动不会污染原对象。
    def _py_absorb_container(self, py_obj, ts_values, kind):
        try:
            if kind == 'sequence':
                if isinstance(py_obj, list):
                    py_obj[:] = ts_values
            elif isinstance(py_obj, dict):
                py_obj.clear()
                py_obj.update(ts_values)
        except Exception:
            pass

    def _py_sync_container(self, obj, py_obj, kind):
        # 双向同步：先判断 TS 侧是否发生过写入（append / index_set / delete_end …）。
        # 若 TS 侧内容与上次同步后的快照不同，说明是 TS 侧改的，把它推回 Python；
        # 否则按 Python 侧当前状态刷新 TS。两侧同时改时以 TS 侧写入为准。
        ts_now = self._py_ts_container_values(obj, kind)
        snapshot = getattr(obj, '_py_live_ts_snapshot', _py_missing)
        ts_changed = ts_now is not None and snapshot is not _py_missing and (not self._py_same(ts_now, snapshot))
        if ts_changed:
            self._py_absorb_container(py_obj, ts_now, kind)
        try:
            raw = tuple(py_obj) if kind == 'sequence' else tuple(py_obj.items())
        except Exception:
            return
        sig = self._py_container_signature(raw, kind)
        if not ts_changed and sig is not None and (getattr(obj, '_py_live_sig', None) == sig):
            return
        if kind == 'sequence':
            values = []
            for v in raw:
                try:
                    values.append(self._py_to_ts(v))
                except Exception:
                    return
            fresh = self._build_list(values)
            member_names = ('data', 'size', 'capacity', '_space_size')
        else:
            fresh = self._make_dictionary_from_py({})
            for k, v in raw:
                key_text = k if isinstance(k, str) else str(k)
                try:
                    self._dictionary_set_key(
                        fresh,
                        key_text,
                        self._py_to_ts(v)
                    )
                except Exception:
                    return
            member_names = ('buckets', 'bucket_count', 'size')
        for name in member_names:
            fc = fresh.members.get(name)
            if fc is None:
                continue
            self._py_write_live_cell(obj, name, fc.value)
        obj._py_live_sig = sig
        obj._py_live_ts_snapshot = self._py_ts_container_values(obj, kind)

    # 兼容旧的刷新入口：_py_to_ts 命中缓存时，改为触发一次读时同步
    def _py_refresh_object(self, wrapper, obj, _seen):
        self._py_sync_live(wrapper)

    # 为 python_api 对象投影的成员赋值登记「写回原始 Python 对象」信息。
    # 只挂在赋值目标 cell 上：解释器内部刷新成员不走赋值路径，不会误触发写回。
    def _py_tag_writeback(self, obj, name, cell):
        # 只认「透明句柄 + 持有原 Python 对象」，不依赖类型对象身份比较
        # （bootstrap 里的类型副本曾导致按身份判断失效）。
        if isinstance(obj, instance) and getattr(obj, '_py_opaque', False):
            # 容器投影（list / dict）的结构成员 head / tail / size / buckets
            # 由引导库方法内部维护，不能当作 Python 对象属性写回；
            # 容器内容的双向同步由 _py_sync_container 统一处理。
            if getattr(obj, '_py_live', None) in ('sequence', 'mapping'):
                return cell
            py_obj = getattr(obj, 'py_obj', None)
            if py_obj is not None:
                cell._py_writeback = (py_obj, name)
        return cell

    # 写回 Python 对象。TS 侧 cell 在调用本方法前已经写入新值，
    # 因此失败时必须把 cell 与 Python 属性一起回滚，否则会出现
    # 「TS 显示新值、Python 仍是旧值」的撕裂状态。
    # old_value 用 _py_missing 区分「调用方没提供旧值」与「旧值就是 None」。
    def _py_apply_writeback(self, cell, value, old_value = _py_missing):
        wb = getattr(cell, '_py_writeback', None)
        if wb is None:
            return
        py_obj, name = wb
        had_old = old_value is not _py_missing

        # 记录 Python 侧旧值：property setter 可能在抛错前已经改了内部状态
        had_py = False
        py_old = None
        try:
            py_old = getattr(py_obj, name)
            had_py = True
        except Exception:
            pass
        try:
            py_value = self._ts_to_py(value)
            setattr(py_obj, name, py_value)
        except Exception as e:
            # 1) 回滚 TanexScript 侧 cell
            if had_old:
                try:
                    self.address_space.write(cell, old_value)
                except Exception:
                    cell.value = old_value

            # 2) 回滚 Python 侧属性（尽力而为，恢复失败不再二次抛错）
            try:
                if had_py:
                    setattr(py_obj, name, py_old)
                else:
                    try:
                        delattr(py_obj, name)
                    except Exception:
                        pass
            except Exception:
                pass
            raise runtime_error(
                'python_api: 无法写入成员 ' + name + ': ' + str(e) + '（已回滚）',
                type = 'import_error'
            )

        # 3) 成功但 setter 归一化 / 转换了值时（property / __setattr__），
        #    以 Python 侧读回值为准更新 TS cell，避免两侧语义分叉。
        try:
            read_back = getattr(py_obj, name)
        except Exception:
            return
        if not self._py_same(read_back, py_value):
            try:
                normalized = self._py_to_ts(read_back)
                self.address_space.write(cell, normalized)
            except Exception:
                cell.value = normalized

    # Python 值 → TanexScript 值
    def _py_to_ts(self, obj, _seen = None):
        if _seen is None:
            _seen = {}

            # 顶层调用开启一次新的投影预算；递归调用都带着 _seen，
            # 因此计数覆盖整棵对象图，超限时降级为不透明占位而非无限展开。
            self._py_projection_count = 0

        # 已经是 TanexScript 侧的值，原样返回
        if isinstance(obj, (python_function, type_object, code_value, builtin_function)):
            return obj
        if isinstance(obj, instance):
            # 已是 TanexScript 值（含 _py_opaque 透明句柄），原样返回
            return obj

        # 基础类型（值语义，不入缓存）
        if obj is None:
            return self._get_none()
        if isinstance(obj, bool):
            return self._boolean(obj)
        if isinstance(obj, int):
            return obj
        if isinstance(obj, float):
            return self._make_number_from_float(obj)
        if isinstance(obj, str):
            return self._build_string_from_py(obj)

        # 容器 / 对象：先查缓存防环、保身份
        key = id(obj)
        if key in _seen:
            return _seen[key]
        cached = self._py_obj_cache.get(key)
        if cached is not None and cached[0] is obj:
            wrapper = cached[1]
            _seen[key] = wrapper

            # 同一 Python 对象再次出现（例如方法返回 self）时触发读时同步，
            # 使 Python 侧的状态变更对 TanexScript 可见，同时保持 wrapper 身份不变。
            if isinstance(wrapper, instance) and getattr(wrapper, '_py_opaque', False):
                self._py_refresh_object(wrapper, obj, _seen)
            return wrapper

        # 预算兜底：对象图异常庞大时不再展开成员，只给一个透明句柄
        self._py_projection_count += 1
        if self._py_projection_count > _py_max_projection_nodes:
            wrapper = self._py_make_object(obj)
            self._py_obj_cache[key] = (obj, wrapper)
            _seen[key] = wrapper
            return wrapper

        # 迭代器 / 生成器：TanexScript 没有迭代器概念，直接投影会展开
        # gi_frame / gi_code 内部对象图（卡死）。一次性物化为 TS list，
        # 结果缓存到原对象，避免同一生成器被消耗两次。无限生成器按上限截断。
        if isinstance(obj, Iterator):
            items = []
            try:
                for item in obj:
                    if len(items) >= _py_max_iter_items:
                        break
                    items.append(item)
            except Exception:
                pass
            wrapper = self._py_to_ts(items, _seen)
            self._py_obj_cache[key] = (obj, wrapper)
            _seen[key] = wrapper
            return wrapper
        if isinstance(obj, (list, tuple, set, frozenset, bytes, bytearray)):
            wrapper = self._build_list([])
            self._py_obj_cache[key] = (obj, wrapper)
            _seen[key] = wrapper
            for item in obj:
                self._call_member(wrapper, 'append', [self._py_to_ts(item, _seen)])
            self._py_mark_live(wrapper, obj, 'sequence')
            return wrapper
        if isinstance(obj, dict):
            wrapper = self._make_dictionary_from_py({})
            self._py_obj_cache[key] = (obj, wrapper)
            _seen[key] = wrapper
            for k, v in obj.items():
                key_text = k if isinstance(k, str) else str(k)
                self._dictionary_set_key(wrapper, key_text, self._py_to_ts(v, _seen))
            self._py_mark_live(wrapper, obj, 'mapping')
            return wrapper
        if isinstance(obj, types.ModuleType):
            return self._py_wrap_module(obj)

        # 可调用（函数 / bound method / 类）→ python_function
        if callable(obj):
            wrapper = python_function(obj)
            self._py_obj_cache[key] = (obj, wrapper)
            _seen[key] = wrapper
            return wrapper

        # 其余 Python 对象 → 引导库 object 类型投影
        wrapper = self._py_make_object(obj)
        self._py_obj_cache[key] = (obj, wrapper)
        _seen[key] = wrapper
        for name in self._py_member_names(obj):
            try:
                attr = getattr(obj, name)
            except Exception:
                continue
            self._set_own_member(wrapper, name, self._py_to_ts(attr, _seen))
        self._py_mark_live(wrapper, obj, 'named')
        return wrapper

    # TanexScript 值 → Python 值（作为 python_function 的实参 / 返回值还原）
    def _ts_to_py(self, value):
        if isinstance(value, python_function):
            return value.py_callable
        if getattr(value, '_py_opaque', False):
            return value.py_obj
        if value is None or isinstance(value, (bool, int, float, str)):
            return value
        if isinstance(value, instance):
            if self._is_current('string', value.type):
                return self._string_to_py(value)
            if self._is_current('boolean', value.type):
                c = value.members.get('value')
                return bool(c.value) if c is not None else None
            if self._is_current('number', value.type):
                return self._number_to_py(value)
            if self._is_current('none_type', value.type):
                return None
            if self._is_current('list', value.type):
                return [self._ts_to_py(e) for e in self._list_to_py(value)]
            if self._is_current('dictionary', value.type):
                return self._ts_dict_to_py(value)

            # 原生 TanexScript 对象：尽力投影为 dict
            result = {}
            for name, c in value.members.items():
                if name.startswith('_') or c is None:
                    continue
                try:
                    result[name] = self._ts_to_py(c.value)
                except Exception:
                    continue
            return result
        return value

    # dictionary 实例 → Python dict（与 _dict_to_py 结构一致，但递归用 _ts_to_py）
    def _ts_dict_to_py(self, obj):
        result = {}
        buckets_cell = obj.members.get('buckets')
        if buckets_cell is None:
            return result
        for bucket in self._list_to_py(buckets_cell.value):
            if not isinstance(bucket, instance):
                continue
            for pair in self._list_to_py(bucket):
                items = self._list_to_py(pair)
                if len(items) < 2:
                    continue
                k = self._ts_to_py(items[0])
                try:
                    hash(k)
                except TypeError:
                    k = str(k)
                result[k] = self._ts_to_py(items[1])
        return result

    # 按点号模块名导入 Python 模块（调用方需保证包根已在 sys.path 中）
    def _py_import_module(self, dotted):
        try:
            return importlib.import_module(dotted)
        except Exception as e:
            raise runtime_error('python_api: 导入模块失败 ' + dotted + ': ' + str(e), type = 'import_error')

    # 由 .py 文件路径推算点号模块名：沿含 __init__.py 的目录逐级向上找包根，
    # 返回（包根的父目录, 点号模块名）。
    @staticmethod
    def _py_module_dotted(abs_path):
        folder = os.path.dirname(abs_path)
        parts = [os.path.splitext(os.path.basename(abs_path))[0]]
        while os.path.isfile(os.path.join(folder, '__init__.py')):
            parts.insert(0, os.path.basename(folder))
            folder = os.path.dirname(folder)
        if parts[-1] == '__init__':
            parts.pop()
        return folder, '.'.join(parts)

    # 按文件路径导入 Python 模块，返回（模块, 点号模块名）。
    # 包内模块走 import_module 以保留相对导入能力；独立 .py 用
    # spec_from_file_location 以独立名字加载，避免不同目录下同名模块串味。
    def _py_load_module_file(self, abs_path):
        root, dotted = self._py_module_dotted(abs_path)
        if root not in sys.path:
            sys.path.insert(0, root)
        if os.path.isfile(os.path.join(os.path.dirname(abs_path), '__init__.py')):
            return self._py_import_module(dotted), dotted
        name = '_tanex_py_' + hashlib.sha1(
            os.path.normcase(os.path.abspath(abs_path)).encode('utf-8')
        ).hexdigest()[:16]
        cached = sys.modules.get(name)
        if cached is not None:
            return cached, dotted
        spec = importlib.util.spec_from_file_location(name, abs_path)
        if spec is None or spec.loader is None:
            raise runtime_error('python_api: 无法加载模块 ' + abs_path, type = 'import_error')
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        try:
            spec.loader.exec_module(mod)
        except Exception as e:
            sys.modules.pop(name, None)
            raise runtime_error('python_api: 导入模块失败 ' + abs_path + ': ' + str(e), type = 'import_error')
        return mod, dotted

    # 递归扫描 Python 包目录，把子模块 / 子包登记为容器成员。
    # rel 是完整的点号前缀（如 'python_api.mathx.'），with_init 为 False
    # 时表示容器已合并过 __init__.py，不再挂惰性初始化标记。
    def _py_fill_package(self, container, dir_path, rel, with_init = True):
        entries = sorted(os.listdir(dir_path))

        def entry_name(entry):
            full = os.path.join(dir_path, entry)
            if os.path.isdir(full):
                if entry.startswith('__'):
                    return None
                return entry
            if entry.endswith('.py') and entry != '__init__.py':
                return entry[:-3]
            return None

        named = [(e, entry_name(e)) for e in entries]
        named = [(e, n) for e, n in named if n is not None]

        # 大小写折叠冲突（Windows 大小写不敏感）
        seen_lower = {}
        for _, name in named:
            low = name.lower()
            if low in seen_lower:
                raise runtime_error(
                    'python_api: 成员名大小写冲突: ' + seen_lower[low] + ' 与 ' + name,
                    type = 'import_error'
                )
            seen_lower[low] = name
            if not self._py_valid_identifier(name):
                raise runtime_error(
                    'python_api: 文件名不是合法标识符: ' + name + '（不能含数字、-、.、空格等）',
                    type = 'import_error'
                )

        # 只登记名字，不在这里 import：某个模块自身导入失败不会拖垮整个引入，
        # 错误会延迟到首次访问该成员时才抛（可被 TanexScript 错误捕获接住）。
        # 文件名合法性校验仍在引入阶段完成，非法名立即中止。
        for entry, name in named:
            full = os.path.join(dir_path, entry)
            if os.path.isdir(full):
                sub = self._py_make_container()
                self._py_fill_package(sub, full, rel + name + '.')
                self._set_own_member(container, name, sub)
            else:
                self._set_own_member(container, name, python_lazy_module(rel + name))

        # 子包自身 __init__.py 的公开内容延迟到首次访问时合并；
        # 根容器已在加载时合并过，不再重复标记。
        if with_init and os.path.isfile(os.path.join(dir_path, '__init__.py')):
            container._py_lazy_init = rel.rstrip('.')

    # 引导库加载
    def load_bootstrap(self):
        here = os.path.dirname(os.path.abspath(__file__))
        candidates = [
            os.path.join(here, 'bootstrap.tscc'),
            os.path.join(here, '..', 'run', 'bootstrap.tscc')
        ]
        path = None
        for cand in candidates:
            if os.path.exists(cand):
                path = cand
                break
        if path is None:
            output_message(['未找到 bootstrap.tscc，跳过引导阶段'])
            return
        data = self._load_json_file(path)
        self.annotations.update(data.get('annotations', {}))
        self._run_in_file(data['Tanex Script'], self._resolve_source_path(path))
        self._bootstrap_names = set(self.global_scope.names.keys())
        public_cell = self.global_scope.find('public')
        if public_cell is not None and public_cell.value is not None:
            entries = self._list_to_py(public_cell.value)
            self._public_names = set(
                (''.join((chr(c) for c in self._list_to_py(item))) for item in entries)
            )
            self._public_names.add('public')
        self._public_names.add('import')
        self._public_names.add('library')
        for name in ('io',):
            cell = self.global_scope.find(name)
            if cell is not None:
                setattr(self, f'_{name}_type', cell.value)

        # python_api 不再作为全局标识符注入：它由 import/-> 按库的方式引入。
        # 这里只保证引导库里的 object 类型可用，供 Python 对象投影挂载。
        self._py_ensure_object_type()

    # 运行用户文件
    def run_file(self, path):
        if path.endswith('.tscl'):
            self._outside_bootstrap = False
            for _, content in self._iter_tscl_blocks(path):
                data = self._parse_json_or_raise(content, path)
                self.annotations.update(data.get('annotations', {}))
                self._run_in_file(data['Tanex Script'], path)
            self._outside_bootstrap = True
            return None, False
        data = self._load_json_file(path)
        return self._run_compiled_data(data, self._resolve_source_path(path))

    # 运行内存中的编译产物（不落地文件），供 -t/--temp 内联代码使用
    def run_compiled(self, compiled, source_path):
        data = self._parse_json_or_raise(compiled, source_path)
        return self._run_compiled_data(data, source_path)

    def _run_compiled_data(self, data, source_path):
        self._outside_bootstrap = False
        self._outside_bootstrap = True
        self.annotations.update(data.get('annotations', {}))
        return self._run_in_file(data['Tanex Script'], source_path)

    # 解析 .tscl 库文件，逐块产出（路径, 文档）
    def _iter_tscl_blocks(self, tscl_path):
        data = self._load_json_file(tscl_path)
        if not isinstance(data, ast_library):
            raise runtime_error(
                f'不是库产物: {tscl_path}',
                type = 'io_error'
            )
        for name, item in data.items():
            yield name, item

    # 以库命名空间方式加载模块（隔离的 library 实例，成员为模块顶层声明）。
    # 多子文件库(.tscl)按块路径分组建作用域：
    #   /main.tscc            -> 库根（模块作用域）
    #   /json.tscc            -> 库根下的文件作用域
    #   /encoding/ascii.tscc  -> 库根下 encoding 子库里的文件作用域
    # 因此支持 `库.子库.成员` 访问，库内文件也能经上级作用域（~name）引用库根符号。
    # Python 模块 (.py) 也按库方式加载，投影为 library 类型。
    def _load_library_module(self, path):
        abs_path = os.path.abspath(path)
        if abs_path in self._loaded_libs:
            return self._loaded_libs[abs_path]
        lib_type = self._resolve_global('library')
        if lib_type is None:
            raise runtime_error('library 类型未就绪', type = 'type_error')
        if abs_path.endswith('.py'):
            return self._load_python_module(abs_path)
        if abs_path.endswith('.tscl'):
            blocks = [(name, self._parse_json_or_raise(content, abs_path)) for name, content in self._iter_tscl_blocks(abs_path)]
        else:
            blocks = [(None, self._load_json_file(abs_path))]
        saved_outside = self._outside_bootstrap
        module_scope = scope(parent = self.global_scope)
        module_scope.is_module = True
        self._outside_bootstrap = True
        lib_ann_table: dict[str, str] = {}
        saved_file = self._current_file
        self._current_file = None

        # public 是文件级特殊变量：各子文件在自己的文件作用域里声明各自的 public，
        # 这里逐块捕获 public 白名单与顶层声明，待全部执行完后再合并出库的公开面。
        block_entries: list = []
        directory_scopes: dict[tuple, scope] = {(): module_scope}
        try:
            for block_name, data in blocks:
                parts = self._block_path_parts(block_name, abs_path)
                lib_ann_table.update(data.get('annotations', {}))
                if data.get('annotation'):
                    lib_ann_table[''] = data['annotation']
                block_file = data.get('source_file') or abs_path
                self._current_file = block_file
                is_main = block_name is None or parts == ['main']
                if is_main:
                    block_scope = module_scope
                else:
                    block_scope = scope(
                        parent = self._directory_scope(
                            parts[:-1],
                            module_scope,
                            directory_scopes
                        )
                    )
                names_before = set(block_scope.names.keys())
                public_before = block_scope.names.get('public')
                for stmt in data['Tanex Script']:
                    try:
                        self.eval_node(stmt, block_scope)
                    except runtime_error as e:
                        e.annotate(self._current_file, self._current_pos)
                        raise
                public_after = block_scope.names.get('public')
                declared = set(block_scope.names.keys()) - names_before
                declared.discard('public')
                if public_after is not None and public_after is not public_before:
                    names = self._public_names_of_cell(public_after)
                else:
                    names = None
                block_entries.append(
                    {
                        'parts': parts,
                        'scope': block_scope,
                        'declared': declared,
                        'public': names,
                        'is_main': is_main
                    }
                )
        finally:
            self._current_file = saved_file
        self._outside_bootstrap = saved_outside
        self._lib_annotation_tables[abs_path] = lib_ann_table

        # 库级配置：/config.tscc 块是配置文件，其顶层 library_* 声明是库级设置。
        # library_public 列出对外公开的文件路径（如 "maths"、"encoding/ascii"），
        # 未列入的配置文件只作为库内依赖加载，不挂成子库、不提升到库根、不对外可见。
        # 配置文件自身 public = []，其 library_* 标识符不进入库公开面。
        library_public: set[str] | None = None
        config_entries = [e for e in block_entries if e['parts'] == ['config']]
        if config_entries:
            cfg_entry = config_entries[0]
            cfg_cell = cfg_entry['scope'].names.get('library_public')
            if cfg_cell is not None:
                try:
                    cfg_items = self._list_to_py(cfg_cell.value)
                except Exception:
                    cfg_items = []
                library_public = set()
                for item in cfg_items:
                    if isinstance(item, instance) and self._is_current('string', item.type):
                        library_public.add(self._string_to_py(item).strip('/'))
                    elif isinstance(item, int):
                        library_public.add(chr(item))

            # 从待挂载列表移除配置文件本身
            block_entries = [e for e in block_entries if e['parts'] != ['config']]

        lib = instance(lib_type)

        # 库根成员：主文件在模块作用域里的全部声明
        for name, cell in module_scope.names.items():
            lib.members[name] = cell

        # 合并各块 public（按出现顺序去重）；同时把非主文件的顶层声明提升到库根，
        # 保持旧行为下 `库.成员` 能直接访问到任一子文件的符号。
        merged_public: list[str] = []
        seen_public: set[str] = set()
        declared_any = False
        visible: set[str] = set()
        sub_libraries: dict[tuple, instance] = {}
        for entry in block_entries:
            # library_public 按文件路径过滤：未列入的文件是库内依赖，不对外挂载、不提升符号、不进公开面。
            # 路径用 parts 拼接，"encoding/ascii" 这类子目录文件按其完整路径匹配。
            if library_public is not None and (not entry['is_main']):
                file_path = '/'.join(entry['parts'])
                if file_path not in library_public:
                    continue
            names = entry['public']
            if names is None:
                # 未声明 public 的子文件：其顶层名默认可被外部引用
                visible |= entry['declared']
            else:
                declared_any = True
                visible |= set(names)
                for n in names:
                    if n not in seen_public:
                        seen_public.add(n)
                        merged_public.append(n)
            if entry['is_main']:
                continue

            # 非主文件：按路径包装成子库（目录）与文件库（叶子），并把其顶层声明提升到库根
            file_lib = self._make_block_library(
                lib_type,
                entry['scope'],
                entry['public']
            )
            parent_lib = self._sub_library(
                entry['parts'][:-1],
                lib,
                lib_type,
                sub_libraries
            )
            parent_lib.members[entry['parts'][-1]] = self.address_space.allocate(file_lib)
            for n in entry['declared']:
                if len(entry['parts']) == 1 and n == entry['parts'][0]:
                    # 与顶层子库同名的声明不提升到库根，避免覆盖 `库.子库.成员` 的访问句柄
                    continue
                cell = entry['scope'].names.get(n)
                if cell is not None:
                    lib.members[n] = cell

            # 子库/文件句柄名同样需要通过库的公开性检查，
            # 以便按 `库.子库.成员` 逐级访问
            visible.add(entry['parts'][0])
        if merged_public:
            merged_value = self._build_list(
                [self._build_string_from_py(n) for n in merged_public]
            )

            # public 通常是 `*** public = [...]` 声明的常量单元，不能被写入，
            # 因此这里直接换上一个新单元承载合并结果
            pub_cell = self.address_space.allocate(merged_value)
            module_scope.declare('public', pub_cell)
            lib.members['public'] = pub_cell
        visible.add('public')

        # 库实例挂公开名单：None 表示该库没有声明 public，不做可见性过滤
        lib.public_names = visible if declared_any else None
        self._loaded_libs[abs_path] = lib
        return lib

    # 加载 Python 模块作为 library：按文件路径导入并投影为实时同步的库容器。
    # 包目录的 __init__.py 还会把子模块 / 子包登记为成员，
    # 使 `库.子模块.成员` 与旧 python_api 桥接的访问形态一致。
    # 不设置 public_names：__all__ 已在投影时生效，且运行期新增成员不应被过滤。
    def _load_python_module(self, abs_path: str):
        mod, dotted = self._py_load_module_file(abs_path)
        lib = self._py_wrap_module(mod)
        if os.path.basename(abs_path) == '__init__.py':
            self._py_fill_package(
                lib,
                os.path.dirname(abs_path),
                dotted + '.',
                False
            )
        self._loaded_libs[abs_path] = lib
        return lib

    # 把 .tscl 内部的键（如 /encoding/ascii.tscc）解析为路径片段列表；
    # 非库文件（单个 .tscc/.tsuc）没有键，返回 [文件名]
    def _block_path_parts(self, block_name, abs_path):
        if block_name is None:
            return [os.path.splitext(os.path.basename(abs_path))[0]]
        name = str(block_name).replace('\\', '/').strip('/')
        for suffix in ('.tscc', '.tsuc'):
            if name.endswith(suffix):
                name = name[:-len(suffix)]
                break
        parts = [p for p in name.split('/') if p]
        if not parts:
            parts = [os.path.splitext(os.path.basename(abs_path))[0]]
        return parts

    # 取（必要时新建）某个目录对应的子作用域，parent 链最终指向库根作用域
    def _directory_scope(self, parts, root_scope, cache):
        key = tuple(parts)
        if key in cache:
            return cache[key]
        parent = self._directory_scope(parts[:-1], root_scope, cache) if len(parts) > 1 else root_scope
        s = scope(parent = parent)
        cache[key] = s
        return s

    # 把某个子文件的文件作用域包装成叶子 library 实例（成员为其顶层声明）
    def _make_block_library(self, lib_type, block_scope, public_names):
        file_lib = instance(lib_type)
        for name, cell in block_scope.names.items():
            file_lib.members[name] = cell
        if public_names is None:
            file_lib.public_names = None
        else:
            file_visible = set(public_names)
            file_visible.add('public')
            file_lib.public_names = file_visible
        return file_lib

    # 取（必要时新建）某级子库实例，parent 链最终指向库根实例
    def _sub_library(self, parts, root_lib, lib_type, cache):
        key = tuple(parts)
        if key in cache:
            return cache[key]
        if not parts:
            return root_lib
        parent = self._sub_library(parts[:-1], root_lib, lib_type, cache)
        sub = instance(lib_type)
        sub.public_names = None
        cache[key] = sub
        parent.members[parts[-1]] = self.address_space.allocate(sub)
        return sub

    # 解析 public 特殊变量的值（字符串链表）为 Python 名字列表；
    # 解析失败返回 None，此时按"未声明 public"处理（默认公开，避免误封）
    def _public_names_of_cell(self, cell):
        try:
            items = self._list_to_py(cell.value)
        except Exception:
            return None
        names = []
        for item in items:
            if isinstance(item, instance) and self._is_current('string', item.type):
                names.append(self._string_to_py(item))
            elif isinstance(item, int):
                names.append(chr(item))
            elif isinstance(item, str):
                names.append(item)
        return names

    def eval_import(self, node, env):
        # 动态引入：path 是表达式 AST 节点（单条或列表），运行时求值后加载
        path_node = node['import']['path']
        name = node['import'].get('name')
        by_ref = node['import'].get('by_ref')
        path_value = self.eval_node(path_node, env)

        # 列表批量引入：元素运行时求值为字符串路径；
        # 路径列表不能为空，命名时名称数量与路径数量须一致
        if isinstance(path_value, instance) and self._is_current('list', path_value.type):
            paths = self._list_to_py(path_value)
            if not paths:
                raise runtime_error('import 列表引入: 路径列表不能为空', type = 'import_error')
            if isinstance(name, list) and len(name) != len(paths):
                raise runtime_error(
                    f'import 列表引入: 名称数量 ({len(name)}) 与路径数量 ({len(paths)}) 不一致',
                    type = 'import_error'
                )
            lib = None
            for idx, item in enumerate(paths):
                path_str = self._item_to_path(item)
                if path_str is None:
                    raise runtime_error('import 路径必须是字符串', type = 'import_error')
                item_name = name[idx] if isinstance(name, list) else None
                item_by_ref = by_ref[idx] if isinstance(by_ref, list) else None
                lib = self._import_single(
                    path_str,
                    item_name,
                    node,
                    env,
                    by_ref = item_by_ref
                )
            return lib
        path_str = self._item_to_path(path_value)
        if path_str is None:
            raise runtime_error('import 路径必须是字符串', type = 'import_error')
        return self._import_single(path_str, name, node, env, by_ref = by_ref)

    # 将值转换为 Python 路径字符串；非字符串返回 None
    def _item_to_path(self, item):
        if isinstance(item, instance) and self._is_current('string', item.type):
            return self._string_to_py(item)
        return None

    # 导入单条路径：运行时解析路径（支持动态表达式求值结果），
    # 按名称（默认取路径最后一段）绑定为 library 常量。
    # by_ref 语义标记：`import <path> = *name` 为传地址引用绑定写法，
    # 绑定结果均为引用库实例本身（共享同一对象，改动互相可见）
    def _import_single(self, path, name, node, env, by_ref = None):
        line, col = 0, 0
        pos = node['import'].get('pos')
        if pos:
            line, col = pos[0], pos[1]
        abs_path = self._resolve_import_target(path, line, col)
        module_name = name
        if module_name is None:
            module_name = self._default_import_name(path)
            if not (module_name and (module_name[0].isalpha() or module_name[0] == '_' or ord(module_name[0]) > 127)):
                raise runtime_error(
                    f'导入 "{path}" 的默认名称不能作为标识符，请使用 import <路径表达式> = *name; 显式命名',
                    type = 'import_error'
                )
        if abs_path in self._loaded_libs:
            lib = self._loaded_libs[abs_path]
        else:
            lib = self._load_library_module(abs_path)
        cell = env.find(module_name)
        if cell is not None and cell.value is not None:
            warning([f'标识符 "{module_name}" 已存在，将被新引入的内容覆盖'])
        if cell is None:
            cell = self._resolve_or_declare(module_name, env)
            cell.is_const = True
        self.address_space.write(cell, lib)

        # 导入后把库的注解整体放入独立空间（按导入名），不污染全局注解表
        self.lib_annotations[module_name] = self._lib_annotation_tables.get(abs_path, {})
        return lib

    # -> 引入文件所有内容：path 是表达式 AST 节点（单条或列表），
    # 运行时求值后加载目标文件，不打包为 library，
    # 而是把目标文件顶层声明全部展开到当前作用域；
    # 展开后若与当前作用域存在同名标识符，产生警告
    # （不静默覆盖、不报致命错误）
    def eval_include(self, node, env):
        path_node = node['include']['path']
        path_value = self.eval_node(path_node, env)

        # 列表批量引入：元素运行时求值为字符串路径，依次展开每个文件
        if isinstance(path_value, instance) and self._is_current('list', path_value.type):
            paths = self._list_to_py(path_value)
            if not paths:
                raise runtime_error('-> 引入列表: 路径列表不能为空', type = 'import_error')
            lib = None
            for item in paths:
                path_str = self._item_to_path(item)
                if path_str is None:
                    raise runtime_error('-> 引入路径必须是字符串', type = 'import_error')
                lib = self._include_single(path_str, node, env)
            return lib
        path_str = self._item_to_path(path_value)
        if path_str is None:
            raise runtime_error('-> 引入路径必须是字符串', type = 'import_error')
        return self._include_single(path_str, node, env)

    # 引入单条路径：运行时解析路径（支持动态表达式求值结果），
    # 不打包为 library，而是把目标文件的顶层声明（library 实例的
    # members）全部展开到当前作用域（env.declare 直接写入当前作用域）。
    # 展开前逐个检查同名标识符：与当前作用域已有绑定冲突时发出警告并覆盖
    # （不静默覆盖、不报致命错误）；同一 cell（如重复引入同一文件）幂等跳过
    def _include_single(self, path, node, env):
        line, col = 0, 0
        pos = node['include'].get('pos')
        if pos:
            line, col = pos[0], pos[1]
        abs_path = self._resolve_import_target(path, line, col)
        if abs_path in self._loaded_libs:
            lib = self._loaded_libs[abs_path]
        else:
            lib = self._load_library_module(abs_path)

        # 展开全部顶层声明；public 是文件级可见性白名单（特殊变量），
        # 不属于用户内容，不展开
        conflicts = []
        for name, cell in lib.members.items():
            if name == 'public':
                continue

            # Python 包的子模块是惰性占位，-> 展开前需先解析成库容器
            if isinstance(cell.value, python_lazy_module):
                self.address_space.write(
                    cell,
                    self._py_wrap_module(self._py_import_module(cell.value.dotted))
                )
            existing = env.find(name)
            if existing is not None and existing is not cell and (existing.value is not None):
                conflicts.append(name)
            env.declare(name, cell)
        if conflicts:
            warning(
                [
                    f'-> 引入 "{path}" 时，与当前作用域存在同名标识符: ' + '、'.join(sorted(conflicts)),
                    '已用引入的内容覆盖原有绑定，请注意命名冲突'
                ]
            )
        return lib

    # 从路径字符串推导默认标识符名：取最后一段去掉扩展名与结尾斜杠
    @staticmethod
    def _default_import_name(path):
        clean = path.rstrip('/\\')
        return os.path.splitext(os.path.basename(clean))[0]

    # 运行时解析导入路径：复用预编译器的候选搜索/歧义检查/库目录搜索，
    # 返回可加载的绝对路径（.tscc/.tscl/文件夹 main 等）；
    # .tsuc 源码在此兜底编译为 .tscc
    def _resolve_import_target(self, path, line, col):
        try:
            from compile.preprocessor.preprocessor import preprocessor
            from compile.preprocessor import remote_loader

            # 远程库内只允许完整远程地址，禁止相对路径或本地绝对路径
            if remote_loader.is_remote_file(self._current_file or '') and (not remote_loader.is_remote_url(path)):
                raise runtime_error(
                    '远程库中不允许相对导入，请使用完整的 http/https 地址',
                    type = 'import_error'
                )

            pp = preprocessor([], self._current_file or '')
            abs_path, import_type = pp._resolve_import_path(
                path,
                line,
                col,
                self._current_file or '<runtime>'
            )
            tok = (path, line, col, self._current_file or '<runtime>')
            resolved = pp._resolve_to_runtime_file(abs_path, import_type, tok)
        except runtime_error:
            raise
        except Exception as e:
            msg = getattr(e, 'message', None)
            if isinstance(msg, list):
                msg = '；'.join((str(m) for m in msg))
            raise runtime_error(msg if isinstance(msg, str) else str(e), type = 'import_error')
        if resolved is None:
            raise runtime_error(
                f'文件夹 "{path}" 中没有主内容 (main.tsuc / main.tscc / main.tscl / __init__.py)',
                type = 'import_error'
            )
        return resolved

    def _builtin_import(self, interp, receiver, args):
        path_obj = receiver
        if not isinstance(path_obj, instance):
            raise runtime_error('import 参数必须是字符串', type = 'import_error')
        codes = self._list_to_py(path_obj)
        path = ''.join((chr(c) for c in codes))
        if not os.path.isabs(path):
            here = os.path.dirname(os.path.abspath(__file__))
            candidates = [
                os.path.join(here, path),
                os.path.join(here, '..', path)
            ]
            resolved = None
            for cand in candidates:
                if os.path.exists(cand):
                    resolved = cand
                    break
            if resolved is None:
                if not path.endswith('.tscc'):
                    path_tscc = path + '.tscc'
                    for cand in candidates:
                        cand_tscc = os.path.join(os.path.dirname(cand), path_tscc)
                        if os.path.exists(cand_tscc):
                            resolved = cand_tscc
                            break
                if resolved is None:
                    raise runtime_error('找不到库文件: ' + path, type = 'import_error')
            path = resolved
        elif not os.path.exists(path):
            raise runtime_error('找不到库文件: ' + path, type = 'import_error')
        return self._load_library_module(path)

    def run_statements(self, statements):
        result = None
        for stmt in statements:
            self._step_check(stmt, self.global_scope)
            try:
                result = self.eval_node(stmt, self.global_scope)
            except return_signal as rs:
                if rs.depth > 1:
                    raise runtime_error('$ 跳出深度超出调用层级: ' + str(rs.depth), type = 'control_error')
                return rs.value, True
        return result, False

    # 断点/单步检查：命中断点或单步模式下交给调试器交互
    def _step_check(self, stmt, env):
        if self._debugger is not None:
            self._debugger.maybe_break(stmt, env)

    # 基础工具
    def _resolve(self, name, env):
        cell = env.find(name)
        if cell is None:
            raise runtime_error('变量未定义: ' + name, type = 'name_error')
        if self._outside_bootstrap and env.parent is None and (name in self._bootstrap_names) and (name not in self._public_names):
            raise runtime_error('未公开符号: ' + name, type = 'name_error')
        return cell

    def _resolve_or_declare(self, name, env):
        # public 是文件级特殊变量，每个文件声明自己的 public，
        # 不沿作用域链复用外层（如 bootstrap）的 public 常量单元
        if name == 'public':
            cell = self.address_space.allocate()
            env.declare(name, cell)
            return cell
        s = env
        while s is not None:
            if name in s.names:
                return s.names[name]
            if getattr(s, 'is_module', False):
                break
            if getattr(s, 'is_function', False):
                break
            s = s.parent
        cell = self.address_space.allocate()
        env.declare(name, cell)
        return cell

    # 声明种类校验：标识符一旦用 * / ** / *** 显式声明，
    # 不得改用另一种声明符重新声明（否则会把变量静默变成引用/常量）。
    # 想要更换种类必须先 delete 解绑，再重新声明。
    # 注意：单星 * 兼作"取地址"运算符，对已存在的标识符一律放行，不走此校验。
    def _check_redeclare(self, cell, name, kind):
        if cell.decl_kind is not None and cell.decl_kind != kind:
            raise runtime_error('标识符已声明，需先 delete 再声明: ' + name, type = 'name_error')
        cell.decl_kind = kind

    def _resolve_assign(self, name, env):
        s = env
        while s is not None:
            if name in s.names:
                return s.names[name]
            s = s.parent
        cell = self.address_space.allocate()
        env.declare(name, cell)
        return cell

    def _resolve_global(self, name):
        cell = self.global_scope.find(name)
        if cell is None:
            return None
        return cell.value

    def _is_current(self, name, typ):
        cell = self.global_scope.find(name)
        return cell is not None and cell.value is typ

    def _is_type(self, value):
        return isinstance(value, instance) and value.type is self.type_type

    # 当前生效的 none 类型对象：引导库加载前的占位类型会被 bootstrap 里的
    # `*** none_type = type_type{}` 换成真正的类型对象，因此每次都按全局作用域取，
    # 取不到才回落到占位类型。
    def _none_type_object(self):
        cell = self.global_scope.find('none_type')
        if cell is not None and cell.value is not None:
            return cell.value
        return self._core_placeholders.get('none_type')

    def _get_none(self):
        cell = self.global_scope.find('none')
        if cell is not None and cell.initialized and (cell.value is not None):
            return cell.value
        none_type = self._resolve_global('none_type')
        fallback = self._none_fallback
        if none_type is not None and fallback is not None and (fallback.type is not none_type):
            self._none_fallback = instance(none_type)
        return self._none_fallback

    def _boolean(self, py_bool):
        bool_type = self._resolve_global('boolean')
        obj = instance(bool_type) if bool_type is not None else instance(self._core_placeholders['boolean'])
        self._set_own_member(obj, 'value', 1 if py_bool else 0)
        return obj

    # 成员机制
    def _get_inherit(self, cur):
        if isinstance(cur, (instance, type_object)):
            cell = cur.members.get('inherit')
            if cell is not None:
                return cell.value
            return getattr(cur, 'inherit', None)
        return None

    # 对象在存储空间中的地址：类型匹配按地址识别父子关系，类型对象被值传递
    # 深拷贝后 parents 里的地址仍然有效。找不到存储单元时返回 None。
    def _object_address(self, obj):
        cached = self._address_cache.get(id(obj))
        if cached is not None and cached[0] is obj:
            return cached[1]
        for cell in self.address_space.cells.values():
            if cell.value is obj:
                self._address_cache[id(obj)] = (obj, cell.address)
                return cell.address
        return None

    # 继承成员合并：把各父类型成员浅拷贝进子类型。已被占用（子类型自身声明，
    # 或继承表里更靠前的父类型提供）的成员名保留原样，即冲突时靠前者优先。
    def _inherit_members(self, obj, parents):
        taken = set(obj.members.keys())
        for parent in parents:
            for mname, mcell in list(parent.members.items()):
                if mname in _copy_skip or mname in taken:
                    continue
                obj.members[mname] = self.address_space.allocate(mcell.value)
                taken.add(mname)

    # 类型对象的继承目标地址表。parents 成员在 list 类型就绪前无法建立，
    # 这段窗口内的早期类型只留 Python 属性 _parent_addresses 兜底。
    def _type_parent_addresses(self, typ):
        if not isinstance(typ, (instance, type_object)):
            return []
        stored = getattr(typ, '_parent_addresses', None)
        if stored is not None:
            return list(stored)
        cell = typ.members.get('parents')
        if cell is None or not isinstance(cell.value, instance):
            return []
        return [v for v in self._list_to_py(cell.value) if isinstance(v, int)]

    def _write_type_parents(self, obj, addresses):
        old = obj.members.get('parents')
        if old is not None:
            old.is_const = False
            old.initialized = False
        cell = self._set_own_member(obj, 'parents', self._build_list(addresses))
        cell.is_const = True
        cell.initialized = True
        return cell

    # 写入继承表：parents 是常量成员，记录各父类型的地址（Integer 列表）
    def _set_type_parents(self, obj, parents):
        addresses = []
        for parent in parents:
            addr = self._object_address(parent)
            if addr is not None and addr not in addresses:
                addresses.append(addr)
        obj._parent_addresses = list(addresses)

        # bootstrap 前段 list 类型尚未定义，此时先跳过成员建立，
        # 等首次访问 parents 时由 _ensure_type_parents 补建
        if self._resolve_global('list') is not None:
            self._write_type_parents(obj, addresses)

    # parents 成员延迟建立：早期类型在 list 就绪后首次被访问时补建
    def _ensure_type_parents(self, obj):
        addresses = getattr(obj, '_parent_addresses', None)
        if addresses is None:
            return None
        if obj.members.get('parents') is not None:
            return obj.members.get('parents')
        if self._resolve_global('list') is None:
            return None
        return self._write_type_parents(obj, addresses)

    # 类型匹配：child 与 ancestor 是同一类型对象，或 ancestor 出现在 child
    # 的 parents 链上。多继承逐层展开，按地址去重防环。
    def _type_matches(self, child, ancestor):
        if child is None or ancestor is None:
            return False
        if child is ancestor:
            return True
        target = self._object_address(ancestor)
        if target is None:
            return False
        pending = [child]
        seen = set()
        while pending:
            current = pending.pop()
            addr = self._object_address(current)
            if addr is not None:
                if addr in seen:
                    continue
                seen.add(addr)
                if addr == target:
                    return True
            for parent_addr in self._type_parent_addresses(current):
                cell = self.address_space.get(parent_addr)
                if cell is not None and isinstance(cell.value, (instance, type_object)):
                    pending.append(cell.value)
        return False

    def _find_in_chain(self, typ, name):
        cur = typ
        seen = set()
        while cur is not None and id(cur) not in seen:
            seen.add(id(cur))
            if isinstance(cur, (instance, type_object)):
                c = cur.members.get(name)
                if c is not None:
                    return c
            cur = self._get_inherit(cur)
        return None

    def _find_member_cell(self, obj, name):
        if isinstance(obj, (instance, type_object)):
            # python_api 实时投影：读之前按 Python 侧当前状态刷新一次。
            # _find_method / _get_member / eval_subscript 都经过这里，
            # 因此成员、方法、下标访问全部能读到最新值。
            self._py_sync_live(obj)

            # python_api 惰性加载（1）：包自身 __init__.py 的公开内容，
            # 在该包首次发生成员访问时才导入并合并进来。
            lazy_init = getattr(obj, '_py_lazy_init', None)
            if lazy_init is not None:
                obj._py_lazy_init = None
                try:
                    self._py_merge_module(
                        obj,
                        self._py_import_module(lazy_init),
                        {id(obj): obj}
                    )
                except Exception:
                    obj._py_lazy_init = lazy_init
                    raise
            own = obj.members.get(name)
            if own is None and name == 'parents':
                own = self._ensure_type_parents(obj)
            if own is not None:
                # python_api 惰性加载（2）：.py 模块首次被访问时才真正 import，
                # 解析结果写回同一个 cell，后续访问直接命中。
                if isinstance(own.value, python_lazy_module):
                    resolved = self._py_wrap_module(
                        self._py_import_module(own.value.dotted)
                    )
                    self.address_space.write(own, resolved)
                return own
        if isinstance(obj, instance):
            if self._is_current('function_type', obj.type):
                cell = self._ensure_function_member(obj, name)
                if cell is not None:
                    return cell

                # 未命中函数元信息（params/defaults/statements）时沿
                # function_type 类型链查找（支持在类型上追加 hash 等成员）
                return self._find_in_chain(obj.type, name)
            return self._find_in_chain(obj.type, name)
        if isinstance(obj, type_object):
            return self._find_in_chain(obj, name)
        if isinstance(obj, code_value):
            cell = self._find_code_member_cell(obj, name)
            if cell is not None:
                return cell

            # code 元信息仅含 params/defaults/statements；其余成员沿 code 类型链查找
            code_type = self._resolve_global('code')
            if code_type is not None:
                return self._find_in_chain(code_type, name)
            return None
        return None

    def _ensure_function_member(self, fn, name):
        code_cell = fn.members.get('code')
        if code_cell is None or not isinstance(code_cell.value, code_value):
            return None
        cv = code_cell.value
        if name == 'params':
            value = self._build_list(
                [self._build_string_from_py(p) for p in cv.params]
            )
        elif name == 'defaults':
            value = self._build_list(
                [self._boolean(d is not None) for d in cv.defaults]
            )
        elif name == 'statements':
            value = len(cv.statements)
        else:
            return None
        cell = self.address_space.allocate(value)
        fn.members[name] = cell
        return cell

    def _find_code_member_cell(self, cv, name):
        meta = self._ensure_code_meta(cv)
        if meta is None:
            return None
        index = self._find_method(meta.type, 'index')
        if index is None:
            return None
        value = self._call(
            index,
            [
                self.address_space.allocate(meta),
                self.address_space.allocate(self._build_string_from_py(name))
            ]
        )
        none_type = self._resolve_global('none_type')
        if isinstance(value, instance) and value.type is none_type:
            return None
        return self.address_space.allocate(value)

    def _find_method(self, obj, name):
        cell = self._find_member_cell(obj, name)
        if cell is None:
            return None
        return cell.value

    def _check_addable(self, obj):
        if isinstance(obj, (instance, type_object)):
            own = obj.members.get('addable')
            if own is not None and self.truthy(own.value):
                return
            if isinstance(obj, instance):
                cell = self._find_in_chain(obj.type, 'addable')
                if cell is not None and self.truthy(cell.value):
                    return
        raise runtime_error('类型未声明 addable，无法新增成员', type = 'type_error')

    def _set_own_member(self, obj, name, value):
        cell = obj.members.get(name)
        if cell is None:
            cell = self.address_space.allocate()
            obj.members[name] = cell
        self.address_space.write(cell, value)
        return cell

    def set_member(self, obj, name, value):
        if not isinstance(obj, (instance, type_object)):
            raise runtime_error('无法设置成员: ' + name, type = 'attribute_error')
        cell = obj.members.get(name)
        if cell is None:
            self._check_addable(obj)
            cell = self.address_space.allocate()
            obj.members[name] = cell
        if name == 'inherit':
            self._check_inherit_allowed(value)
        self.address_space.write(cell, value)
        self._apply_inherit_hook(obj, name, value)
        return cell

    # 继承钩子：`Child.inherit = Parent` 与构造期 `type_type{Parent}` 语义一致，
    # 合并父类型成员并把父类型地址并入 parents；只有类型对象维护继承表
    def _apply_inherit_hook(self, obj, name, value):
        if name != 'inherit' or not isinstance(value, (instance, type_object)):
            return
        if not isinstance(obj, (instance, type_object)):
            return
        self._inherit_members(obj, [value])
        if not (self._is_type(obj) or isinstance(obj, type_object)):
            return
        addresses = self._type_parent_addresses(obj)
        addr = self._object_address(value)
        if addr is None or addr in addresses:
            return
        addresses.append(addr)
        obj._parent_addresses = list(addresses)
        if self._resolve_global('list') is not None:
            self._write_type_parents(obj, addresses)

    # 成员赋值完成后触发继承钩子：语言层 `Child.inherit = Parent` 走普通赋值
    # 路径而不经 set_member，由 _assign_target 记下目标后在这里补上继承语义
    def _apply_member_write_hook(self, value):
        target = self._member_target
        self._member_target = None
        if target is None:
            return
        obj, name = target
        self._apply_inherit_hook(obj, name, value)

    # 常量树标记：常量标识符首次绑定时，把其指向对象的所有成员 cell（及递归子对象成员）
    # 标注为常量并视为已初始化，使常量对象的内容（成员/下标写入）不可再被修改。
    # type_type 类型的实例（类型对象）豁免：保证 bootstrap 中 `*** string = type_type{}` 后
    # 继续添加成员（如 string.index = ...）不受影响；Python 层 type_object 同样直接返回。
    def _mark_tree_const(self, value, _seen = None):
        if isinstance(value, type_object):
            return
        if not isinstance(value, instance):
            return
        if self._is_type(value):
            return
        if _seen is None:
            _seen = set()
        oid = id(value)
        if oid in _seen:
            return
        _seen.add(oid)
        for name, cell in value.members.items():
            if cell is None:
                continue
            cell.is_const = True
            cell.initialized = True
            self._mark_tree_const(cell.value, _seen)

    # 判断 env 是否处于函数执行作用域内（用于常量树标记豁免函数内局部常量）
    def _in_function_scope(self, env):
        s = env
        while s is not None:
            if getattr(s, 'is_function', False):
                return True
            s = s.parent
        return False

    # 深拷贝：`=` 右操作数为标识符时调用，使赋值得到独立副本而非共享引用。
    # type_object 与基本值（非 instance）直接返回原值；instance 则新建同 type 实例，
    # 遍历 members 为每个成员分配新 cell 并递归拷贝 cell.value（新 cell 的 is_const 保持默认 False）。
    # inherit 实例属性保持原引用；_seen 字典按 id 防环。
    def _deep_copy(self, value, _seen = None):
        if isinstance(value, type_object):
            return value

        # 类型对象是全局单例引用：值传递时保持身份，否则副本地址改变会
        # 让 parents 里的地址对不上，类型匹配失效
        if isinstance(value, instance) and value.type is self.type_type:
            return value

        # python_api 的 Python 对象投影是「透明句柄」：值传递时不能克隆，
        # 否则会丢失其持有的原始 Python 对象引用（ts_to_py 无法还原）。
        if getattr(value, '_py_opaque', False):
            return value
        if not isinstance(value, instance):
            return value

        # none 是无成员的空类型单例：比较语义走身份判定（none == none），
        # 复制出副本会让副本与单例不再相等，因此值传递时必须保持身份。
        # 空类型没有成员可改，复制也没有语义收益。
        if value is self._none_fallback:
            return value
        none_type = self._none_type_object()
        if none_type is not None and value.type is none_type:
            return value
        if _seen is None:
            _seen = {}
        oid = id(value)
        if oid in _seen:
            return _seen[oid]
        new_obj = instance(value.type)
        new_obj.inherit = value.inherit

        # 类型对象深拷贝后仍属于原声明文件（readonly/sealed/closed 的文件级判定依赖 source_file）
        new_obj.source_file = getattr(value, 'source_file', None)

        # 继承表是 Python 属性（list 未就绪时的兜底），深拷贝时一并带上
        addresses = getattr(value, '_parent_addresses', None)
        if addresses is not None:
            new_obj._parent_addresses = list(addresses)
        _seen[oid] = new_obj
        for name, cell in value.members.items():
            if cell is None:
                continue
            if name == 'inherit':
                new_cell = self.address_space.allocate(cell.value)
            else:
                new_cell = self.address_space.allocate(self._deep_copy(cell.value, _seen))
            new_obj.members[name] = new_cell
        return new_obj

    # 库实例的公开性检查：加载标准库时，各子文件的 public 白名单会被合并
    # 记到实例的 public_names 属性上（None 表示不做过滤）。
    # 未公开的符号不允许经 `库.成员` 语法访问。
    def _check_library_visible(self, obj, name):
        visible = getattr(obj, 'public_names', None)
        if visible is not None and name not in visible:
            raise runtime_error('未公开符号: ' + name, type = 'name_error')

    # readonly 声明查找：从对象的类型链向上找第一个声明了 readonly 的类型对象，
    # 返回 (owner, readonly 列表值) 或 None。类型对象自身写成员时从自身链查找。
    def _find_readonly_decl(self, obj):
        if not isinstance(obj, (instance, type_object)):
            return None

        # 语言层类型对象（instance 且 type 为 type_type）自身即承载 readonly 声明；
        # 数据实例则从它的类型链向上查找。
        if isinstance(obj, type_object) or self._is_type(obj):
            typ = obj
        else:
            typ = obj.type
        seen = set()
        while typ is not None and id(typ) not in seen:
            seen.add(id(typ))
            cell = typ.members.get('readonly')
            if cell is not None:
                return typ, cell.value
            nxt = self._get_inherit(typ)
            if nxt is typ or nxt is None:
                break
            typ = nxt
        return None

    # readonly 名单（list of string）是否包含指定成员名
    def _readonly_has(self, lst, name):
        if not isinstance(lst, instance):
            return False
        try:
            items = self._list_to_py(lst)
        except Exception:
            return False
        none = self._get_none()
        for item in items:
            if item is none or item is None:
                continue
            if isinstance(item, instance) and self._is_current('string', item.type):
                codes = self._list_to_py(item)
                if ''.join((chr(c) for c in codes)) == name:
                    return True
        return False

    # readonly 写/删检查：成员名在 readonly 名单、且当前文件既不是名单声明文件、
    # 也不是被写对象自身的声明文件时拒绝。
    # 对象自身声明文件放行：允许本文件定义的子类型覆盖从引导类型继承来的方法
    # （如 type_type{exit} 后在本文件重写 initialize），同时外部文件改写
    # list/string 等引导类型仍被拦下。
    def _check_readonly_write(self, obj, name):
        found = self._find_readonly_decl(obj)
        if found is None:
            return
        owner, lst = found
        if not self._readonly_has(lst, name):
            return
        src = getattr(owner, 'source_file', None)
        if src is not None and src == self._current_file:
            return
        obj_src = getattr(obj, 'source_file', None)
        if obj_src is not None and obj_src == self._current_file:
            return
        raise runtime_error('成员外部只读: ' + name, type = 'attribute_error')

    # 常量成员重绑定保护：构造期写入并标记常量的成员（如类型对象的 parents
    # 继承表）只能 delete，不能被重新赋值。delete 语法不受此限制。
    def _check_const_member_write(self, obj, name):
        cell = obj.members.get(name)
        if cell is not None and cell.is_const and cell.initialized:
            raise runtime_error('常量成员不可修改: ' + name, type = 'attribute_error')

    # sealed/closed 状态：沿类型链向上找第一个声明了 sealed/closed 的类型。
    # 子类型未自行声明时继承直接父的设置（子类定义则以子类为准）。
    # 返回 (sealed, closed, 声明源文件)
    def _seal_status(self, typ):
        cur = typ
        seen = set()
        while cur is not None and id(cur) not in seen:
            seen.add(id(cur))
            sc = cur.members.get('sealed')
            cc = cur.members.get('closed')
            if sc is not None or cc is not None:
                sealed = sc is not None and self.truthy(sc.value)
                closed = cc is not None and self.truthy(cc.value)
                return sealed, closed, getattr(cur, 'source_file', None)
            nxt = self._get_inherit(cur)
            if nxt is cur or nxt is None:
                break
            cur = nxt
        return False, False, None

    # 继承许可检查：parent 作为父类型被继承时调用。
    # sealed 全挡（任何来源不可继承）；closed 仅挡声明文件之外的来源。
    def _check_inherit_allowed(self, parent):
        if not isinstance(parent, (instance, type_object)):
            return
        sealed, closed, src = self._seal_status(parent)
        if sealed:
            raise runtime_error('类型不可被继承（sealed）', type = 'type_error')
        if closed and src is not None and (src != self._current_file):
            raise runtime_error('类型不可在外部被继承（closed）', type = 'type_error')

    def _get_member(self, obj, name):
        self._check_library_visible(obj, name)
        cell = self._find_member_cell(obj, name)
        if cell is None:
            raise runtime_error('成员不存在: ' + name, type = 'attribute_error')
        return cell.value

    # 调用与构造
    # 外层包装：当接收者是 python_api 的容器投影时，在整个方法执行期间暂停
    # 它的读时同步，避免引导库「先改链、再改 size」的中间态被误判成 TS 侧写入。
    # 用计数器支持嵌套调用（同一个容器的方法内部还可能再调用自身的方法）。
    def _call(self, callable_obj, cells, frame_label = None, deep_copy_params = True):
        receiver = cells[0].value if cells else None
        suppress = isinstance(receiver, instance) and getattr(receiver, '_py_live', None) in ('sequence', 'mapping')
        key = id(receiver) if suppress else None
        if suppress:
            self._py_sync_suppressed[key] = self._py_sync_suppressed.get(key, 0) + 1
        try:
            return self._call_impl(
                callable_obj,
                cells,
                frame_label,
                deep_copy_params
            )
        finally:
            if suppress:
                left = self._py_sync_suppressed.get(key, 0) - 1
                if left > 0:
                    self._py_sync_suppressed[key] = left
                else:
                    self._py_sync_suppressed.pop(key, None)

    def _call_impl(self, callable_obj, cells, frame_label = None, deep_copy_params = True):
        if isinstance(callable_obj, instance) and self._is_current('function_type', callable_obj.type):
            code_cell = callable_obj.members.get('code')
            if code_cell is None or not isinstance(code_cell.value, code_value):
                raise runtime_error('function 值缺少 code', type = 'type_error')
            cv = code_cell.value
            for name in ('params', 'defaults', 'types', 'param_modes', 'param_addresses'):
                member = callable_obj.members.get(name)
                if member is not None and hasattr(cv, name):
                    setattr(cv, name, member.value)
            return self.execute_function(
                cv,
                cells,
                frame_label = frame_label,
                deep_copy_params = deep_copy_params
            )
        if isinstance(callable_obj, code_value):
            result = self.execute_function(
                callable_obj,
                cells,
                frame_label = frame_label,
                deep_copy_params = deep_copy_params
            )
            return result
        if isinstance(callable_obj, builtin_function):
            receiver = cells[0].value if cells else None
            args = [c.value for c in cells[1:]]
            return callable_obj.fn(self, receiver, args)
        if isinstance(callable_obj, python_function):
            # Python 函数/方法不需要 TanexScript 的 receiver，cells 全部按位置实参处理。
            # bound method 经 getattr 取得时已自带 self，调用语义天然正确。
            py_args = [self._ts_to_py(c.value) for c in cells]
            try:
                result = callable_obj.py_callable(*py_args)
            except Exception as e:
                raise runtime_error(
                    'python_function 调用失败 (' + str(callable_obj.name) + '): ' + type(e).__name__ + ': ' + str(e)
                )
            return self._py_to_ts(result)

        # 类型名(值...) 是匹配检查：调用类型的 match 特殊成员，返回 boolean。
        # 构造统一用 类型名{...}；无参调用仍按空构造处理。
        if self._is_type(callable_obj) or isinstance(callable_obj, type_object):
            values = [c.value for c in cells]
            if not values:
                return self.construct(callable_obj, [])
            return self._boolean(self._match_value(values[0], matcher_value(callable_obj, values[1:])))
        if isinstance(callable_obj, matcher_value):
            values = [c.value for c in cells]
            if not values:
                raise runtime_error('匹配器需要一个候选值', type = 'arg_error')
            return self._boolean(self._match_value(values[0], callable_obj))

        # 可调用实例：若实例带有 apply 成员，则把调用转发给 apply（接收者为实例自身）。
        # 用于 poly_function 等按参数类型分派的可调用类型，使 func(args) 等价于 func.apply(func, args)。
        if isinstance(callable_obj, instance):
            apply_method = self._find_method(callable_obj, 'apply')
            if apply_method is not None:
                receiver = self.address_space.allocate(callable_obj)
                args_list = self._build_list([c.value for c in cells])
                args_cell = self.address_space.allocate(args_list)
                return self._call(apply_method, [receiver, args_cell])
        raise runtime_error('不可调用的值', type = 'type_error')

    def _call_member(self, obj, name, arg_values):
        self._check_library_visible(obj, name)
        method = self._find_method(obj, name)
        if method is None:
            raise runtime_error('成员不存在: ' + name, type = 'attribute_error')
        receiver = self.address_space.allocate(obj)
        args = [self.address_space.allocate(v) for v in arg_values]
        return self._call(method, [receiver] + args)

    def construct(self, typ, arg_values):
        if self._is_current('integer', typ):
            return self._integer_construct(arg_values)
        if self._is_current('none_type', typ):
            return self._get_none()
        if not self._is_type(typ) and isinstance(typ, instance):
            typ = typ.type
        obj = instance(typ)

        # 类型对象（type_type{} 构造结果）打标声明所在源文件，
        # 供 readonly/closed 的文件级权限判断使用
        if typ is self.type_type:
            obj.source_file = self._current_file
        init = self._find_method(typ, 'initialize')
        if isinstance(init, builtin_function) and typ is not self.type_type:
            type_type = self.type_type
            if type_type is not None:
                cell = type_type.members.get('initialize')
                if cell is not None and init is cell.value:
                    init = None
        if init is not None:
            receiver_cell = self.address_space.allocate(obj)
            args = [self.address_space.allocate(v) for v in arg_values]

            # 构造初始化是内部流程：self 直绑新建对象（不深拷贝），
            # 否则 *self 值传递会把 initialize 的修改写到副本上，新对象不被初始化
            self._call(
                init,
                [receiver_cell] + args,
                deep_copy_params = False
            )
        elif self._is_current('function_type', typ):
            raise runtime_error('类型没有定义 init 构造器，无法构造', type = 'type_error')
        elif arg_values:
            raise runtime_error('类型没有定义 init 构造器，不能传参构造', type = 'type_error')
        return obj

    def _integer_construct(self, args):
        if not args:
            return 0
        v = args[0]
        if isinstance(v, int):
            return v
        if isinstance(v, instance):
            value_cell = v.members.get('value')
            if value_cell is not None:
                return value_cell.value
            front_cell = v.members.get('front')
            if front_cell is not None:
                return front_cell.value
        raise runtime_error('integer 构造失败', type = 'type_error')

    # 参数类型位：兼容旧的 AST 标注与求值后直接保存的类型/匹配器值
    def _declared_types(self, cv, index):
        types = getattr(cv, 'types', None)
        if not types or index >= len(types):
            return []
        spec = types[index]
        if spec is None:
            return []
        if isinstance(spec, list):
            return spec
        if isinstance(spec, dict):
            resolved = self._resolve_type_annotation(spec, getattr(cv, 'env', None))
            return resolved[0]
        return [spec]

    # 把类型标注 AST（类型名或类型名列表）解析为 (类型对象列表, 类型名列表)。
    # 形参标注与定类声明共用这一套解析与校验。
    def _resolve_type_annotation(self, ast, env):
        kind = next(iter(ast))
        if kind == 'matcher':
            raise runtime_error(
                '形参类型标注暂不支持匹配器，请在定类声明中使用: x: ' + self._annotation_text(ast),
                type = 'type_error'
            )
        if kind == 'name':
            names = [ast['name']['value']]
        elif kind == 'list':
            names = []
            for item in ast['list']['items']:
                if next(iter(item)) != 'name':
                    raise runtime_error('类型标注必须是类型名或类型名列表', type = 'type_error')
                names.append(item['name']['value'])
        else:
            raise runtime_error('类型标注必须是类型名或类型名列表', type = 'type_error')
        if not names:
            raise runtime_error('类型标注不能为空: 应为类型名或类型名列表', type = 'type_error')
        types = []
        for name in names:
            cell = env.find(name) if env is not None else None
            if cell is None:
                raise runtime_error('类型未定义: ' + name, type = 'name_error')
            value = cell.value
            if value is not self.type_type and (not self._is_type(value)):
                raise runtime_error('类型标注必须是类型: ' + name, type = 'type_error')
            types.append(value)
        return types, names

    # 定类声明的类型标注解析：返回 (匹配器规格列表, 展示名列表)。
    # 规格可为类型对象或 matcher_value；[...] 列表内可混用，表示任一命中。
    def _resolve_annotation_specs(self, ast, env):
        kind = next(iter(ast))
        if kind == 'name':
            return self._resolve_type_annotation(ast, env)
        if kind == 'matcher':
            return self._resolve_annotation_matcher(ast, env)
        if kind == 'list':
            specs = []
            names = []
            for item in ast['list']['items']:
                item_kind = next(iter(item))
                if item_kind == 'name':
                    part_specs, part_names = self._resolve_type_annotation(item, env)
                elif item_kind == 'matcher':
                    part_specs, part_names = self._resolve_annotation_matcher(item, env)
                else:
                    raise runtime_error('类型标注必须是类型名或匹配器', type = 'type_error')
                specs.extend(part_specs)
                names.extend(part_names)
            if not specs:
                raise runtime_error('类型标注不能为空: 应为类型名或匹配器', type = 'type_error')
            return specs, names
        raise runtime_error('类型标注必须是类型名或匹配器', type = 'type_error')

    # 解析 类型名(参数...) 形式的匹配器标注，参数本身也可为类型/匹配器/混合列表
    def _resolve_annotation_matcher(self, ast, env):
        info = ast['matcher']
        target_ast = info['target']
        if next(iter(target_ast)) != 'name':
            raise runtime_error('匹配器的目标必须是类型名', type = 'type_error')
        target_name = target_ast['name']['value']
        cell = env.find(target_name) if env is not None else None
        if cell is None:
            raise runtime_error('类型未定义: ' + target_name, type = 'name_error')
        target = cell.value
        if target is not self.type_type and (not self._is_type(target)):
            raise runtime_error('匹配器的目标必须是类型: ' + target_name, type = 'type_error')
        args = []
        for arg_ast in info['args']:
            arg_specs, _names = self._resolve_annotation_specs(arg_ast, env)
            if len(arg_specs) == 1:
                args.append(arg_specs[0])
            else:
                args.append(self._build_list(arg_specs))
        return [matcher_value(target, args)], [self._annotation_text(ast)]

    # 把类型标注 AST 还原为便于报错的源码式文本
    def _annotation_text(self, ast):
        kind = next(iter(ast))
        if kind == 'name':
            return ast['name']['value']
        if kind == 'list':
            return '[' + ', '.join((self._annotation_text(i) for i in ast['list']['items'])) + ']'
        if kind == 'matcher':
            info = ast['matcher']
            return self._annotation_text(info['target']) + '(' + ', '.join(
                (self._annotation_text(a) for a in info['args'])
            ) + ')'
        return '<类型标注>'

    def _type_name(self, typ):
        if isinstance(typ, type_object) and typ.name:
            return typ.name
        for name, cell in self.global_scope.names.items():
            if cell.value is typ:
                return name

        # 前向声明（`*** number;`）留下的占位类型：引导库里的类型标注在真实类型
        # 定义之前就已求值，捕获到的是占位对象，按占位表的名字回报。
        for name, placeholder in self._core_placeholders.items():
            if placeholder is typ:
                return name
        return '<未知类型>'

    # 调用时按声明类型校验显式传入的实参（缺省参数用默认值补齐，不校验）
    def _check_param_type(self, cv, index, value):
        allowed = self._declared_types(cv, index)
        if not allowed:
            return
        actual = self._type_of(value)
        actual_name = self._type_name(actual)
        for t in allowed:
            if actual is t:
                return
            if isinstance(t, matcher_value) and self._match_value(value, t):
                return

        # 类型标注里引用的前向声明占位类型与真实类型不是同一个对象，
        # 名称一致时按同一类型接受（同名类型在全局作用域内唯一）
        if actual_name != '<未知类型>':
            for t in allowed:
                if self._type_name(t) == actual_name:
                    return

        # integer 与 number 互认（整数是数的子集），使 number 形参可接受整数实参
        for t in allowed:
            if self._type_name(t) in ('number', 'integer') and actual_name in ('number', 'integer'):
                return

        # address 是整数套壳：*name 与 /name 求值得到的是地址整数，
        # 直接作为 address 形参传入（for 的循环变量、try 的错误变量都靠这条路径）
        for t in allowed:
            if self._type_name(t) == 'address' and actual_name == 'integer':
                return
        names = ' / '.join((self._type_name(t) for t in allowed))
        raise runtime_error(
            '参数类型不匹配: ' + cv.params[index] + ' 期望 ' + names + '，实际 ' + actual_name,
            type = 'type_error'
        )

    # 形参传递模式：'*' 值传递（深拷贝实参）或 '**' 引用传递（直绑原 cell）
    def _param_mode(self, cv, index):
        modes = getattr(cv, 'param_modes', None)
        if modes and index < len(modes):
            return modes[index]
        return '*'

    # 构造递归超限错误：回溯帧全是同一函数的重复调用，挂完整调用链会打印
    # 上千行，这里只保留错误位置（由 annotate 补齐），不挂回溯。
    def _recursion_error(self):
        err = runtime_error('递归超限', type = 'control_error')
        err.trace = []
        return err

    # 语言层递归深度保护：按 Tanex Script 函数调用层数计数，而不是让
    # Python 的栈帧上限来决定何时算「递归超限」。
    def execute_function(self, cv, cells, frame_label = None, deep_copy_params = True):
        if self._ts_call_depth >= tanex_recursion_limit:
            raise self._recursion_error()
        self._ts_call_depth += 1
        try:
            return self._execute_function_impl(
                cv,
                cells,
                frame_label,
                deep_copy_params
            )
        except RecursionError:
            # Python 层真的先爆（极深嵌套表达式、深拷贝等）时，同样按
            # 普通的 Tanex 递归超限处理，不把 Python 原始异常泄漏给用户。
            raise self._recursion_error()
        finally:
            self._ts_call_depth -= 1

    def _execute_function_impl(self, cv, cells, frame_label = None, deep_copy_params = True):
        fscope = scope(cv.env)
        fscope.is_function = True
        for i, name in enumerate(cv.params):
            if i < len(cells):
                self._check_param_type(cv, i, cells[i].value)
                if deep_copy_params and self._param_mode(cv, i) != '**':
                    # * 值传递：深拷贝实参值到新 cell 再绑定，改副本不影响原对象
                    fscope.declare(
                        name,
                        self.address_space.allocate(
                            self._deep_copy(cells[i].value)
                        )
                    )
                else:
                    # ** 引用传递：直接绑定实参原 cell，修改直接作用原对象
                    # （构造初始化场景 deep_copy_params=False 时 *self 也直绑）
                    fscope.declare(name, cells[i])
            else:
                default = cv.defaults[i] if i < len(cv.defaults) else None
                if default is not None:
                    # 默认值可能是求值后的值，也可能是旧 AST 表达式
                    if isinstance(default, dict):
                        v = self._eval_in_file(
                            default,
                            fscope,
                            getattr(cv, 'file', None)
                        )
                    else:
                        v = default
                    cell = self.address_space.allocate(v)
                    fscope.declare(name, cell)
                else:
                    raise runtime_error('缺少参数: ' + name, type = 'arg_error')
        if len(cells) > len(cv.params):
            raise runtime_error(
                '参数过多: 期望 ' + str(len(cv.params)) + ' 个参数，实际传入 ' + str(len(cells)) + ' 个',
                type = 'arg_error'
            )
        saved_file = self._current_file
        saved_pos = self._current_pos
        self._push_frame(frame_label or '<函数>')
        if getattr(cv, 'file', None):
            self._current_file = cv.file
        self._current_pos = None
        try:
            result = None
            for stmt in cv.statements:
                self._step_check(stmt, fscope)
                try:
                    result = self.eval_node(stmt, fscope)
                except return_signal as rs:
                    if rs.depth > 1:
                        rs.depth -= 1
                        raise
                    return rs.value
            return self._get_none()
        except runtime_error as e:
            self._attach_trace(e)
            e.annotate(self._current_file, self._current_pos)
            raise
        finally:
            self._pop_frame()
            self._current_file = saved_file
            self._current_pos = saved_pos

    def execute_code_value(self, cv, take_last = False):
        fscope = scope(cv.env)
        for i, name in enumerate(cv.params):
            cell = self.address_space.allocate(self._get_none())
            fscope.declare(name, cell)
        saved_file = self._current_file
        saved_pos = self._current_pos
        self._push_frame('<代码块>')
        if getattr(cv, 'file', None):
            self._current_file = cv.file
        self._current_pos = None
        try:
            result = None
            for stmt in cv.statements:
                self._step_check(stmt, fscope)
                try:
                    result = self.eval_node(stmt, fscope)
                except return_signal as rs:
                    if rs.depth > 1:
                        rs.depth -= 1
                        raise
                    return rs.value
            if take_last:
                return result
            return self._get_none()
        except runtime_error as e:
            self._attach_trace(e)
            e.annotate(self._current_file, self._current_pos)
            raise
        finally:
            self._pop_frame()
            self._current_file = saved_file
            self._current_pos = saved_pos

    def _eval_branch(self, ast, env):
        if next(iter(ast)) == 'code':
            cv = code_value(
                ast['code']['statements'],
                env,
                file = self._current_file
            )
            return self.execute_code_value(cv)
        return self.eval_node(ast, env)

    # 真值
    def truthy(self, value):
        if isinstance(value, bool):
            return value
        if isinstance(value, int):
            return value != 0
        if isinstance(value, instance):
            method = self._find_method(value, 'boolean')
            if method is not None:
                result = self._call(method, [self.address_space.allocate(value)])
                return self.truthy(result)
            return True
        return True

    # 字面量构建
    def _build_string_from_py(self, text):
        codes = [ord(c) for c in text]
        str_type = self._resolve_global('string')
        if str_type is None:
            raise runtime_error('字符串类型未就绪', type = 'type_error')
        obj = self.construct(str_type, [])
        self.set_member(obj, 'data', self._build_list(codes))
        return obj

    # code 值元信息：把函数/代码块字面量的 AST 信息解析为 TSuc dictionary
    def _ensure_code_meta(self, cv) -> 'instance | None':
        if cv.meta is None:
            cv.meta = self._build_code_meta(
                cv.params,
                cv.defaults,
                len(cv.statements)
            )
        return cv.meta

    def _build_code_meta(self, params, defaults, statement_count) -> 'instance | None':
        dict_type = self._resolve_global('dictionary')
        if dict_type is None:
            return None
        meta = self.construct(dict_type, [])
        if not isinstance(meta, instance):
            return None
        name_list = self._build_list(
            [self._build_string_from_py(p) for p in params]
        )
        self._dictionary_set_key(meta, 'params', name_list)
        has_defaults = self._build_list(
            [self._boolean(d is not None) for d in defaults]
        )
        self._dictionary_set_key(meta, 'defaults', has_defaults)
        self._dictionary_set_key(meta, 'statements', statement_count)
        return meta

    def _dictionary_set_key(self, d, key, value):
        index_set = self._find_method(d.type, 'index_set')
        if index_set is None:
            raise runtime_error('dictionary 未定义 index_set', type = 'type_error')
        self._call(
            index_set,
            [
                self.address_space.allocate(d),
                self.address_space.allocate(self._build_string_from_py(key)),
                self.address_space.allocate(value)
            ]
        )

    def _build_list(self, py_values):
        # 内部建表不经过 list.initialize：引导库的 init/reserve 内部本身会用
        # $$ 循环（循环求值结束也会调用本函数），走构造流程会无限递归。
        list_type = self._resolve_global('list')
        if list_type is None:
            raise runtime_error('链表类型未就绪', type = 'type_error')
        count = len(py_values)
        capacity = count if count > 8 else 8
        cells = [self.address_space.allocate() for _ in range(capacity)]
        lst = instance(list_type)
        self._set_own_member(lst, 'data', cells[0].address)
        self._set_own_member(lst, 'capacity', capacity)
        self._set_own_member(lst, 'size', count)
        self._set_own_member(lst, '_space_size', 0)
        for cell, value in zip(cells, py_values):
            self.address_space.write(cell, self._deep_copy(value))
        return lst

    def _make_number_literal(self, raw):
        s = raw
        neg = s.startswith('-')
        if neg:
            s = s[1:]
        if '.' in s:
            int_part, frac_part = s.split('.', 1)
        else:
            int_part, frac_part = s, ''
        front = int(int_part) if int_part else 0
        back = int(frac_part) if frac_part else 0

        # 小数位位数按实际数字个数计算（下划线仅为数位分隔，不计入位数）
        back_digits = len(frac_part.replace('_', ''))
        if neg:
            front = -front
        number_type = self._resolve_global('number')
        obj = instance(number_type) if number_type is not None else instance(self._core_placeholders['number'])
        self._set_own_member(obj, 'front', front)
        self._set_own_member(obj, 'back', back)
        self._set_own_member(obj, 'back_digits', back_digits)
        return obj

    # 反引号特殊数字：带进制前缀得到整数，e 科学计数法得到 number
    def _make_special_number(self, raw):
        text = raw[1:-1]
        sign = -1 if text.startswith('-') else 1
        body = text[1:] if text[0] in '+-' else text
        prefix = body[:2].lower()
        bases = {'0x': 16, '0b': 2, '0o': 8, '0d': 10}
        if prefix in bases:
            return sign * int(body[2:], bases[prefix])
        return self._make_scientific_number(text)

    # 科学计数法按十进制数位展开为 number 的 front、back 与小数位数
    def _make_scientific_number(self, text: str):
        neg = text.startswith('-')
        s = text[1:] if text[0] in '+-' else text
        mantissa, sep, exponent_text = s.partition('e')
        if not sep:
            mantissa, _, exponent_text = s.partition('E')
        exponent = int(exponent_text)
        int_part, _, frac_part = mantissa.partition('.')
        digits = int_part + frac_part
        shift = exponent - len(frac_part)
        if shift >= 0:
            front = int(digits) * 10 ** shift
            back = 0
            back_digits = 0
        else:
            cut = len(digits) + shift
            if cut > 0:
                front = int(digits[:cut])
                back_text = digits[cut:]
            else:
                front = 0
                back_text = '0' * -cut + digits
            back = int(back_text)
            back_digits = len(back_text)
        if neg:
            front = -front
        number_type = self._resolve_global('number')
        obj = instance(number_type) if number_type is not None else instance(self._core_placeholders['number'])
        self._set_own_member(obj, 'front', front)
        self._set_own_member(obj, 'back', back)
        self._set_own_member(obj, 'back_digits', back_digits)
        return obj

    def _make_infinite_literal(self):
        inf_type = self._resolve_global('infinite_type')
        obj = instance(inf_type) if inf_type is not None else instance(self._core_placeholders['infinite_type'])
        self._set_own_member(obj, 'sign', 1)
        self._set_own_member(obj, 'infinity', True)
        return obj

    def _make_nan_literal(self):
        nan_type = self._resolve_global('nan_type')
        obj = instance(nan_type) if nan_type is not None else instance(self._core_placeholders['nan_type'])
        self._set_own_member(obj, 'nan_marker', True)
        return obj

    # 解析字符串字面量中的转义序列；合法性已由 tokenizer 在编译期校验
    # 覆盖 CPython str 字面量的全部形态：单字符、八进制、\x、\u、\U、\N{名称}、续行
    @staticmethod
    def _unescape_string(text: str) -> str:
        escapes = {
            'a': '\x07',
            'b': '\x08',
            'f': '\x0c',
            'n': '\n',
            'r': '\r',
            't': '\t',
            'v': '\x0b',
            '\\': '\\',
            '"': '"',
            "'": "'",
            '{': '{',
            '}': '}',
            '[': '[',
            ']': ']',
            '$': '$'
        }
        chars: list[str] = []
        index = 0
        size = len(text)
        while index < size:
            ch = text[index]
            if ch != '\\' or index + 1 >= size:
                chars.append(ch)
                index += 1
                continue
            escaped = text[index + 1]

            # 反斜杠加换行：续行，二者一并删除
            if escaped == '\n':
                index += 2
                continue
            if escaped == '\r':
                index += 3 if text[index + 2:index + 3] == '\n' else 2
                continue
            if escaped in escapes:
                chars.append(escapes[escaped])
                index += 2
                continue

            # 八进制 \o \oo \ooo
            if escaped in '01234567':
                end = index + 1
                while end < size and end < index + 4 and (text[end] in '01234567'):
                    end += 1
                chars.append(chr(int(text[index + 1:end], 8)))
                index = end
                continue

            # \xhh、\uXXXX、\UXXXXXXXX
            width = {'x': 2, 'u': 4, 'U': 8}.get(escaped)
            if width:
                chars.append(chr(int(text[index + 2:index + 2 + width], 16)))
                index += 2 + width
                continue

            # \N{名称}
            if escaped == 'N':
                close = text.index('}', index + 3)
                chars.append(unicodedata.lookup(text[index + 3:close]))
                index = close + 1
                continue
            chars.append('\\' + escaped)
            index += 2
        return ''.join(chars)

    # 求值分发
    def eval_node(self, node, env):
        kind = node.kind
        if isinstance(node.pos, list):
            self._current_pos = node.pos
        if kind == 'integer':
            return int(node['integer']['value'])
        if kind == 'number':
            return self._make_number_literal(node['number']['value'])
        if kind == 'special_number':
            return self._make_special_number(node['special_number']['value'])
        if kind == 'string':
            # 自行解析字符串转义，避免把源码交给 Python eval 触发
            # SyntaxWarning；合法转义集合由 tokenizer 在编译期校验。
            raw = node['string']['value']
            text = raw[1:-1].replace('\r\n', '\n').replace('\r', '\n')
            return self._build_string_from_py(self._unescape_string(text))
        if kind == 'nan_type':
            return self._make_nan_literal()
        if kind == 'infinite_type':
            return self._make_infinite_literal()
        if kind == 'name':
            return self._resolve(node['name']['value'], env).value
        if kind == 'code':
            return code_value(
                node['code']['statements'],
                env,
                file = self._current_file
            )
        if kind == 'list':
            return self._eval_list(node, env)
        if kind == 'dictionary_literal':
            return self._eval_dictionary_literal(node, env)
        if kind == 'break':
            raise break_signal()
        if kind == 'contiune':
            raise contiune_signal()
        if kind == 'unary':
            return self.eval_unary(node, env)
        if kind == 'binary':
            return self.eval_binary(node, env)
        if kind == 'brackets':
            # 括号表达式：直接透传求值内部表达式，不引入任何新语义，
            # 运行行为与裸表达式完全一致。
            return self.eval_node(node['brackets']['expr'], env)
        if kind == 'assignment':
            return self.eval_assignment(node, env)
        if kind == 'typed_declaration':
            return self.eval_typed_declaration(node, env)
        if kind == 'typed_space':
            return self._eval_typed_space(node, env)
        if kind == 'subscript':
            return self.eval_subscript(node, env)
        if kind == 'member':
            obj = self.eval_node(node['member']['left'], env)
            return self._get_member(obj, node['member']['right']['name']['value'])
        if kind == 'function':
            return self.eval_function(node, env)
        if kind == 'new':
            typ = self.eval_node(node['new']['type'], env)
            args = [self.eval_node(a, env) for a in node['new']['include']]
            return self.construct(typ, args)
        if kind == 'ternary':
            cond = self.eval_node(node['ternary']['condition'], env)
            if isinstance(cond, code_value):
                cond = self.execute_code_value(cond)
            if self.truthy(cond):
                return self._eval_branch(node['ternary']['true_branch'], env)
            return self._eval_branch(node['ternary']['false_branch'], env)
        if kind == 'try':
            return self.eval_try(node, env)
        if kind == 'import':
            return self.eval_import(node, env)
        if kind == 'include':
            return self.eval_include(node, env)
        raise runtime_error('未知的节点类型: ' + kind, type = 'type_error')

    def _eval_list(self, node, env):
        # 列表字面量直接由运行时建表，不依赖引导阶段的用户级 append 成员。
        values = [self.eval_node(item, env) for item in node['list']['items']]
        return self._build_list(values)

    # 裸花括号 {k: v, k2: v2} 字典字面量：求值为 [k, v] 成对列表，
    # 复用 dictionary 的构造/init 机制（与 dictionary{[[k, v], ...]} 等价）
    def _eval_dictionary_literal(self, node, env):
        pairs = self._build_list([])
        for kv in node['dictionary_literal']['items']:
            k = self.eval_node(kv[0], env)
            v = self.eval_node(kv[1], env)
            pair = self._build_list([k, v])
            self._call_member(pairs, 'append', [pair])
        dict_type = self._resolve_global('dictionary')
        if dict_type is None:
            raise runtime_error('dictionary 类型未就绪', type = 'type_error')
        return self.construct(dict_type, [pairs])

    # 一元运算符
    def _is_builtin_value(self, value):
        if not isinstance(value, instance):
            return True
        if self._type_name(value.type) in _error_type_names:
            return True
        return self._is_current('number', value.type) or self._is_current('boolean', value.type) or self._is_current('string', value.type) or self._is_current('list', value.type) or self._is_current('address', value.type) or self._is_current('projectile', value.type) or self._is_current('issue', value.type) or self._is_current('error', value.type) or self._is_current('warning', value.type) or self._is_current('exit', value.type) or self._is_current('infinite_type', value.type) or self._is_current('nan_type', value.type) or self._is_current('library', value.type)

    # 投出的值若是 exit（含其子类型）实例，返回整数退出码；否则返回 None
    def _exit_code_of(self, value):
        exit_type = self._resolve_global('exit')
        if exit_type is None or not isinstance(value, instance):
            return None
        cur = value.type
        seen = set()
        while cur is not None and id(cur) not in seen:
            if cur is exit_type:
                cell = self._find_member_cell(value, 'exit_code')
                code = cell.value if cell is not None else 0
                if isinstance(code, int) and (not isinstance(code, bool)):
                    return code
                return 0
            seen.add(id(cur))
            cur = self._get_inherit(cur)
        return None

    # 解地址：求值操作数得到地址整数，返回被指向的 cell（无名空间地址亦可）
    def _deref_cell(self, operand, env):
        addr = self.eval_node(operand, env)
        if isinstance(addr, instance):
            # 地址包装实例：优先取 value 成员（须为地址整数）
            vc = addr.members.get('value')
            if vc is not None and isinstance(vc.value, int) and self.address_space.exists(vc.value):
                addr = vc.value
        if not isinstance(addr, int):
            raise runtime_error('解地址目标不是地址', type = 'type_error')
        cell = self.address_space.get(addr)
        if cell is None:
            raise runtime_error('无效的地址', type = 'value_error')
        return cell

    def eval_unary(self, node, env):
        op = node['unary']['operator']
        operand = node['unary']['operand']
        if op == '??':
            # 注解读取有作用域：
            #   ??name        → 查当前文件/顶层作用域注解表
            #   ??lib.member  → lib 是已导入的库名，查该库独立注解空间
            #   ??type.member → 查当前作用域中的成员级注解（key 为 "type.member"）
            # 查不到一律报错（不再静默返回 none）
            if next(iter(operand)) == 'name':
                name = operand['name']['value']
                if name in self.annotations:
                    return self._build_string_from_py(self.annotations[name])
                if name in self.lib_annotations and '' in self.lib_annotations[name]:
                    return self._build_string_from_py(self.lib_annotations[name][''])
                raise runtime_error('注解不存在: ' + name, type = 'name_error')
            if next(iter(operand)) == 'member':
                left = operand['member']['left']
                right = operand['member']['right']
                if next(iter(left)) != 'name' or next(iter(right)) != 'name':
                    raise runtime_error('注解运算符 ?? 的成员链最多一层（库.成员）', type = 'type_error')
                lib_name = left['name']['value']
                member_name = right['name']['value']
                if lib_name in self.lib_annotations:
                    table = self.lib_annotations[lib_name]
                    if member_name in table:
                        return self._build_string_from_py(table[member_name])
                    raise runtime_error('注解不存在: ' + lib_name + '.' + member_name, type = 'name_error')
                key = lib_name + '.' + member_name
                if key in self.annotations:
                    return self._build_string_from_py(self.annotations[key])
                raise runtime_error('注解不存在: ' + key, type = 'name_error')
            raise runtime_error('注解运算符 ?? 的操作数必须是标识符或 库.成员', type = 'type_error')
        if op == '~':
            if env.parent is None:
                raise runtime_error('没有上级作用域', type = 'name_error')
            return self.eval_node(operand, env.parent)
        if op == '$' or op == 'return':
            raise return_signal(self.eval_node(operand, env))
        if op == '<-':
            value = self.eval_node(operand, env)
            exit_code = self._exit_code_of(value)
            if exit_code is not None:
                raise exit_signal(exit_code)
            raise throw_signal(value)
        if op == '!':
            return self._boolean(not self.truthy(self.eval_node(operand, env)))
        if op == '+':
            value = self.eval_node(operand, env)
            if isinstance(value, int):
                return value
            if isinstance(value, instance):
                method = self._find_method(value, 'positive')
                if method is not None:
                    return self._call(method, [self.address_space.allocate(value)])
                if self._is_builtin_value(value):
                    return value
                raise runtime_error('类型不支持一元正号', type = 'type_error')
            return value
        if op == '-':
            value = self.eval_node(operand, env)
            if isinstance(value, int):
                return -value
            if isinstance(value, instance):
                method = self._find_method(value, 'negative')
                if method is not None:
                    return self._call(method, [self.address_space.allocate(value)])
                return self._unary_minus(value)
            raise runtime_error('不支持一元负号', type = 'type_error')
        if op == '*':
            if next(iter(operand)) in ('integer', 'number'):
                return self._declare_many(operand, env, False)
            if next(iter(operand)) != 'name':
                raise runtime_error('声明符的操作数必须是名字', type = 'type_error')
            cell = self._resolve_or_declare(operand['name']['value'], env)

            # `*` 同时是取地址运算符：对已声明标识符一律放行，不改其声明种类。
            # 只有首次遇到（未显式声明过）才记为普通变量声明。
            if cell.decl_kind is None:
                cell.decl_kind = 'var'
            if cell.is_ref and cell.initialized:
                # 引用变量：b 即绑定目标空间，取地址返回目标空间地址
                return cell.value
            return cell.address
        if op == '/':
            # 解地址：操作数可为任意表达式，值为地址整数（无名空间地址亦可）
            cell = self._deref_cell(operand, env)
            return cell.value
        if op == '**':
            if next(iter(operand)) in ('integer', 'number'):
                return self._declare_many(operand, env, False)
            if next(iter(operand)) == 'name':
                # 引用变量声明：不要求预先存在，新变量绑定到独立空间并标记引用属性
                name = operand['name']['value']
                cell = self._resolve_or_declare(name, env)
                self._check_redeclare(cell, name, 'ref')
                if not cell.is_ref:
                    cell.is_ref = True
                    if cell.initialized:
                        cell.value = None
                return cell.address
            if next(iter(operand)) == 'member':
                # 引用表达式支持成员目标：返回成员 cell 的地址（引用语义，不深拷贝）
                obj = self.eval_node(operand['member']['left'], env)
                name = operand['member']['right']['name']['value']
                if not isinstance(obj, (instance, type_object)):
                    raise runtime_error('无法读取成员: ' + name, type = 'attribute_error')
                cell = obj.members.get(name)
                if cell is None:
                    raise runtime_error('成员不存在: ' + name, type = 'attribute_error')
                return cell.address
            raise runtime_error('引用声明的操作数必须是名字或成员', type = 'type_error')
        if op == '***':
            if next(iter(operand)) in ('integer', 'number'):
                return self._declare_many(operand, env, True)
            if next(iter(operand)) == 'name':
                name = operand['name']['value']
                cell = self._resolve_or_declare(name, env)
                self._check_redeclare(cell, name, 'const')
                cell.is_const = True
                return cell.address
            if next(iter(operand)) == 'member':
                obj = self.eval_node(operand['member']['left'], env)
                name = operand['member']['right']['name']['value']
                cell = obj.members.get(name)
                if cell is None:
                    self._check_addable(obj)
                    cell = self.address_space.allocate()
                    obj.members[name] = cell
                cell.is_const = True
                return cell.address
            raise runtime_error('常量声明的操作数必须是名字或成员', type = 'type_error')
        if op == '&' or op == '&&' or op == '&&&':
            # 连续（数量）声明：& N 普通连续空间 / && N 引用连续空间 / &&& N 常量连续空间
            if next(iter(operand)) not in ('integer', 'number'):
                raise runtime_error('连续声明操作数必须是整数', type = 'type_error')
            return self._declare_many(operand, env, op == '&&&')
        if op == 'type_of':
            return self._type_of(self.eval_node(operand, env))
        if op == 'delete':
            return self._delete_target(operand, env)
        raise runtime_error('不支持的一元运算符: ' + op, type = 'type_error')

    # 数量声明：*N / **N / ***N 声明 N 个连续空间，返回 [start, end]（首末地址）
    # type_ast 非空时把类型约束绑定到每个新分配的空间。
    def _declare_many(self, operand, env, is_const, type_ast = None, decl_name = None):
        if type_ast is None:
            types = None
            type_names = None
        else:
            types, type_names = self._resolve_annotation_specs(type_ast, env)
        if next(iter(operand)) == 'integer':
            n = int(operand['integer']['value'])
        else:
            value = self.eval_node(operand, env)
            if not isinstance(value, instance) or not self._is_current('number', value.type):
                raise runtime_error('声明符的数量必须是整数', type = 'type_error')
            num = self._number_to_py(value)
            if num != int(num):
                raise runtime_error(operand['number']['value'] + ' 不是整数', type = 'value_error')
            n = int(num)
        if n < 1:
            raise runtime_error('声明空间的数量必须 >= 1', type = 'arg_error')
        cells = [self.address_space.allocate() for _ in range(n)]
        if types is not None:
            label = decl_name or '连续声明'
            for cell in cells:
                self._bind_cell_type(cell, types, type_names, label)
        if is_const:
            for c in cells:
                c.is_const = True
                c.initialized = True
        space = self._build_list(
            [
                cells[0].address,
                cells[-1].address
            ]
        )

        # 标记这是连续空间描述，供 list{& N} 识别为容量而不是元素来源。
        self._set_own_member(space, '_space_size', n)
        return space

    def _unary_minus(self, value):
        if isinstance(value, int):
            return -value
        if isinstance(value, instance):
            if self._is_current('number', value.type):
                front_cell = value.members.get('front')
                back_cell = value.members.get('back')
                bd_cell = value.members.get('back_digits')
                number_type = self._resolve_global('number')
                obj = instance(number_type) if number_type is not None else instance(self._core_placeholders['number'])
                front = -front_cell.value if front_cell is not None else 0
                self._set_own_member(obj, 'front', front)
                self._set_own_member(obj, 'back', back_cell.value if back_cell else 0)
                self._set_own_member(obj, 'back_digits', bd_cell.value if bd_cell else 0)
                return obj
            if self._is_current('infinite_type', value.type):
                sign_cell = value.members.get('sign')
                sign = sign_cell.value if sign_cell else 1
                inf_type = self._resolve_global('infinite_type')
                obj = instance(inf_type) if inf_type is not None else instance(self._core_placeholders['infinite_type'])
                self._set_own_member(obj, 'sign', -sign)
                self._set_own_member(obj, 'infinity', True)
                return obj
            if self._is_current('nan_type', value.type):
                return self._make_nan_literal()
        raise runtime_error('不支持一元负号', type = 'type_error')

    def _type_of(self, value):
        if isinstance(value, int):
            return self._resolve_global('integer')
        if isinstance(value, instance):
            return value.type
        if isinstance(value, str):
            return self._resolve_global('address')
        if isinstance(value, code_value):
            return self._resolve_global('code')
        if isinstance(value, matcher_value):
            return self._resolve_global('code')
        if isinstance(value, builtin_function):
            return self._resolve_global('code')
        if isinstance(value, type_object):
            return self.type_type
        raise runtime_error('无法获取值的类型', type = 'type_error')

    # 赋值
    def _assign_target(self, left, env):
        self._member_target = None
        kind = next(iter(left))

        # 处理括号表达式：(expr) 与 expr 具有相同的赋值目标属性
        if kind == 'brackets':
            return self._assign_target(left['brackets']['expr'], env)
        if kind == 'name':
            return self._resolve_or_declare(left['name']['value'], env)
        if kind == 'unary':
            op = left['unary']['operator']
            operand = left['unary']['operand']
            if op == '*':
                if next(iter(operand)) != 'name':
                    raise runtime_error('声明符的操作数必须是名字', type = 'type_error')
                cell = self._resolve_or_declare(operand['name']['value'], env)

                # `*` 兼作取地址，重复 `*a` 属合法赋值/取地址，不做种类校验
                if cell.decl_kind is None:
                    cell.decl_kind = 'var'
                return cell
            if op == '**':
                if next(iter(operand)) == 'name':
                    # 引用变量声明：不要求预先存在，标记引用属性
                    name = operand['name']['value']
                    cell = self._resolve_or_declare(name, env)
                    self._check_redeclare(cell, name, 'ref')
                    cell.is_ref = True
                    return cell
                if next(iter(operand)) == 'member':
                    # 引用别名支持成员目标：`**obj.x = v` 对成员做引用写入（不深拷贝）
                    obj = self.eval_node(operand['member']['left'], env)
                    name = operand['member']['right']['name']['value']
                    if not isinstance(obj, (instance, type_object)):
                        raise runtime_error('无法设置成员: ' + name, type = 'attribute_error')
                    self._check_readonly_write(obj, name)
                    self._check_const_member_write(obj, name)
                    cell = obj.members.get(name)
                    if cell is None:
                        self._check_addable(obj)
                        cell = self.address_space.allocate()
                        obj.members[name] = cell
                    return cell
                raise runtime_error('引用声明的操作数必须是名字或成员', type = 'type_error')
            if op == '***':
                if next(iter(operand)) == 'name':
                    name = operand['name']['value']
                    cell = self._resolve_or_declare(name, env)
                    self._check_redeclare(cell, name, 'const')
                    cell.is_const = True
                    return cell
                if next(iter(operand)) == 'member':
                    obj = self.eval_node(operand['member']['left'], env)
                    name = operand['member']['right']['name']['value']
                    if not isinstance(obj, (instance, type_object)):
                        raise runtime_error('无法设置成员: ' + name, type = 'attribute_error')
                    self._check_readonly_write(obj, name)
                    self._check_const_member_write(obj, name)
                    cell = obj.members.get(name)
                    if cell is None:
                        self._check_addable(obj)
                        cell = self.address_space.allocate()
                        obj.members[name] = cell
                    cell.is_const = True
                    self._member_target = (obj, name)
                    return cell
                raise runtime_error('常量声明的操作数必须是名字或成员', type = 'type_error')
            if op == '/':
                # 解地址赋值：操作数可为任意表达式，值为地址整数（无名空间地址亦可）
                return self._deref_cell(operand, env)
            raise runtime_error('无效的赋值目标', type = 'value_error')
        if kind == 'member':
            obj = self.eval_node(left['member']['left'], env)
            name = left['member']['right']['name']['value']
            if not isinstance(obj, (instance, type_object)):
                raise runtime_error('无法设置成员: ' + name, type = 'attribute_error')

            # 赋值目标解析前同步：保证写回打在最新的 cell 上，
            # 且 Python 侧刚发生的变更不会被过期的 TS 值覆盖。
            self._py_sync_live(obj)
            self._check_readonly_write(obj, name)
            self._check_const_member_write(obj, name)
            cell = obj.members.get(name)
            if cell is None:
                self._check_addable(obj)
                cell = self.address_space.allocate()
                obj.members[name] = cell
            self._member_target = (obj, name)
            return self._py_tag_writeback(obj, name, cell)
        if kind == 'subscript':
            obj = self.eval_node(left['subscript']['left'], env)
            idx = self.eval_node(left['subscript']['right'], env)
            if isinstance(obj, instance):
                index_method = self._find_method(obj, 'index')
                if index_method is not None:
                    receiver = self.address_space.allocate(obj)
                    idx_cell = self.address_space.allocate(idx)
                    result = self._call(index_method, [receiver, idx_cell])
                    cell = self._addr_to_cell(result)
                    if cell is not None:
                        return cell
            raise runtime_error('类型不支持下标操作', type = 'index_error')
        raise runtime_error('无效的赋值目标', type = 'value_error')

    # 定类声明：[声明符] 名字 : 类型 [= 表达式]
    # 语义：类型约束绑到存储单元（cell.decl_types），此后任何写入都要校验；
    #       声明符省略等价 *，*** 追加只读，** 把约束挂到被指向的存储单元。
    # 带类型的连续/数量声明：&N:类型、*N:类型 等，约束绑定到每个新空间。
    def _eval_typed_space(self, node, env):
        info = node['typed_space']
        operator = info['operator']
        count_kind = next(iter(info['count']))
        label = operator + info['count'][count_kind]['value']
        return self._declare_many(
            info['count'],
            env,
            operator in ('&&&', '***'),
            type_ast = info['type'],
            decl_name = label
        )

    def eval_typed_declaration(self, node, env):
        info = node['typed_declaration']
        declarator = info['declarator']
        name = info['name']
        value_node = info['value']
        types, type_names = self._resolve_annotation_specs(info['type'], env)
        if declarator == '**':
            return self._declare_typed_ref(name, types, type_names, value_node, env)
        cell = self._resolve_or_declare(name, env)
        if declarator == '***':
            self._check_redeclare(cell, name, 'const')
            cell.is_const = True
        elif cell.decl_kind is None:
            cell.decl_kind = 'var'
        self._bind_cell_type(cell, types, type_names, name)
        if value_node is None:
            return cell.address
        v = self.eval_node(value_node, env)

        # 与普通赋值一致：右操作数为标识符时深拷贝其存储内容
        if next(iter(value_node)) == 'name':
            v = self._deep_copy(v)
        self._assert_cell_type(cell, v)

        # 写回可能失败，先留旧值供回滚
        old_value = cell.value
        self.address_space.write(cell, v)
        self._py_apply_writeback(cell, v, old_value)
        return cell.address

    # 引用定类声明：** 名字 : 类型 = 目标
    # 约束挂在被指向的存储单元上；目标为解地址表达式时直接复用该单元，
    # 否则新建单元保存右值。引用变量自身只存地址，不参与类型校验。
    def _declare_typed_ref(self, name, types, type_names, value_node, env):
        if value_node is None:
            raise runtime_error('引用定类声明必须给出绑定目标: ** ' + name + ': 类型 = 目标', type = 'type_error')
        cell = self._resolve_or_declare(name, env)
        self._check_redeclare(cell, name, 'ref')
        cell.is_ref = True
        if next(iter(value_node)) == 'unary' and value_node['unary']['operator'] == '/':
            target_cell = self._deref_cell(value_node['unary']['operand'], env)
            if target_cell.value is not None:
                self._assert_value_type(target_cell.value, types, type_names, name)
            self._bind_cell_type(target_cell, types, type_names, name)
        else:
            v = self.eval_node(value_node, env)
            self._assert_value_type(v, types, type_names, name)
            target_cell = self.address_space.allocate(v)
            self._bind_cell_type(target_cell, types, type_names, name)
        cell.value = target_cell.address
        cell.initialized = True
        return cell.value

    # 类型约束断言：值的运行时类型必须命中声明列表。
    # 严格按类型身份比较，不做 integer/number 互认——定类声明声明什么就只收什么。
    def _assert_value_type(self, value, types, type_names, name = None):
        for spec in types:
            if self._match_value(value, spec):
                return
        declared_text = ' / '.join(type_names) if type_names else '<未知类型>'
        subject = ' ' + name if name else ''
        raise runtime_error(
            '类型不匹配:' + subject + ' 声明为 ' + declared_text + '，实际 ' + self._type_name(self._type_of(value)),
            type = 'type_error'
        )

    # 匹配判定：matcher 可为类型对象、matcher_value、类型/匹配器列表、none 或可调用值。
    # 列表表示「任一命中」；none 是通配。类型对象上的 match 特殊成员接收
    # (候选值, 匹配参数)，缺省的匹配参数传 none。
    def _match_value(self, value, matcher):
        none_value = self._resolve_global('none')
        if matcher is None or matcher is none_value or matcher is self._none_fallback:
            return True

        # 形参按值传递时 none 会被深拷贝，身份比较失效，按类型识别通配
        if isinstance(matcher, instance) and self._is_current('none_type', matcher.type):
            return True
        if isinstance(matcher, matcher_value):
            method = self._find_method(matcher.target, 'match')
            if method is None:
                return self._type_of(value) is matcher.target
            cells = [self.address_space.allocate(value)]
            extra = matcher.args if matcher.args else [none_value]
            cells.extend((self.address_space.allocate(a) for a in extra))
            return self.truthy(self._call(method, cells))
        if self._is_type(matcher) or isinstance(matcher, type_object):
            method = self._find_method(matcher, 'match')
            if method is None:
                return self._type_of(value) is matcher
            cells = [
                self.address_space.allocate(value),
                self.address_space.allocate(none_value if none_value is not None else self._get_none())
            ]
            return self.truthy(self._call(method, cells))
        if isinstance(matcher, instance) and self._is_current('list', matcher.type):
            for item in self._list_to_py(matcher):
                if self._match_value(value, item):
                    return True
            return False
        if isinstance(matcher, (code_value, builtin_function, python_function)):
            return self.truthy(self._call(matcher, [self.address_space.allocate(value)]))
        raise runtime_error('无效的匹配器', type = 'type_error')

    # 内置匹配辅助：match_value(值, 匹配器)，供引导库的 match 成员复用
    def _builtin_match_value(self, interp, receiver, args):
        if not args:
            raise runtime_error('match_value 需要 2 个参数: match_value(值, 匹配器)', type = 'arg_error')
        return self._boolean(self._match_value(receiver, args[0]))

    # 内置匹配器构造：matcher_of(类型, 参数...) -> 可传给 match_value 的匹配器值
    def _builtin_matcher_of(self, interp, receiver, args):
        if not (self._is_type(receiver) or isinstance(receiver, type_object)):
            raise runtime_error('matcher_of 的第一个参数必须是类型', type = 'type_error')
        return matcher_value(receiver, list(args))

    # 按存储单元上记录的定类约束校验待写入值；未绑定约束时直接放行
    def _assert_cell_type(self, cell, value):
        types = getattr(cell, 'decl_types', None)
        if not types:
            return
        self._assert_value_type(value, types, cell.decl_type_names, cell.decl_name)

    # 把类型约束绑定到存储单元：同一组类型重复声明幂等，换类型要求先 delete
    def _bind_cell_type(self, cell, types, type_names, name):
        existing = getattr(cell, 'decl_types', None)
        if existing is not None:
            if len(existing) == len(types) and all((a is b for a, b in zip(existing, types))):
                return
            raise runtime_error('标识符已声明类型，需先 delete 再声明: ' + name, type = 'name_error')
        cell.decl_types = types
        cell.decl_type_names = type_names
        cell.decl_name = name

    def eval_assignment(self, node, env):
        op = node['assignment']['operator']
        target = node['assignment']['left']
        right = node['assignment']['right']

        # 列表解构赋值语法已取消：左侧为列表字面量一律视为无效赋值目标
        if next(iter(target)) == 'list':
            raise runtime_error('无效的赋值目标', type = 'value_error')

        # 引用变量绑定：`**name = RHS` 声明引用变量（不要求预先存在）。
        # RHS 为一元解地址表达式时绑定到被解出的空间；否则新建空间保存 RHS 值。
        if next(iter(target)) == 'unary' and target['unary']['operator'] == '**' and (next(iter(target['unary']['operand'])) == 'name'):
            name = target['unary']['operand']['name']['value']
            cell = self._resolve_or_declare(name, env)
            self._check_redeclare(cell, name, 'ref')
            cell.is_ref = True
            if next(iter(right)) == 'unary' and right['unary']['operator'] == '/':
                target_cell = self._deref_cell(right['unary']['operand'], env)
                if target_cell is None:
                    raise runtime_error('无效的地址', type = 'value_error')
            else:
                v = self.eval_node(right, env)
                target_cell = self.address_space.allocate(v)
            cell.value = target_cell.address
            cell.initialized = True
            return cell.value

        # 下标赋值：统一调用对象的 index 函数，根据返回的可写地址进行更改；
        # index 未命中（返回 none 等非地址结果）时，若对象提供 index_set（插入语义）则调用
        if next(iter(target)) == 'subscript':
            obj = self.eval_node(target['subscript']['left'], env)
            idx = self.eval_node(target['subscript']['right'], env)
            if not isinstance(obj, instance):
                raise runtime_error('类型不支持下标写入', type = 'index_error')
            if op == '=':
                v = self.eval_node(right, env)
                self._subscript_store(obj, idx, v)
                return v
            old = self.eval_subscript(target, env)
            r = self.eval_node(right, env)
            v = self._binary_apply(op[:-1], old, r)
            self._subscript_store(obj, idx, v)
            return v
        if op == '=':
            cell = self._assign_target(target, env)
            v = self.eval_node(right, env)

            # `=` 右操作数为标识符时深拷贝其存储内容（引用别名用 `**`，不拷贝）
            if next(iter(right)) == 'name' and (not self._is_ref_decl_target(target)):
                v = self._deep_copy(v)

            # 定类声明约束：写入前校验值的运行时类型
            self._assert_cell_type(cell, v)

            # 常量首次绑定时标记其指向对象的成员树；仅在非函数作用域生效，
            # 避免 bootstrap/用户函数内部 `*** node = ...` 等局部常量声明
            # 把共享对象（如 list 元素节点）误标为常量。
            if cell.is_const and (not cell.initialized) and (not self._in_function_scope(env)):
                self._mark_tree_const(v)

            # 写回可能失败，先留旧值供回滚
            old_value = cell.value
            self.address_space.write(cell, v)
            self._py_apply_writeback(cell, v, old_value)
            self._apply_member_write_hook(v)
            return v
        cell = self._assign_target(target, env)
        old = cell.value
        r = self.eval_node(right, env)
        inner = op[:-1]
        v = self._binary_apply(inner, old, r)
        self._assert_cell_type(cell, v)
        self.address_space.write(cell, v)
        self._py_apply_writeback(cell, v, old)
        return v

    # 新 list 的地址槽位：slot(index) 返回连续存储单元的地址。
    # 只有新 list 提供 slot 特殊成员，linked_list 与其它类型仍走 index/index_set。
    def _list_slot_cell(self, obj, index):
        if not isinstance(obj, instance) or not self._is_current('list', obj.type):
            return None
        slot_method = self._find_method(obj, 'slot')
        if slot_method is None:
            return None
        result = self._call(
            slot_method,
            [
                self.address_space.allocate(obj),
                self.address_space.allocate(index)
            ]
        )
        addr = None
        if isinstance(result, int) and (not isinstance(result, bool)):
            addr = result
        elif isinstance(result, instance):
            ac = result.members.get('address_string')
            if ac is not None and isinstance(ac.value, int):
                addr = ac.value
        if addr is None:
            raise runtime_error('list.slot 未返回有效地址', type = 'index_error')
        cell = self.address_space.get(addr)
        if cell is None:
            raise runtime_error('无效的地址', type = 'value_error')
        return cell

    # 下标统一写入：新 list 直接写地址槽位；其它类型保持原逻辑
    def _subscript_store(self, obj, idx, value):
        if not isinstance(obj, instance):
            raise runtime_error('类型不支持下标写入', type = 'index_error')
        slot = self._list_slot_cell(obj, idx)
        if slot is not None:
            self.address_space.write(slot, value)
            return
        index_method = self._find_method(obj, 'index')
        if index_method is None:
            raise runtime_error('类型不支持下标写入', type = 'index_error')
        result = self._call(
            index_method,
            [
                self.address_space.allocate(obj),
                self.address_space.allocate(idx)
            ]
        )
        cell = self._addr_to_cell(result)
        if cell is not None:
            self.address_space.write(cell, value)
            return
        set_method = self._find_method(obj, 'index_set')
        if set_method is None:
            raise runtime_error('下标结果不提供可写地址', type = 'index_error')
        self._call(
            set_method,
            [
                self.address_space.allocate(obj),
                self.address_space.allocate(idx),
                self.address_space.allocate(value)
            ]
        )

    # 判断赋值目标是否为引用声明目标（** 或 & **）：右操作数为标识符时不深拷贝
    def _is_ref_decl_target(self, target):
        if next(iter(target)) != 'unary':
            return False
        op = target['unary']['operator']
        if op == '**':
            return True
        return False

    # 把 index 返回值转换为可写 cell：int 视为地址，instance 取其 value 成员 cell
    def _addr_to_cell(self, result):
        if isinstance(result, int):
            cell = self.address_space.get(result)
            if cell is None:
                raise runtime_error('无效的地址', type = 'value_error')
            return cell
        if isinstance(result, instance):
            value_cell = result.members.get('value')
            if value_cell is not None:
                return value_cell
        return None

    # delete 目标定位：name / member / subscript，返回目标 cell
    # name      —— 沿作用域链解析，仅解绑自身标识符并物理移除 cell
    # member    —— 从对象 own members 中取出并移除该成员 cell
    # subscript —— 调用对象 index 获取目标 cell（list 返回元素值所在 cell）
    def _delete_target(self, target, env):
        kind = next(iter(target))
        if kind == 'name':
            name = target['name']['value']
            cell = env.find(name)
            if cell is None:
                raise runtime_error('变量未定义: ' + name, type = 'name_error')

            # 引用变量：**x 只解绑 x 标识符 + 删自己 cell，目标 y 及其空间不动
            if cell.is_ref:
                env.unbind(name)
                self.address_space.deallocate(cell.address)
                return self._get_none()

            # 普通/常量变量：有 free 先调"删全"，再清空 own members、解绑并移除 cell
            if not self._maybe_free(cell.value):
                self._clear_own_members(cell.value)
            env.unbind(name)
            self.address_space.deallocate(cell.address)
            return self._get_none()
        if kind == 'member':
            obj = self.eval_node(target['member']['left'], env)
            name = target['member']['right']['name']['value']
            if not isinstance(obj, (instance, type_object)):
                raise runtime_error('无法删除成员: ' + name, type = 'attribute_error')
            self._check_readonly_write(obj, name)
            cell = obj.members.get(name)
            if cell is None:
                raise runtime_error('成员不存在: ' + name, type = 'attribute_error')
            if cell.is_ref:
                del obj.members[name]
                self.address_space.deallocate(cell.address)
                return self._get_none()
            if not self._maybe_free(cell.value):
                self._clear_own_members(cell.value)
            del obj.members[name]
            self.address_space.deallocate(cell.address)
            return self._get_none()
        if kind == 'subscript':
            obj = self.eval_node(target['subscript']['left'], env)
            idx = self.eval_node(target['subscript']['right'], env)
            if not isinstance(obj, instance):
                raise runtime_error('类型不支持下标删除', type = 'index_error')
            slot = self._list_slot_cell(obj, idx)
            if slot is not None:
                self.address_space.write(slot, self._get_none())
                return slot.value
            index_method = self._find_method(obj, 'index')
            if index_method is None:
                raise runtime_error('类型不支持下标删除', type = 'index_error')
            result = self._call(
                index_method,
                [
                    self.address_space.allocate(obj),
                    self.address_space.allocate(idx)
                ]
            )
            cell = self._addr_to_cell(result)
            if cell is None:
                raise runtime_error('下标结果不提供可删除地址', type = 'index_error')
            if cell.is_ref:
                self.address_space.deallocate(cell.address)
                return self._get_none()
            if not self._maybe_free(cell.value):
                self._clear_own_members(cell.value)
            self.address_space.deallocate(cell.address)
            return self._get_none()
        raise runtime_error('delete 目标不受支持: ' + kind, type = 'value_error')

    # 清空值对象 own members（只删本体：标识符 + cell + 值对象自身成员表）
    def _clear_own_members(self, value):
        if isinstance(value, (instance, type_object)):
            value.members.clear()
        elif isinstance(value, code_value):
            value.params = []
            value.defaults = []
            value.statements = []

    # 若值对象类型链上有 free 成员则调用它做"删全"，返回是否已调用
    def _maybe_free(self, value):
        free = self._find_method(value, 'free')
        if free is None:
            return False
        self._call(free, [self.address_space.allocate(value)])
        return True

    # 二元运算符
    def eval_binary(self, node, env):
        op = node['binary']['operator']
        if op == '=>':
            return self._eval_arrow(node, env)
        if op == '$':
            left = self.eval_node(node['binary']['left'], env)
            right = self.eval_node(node['binary']['right'], env)
            return self._eval_multiple_return(left, right)
        if op == '|>':
            return self._eval_pipe(node, env)
        if op == '$$':
            return self._eval_loop(node, env)
        if op == '<<':
            return self._eval_output(node, env)
        if op == '>>':
            return self._eval_input(node, env)
        if op == 'in':
            return self._eval_in(node, env)
        if op in ('&&', '||'):
            return self._eval_logic(node, env)
        left = self.eval_node(node['binary']['left'], env)
        right = self.eval_node(node['binary']['right'], env)
        return self._binary_apply(op, left, right)

    # $ 二元跳出：n $ value，n 层返回，n 必须为正整数（bool 不是合法层数）
    def _eval_multiple_return(self, depth_value, value):
        if not isinstance(depth_value, int) or isinstance(depth_value, bool):
            raise runtime_error('$ 二元跳出的左操作数必须是整数层数', type = 'control_error')
        if depth_value < 1:
            raise runtime_error('$ 二元跳出层数必须 >= 1', type = 'control_error')
        raise return_signal(value, depth = depth_value)

    # 管道 |>：a |> f 等价于 f(a)，首参注入。右侧必须是函数引用（name/member），
    # 不允许带参调用形式（如 a |> f(1)），带参会按设计直接报错。
    def _eval_pipe(self, node, env):
        right_ast = node['binary']['right']
        kind = next(iter(right_ast))
        if kind not in ('name', 'member'):
            raise runtime_error(
                '管道 |> 右侧必须是函数引用（标识符或成员），' + '不支持带参调用形式，请改用 f(a, ...) 直接调用',
                type = 'type_error'
            )
        call_ast = {
            'function': {
                'name': right_ast,
                'arg': [node['binary']['left']],
                'pos': node['binary'].get('pos')
            }
        }
        return self.eval_function(call_ast, env)

    def _binary_apply(self, op, left, right):
        if op in _arith_slot:
            return self._arith(op, left, right)
        if op in _cmp_slot:
            return self._compare(op, left, right)
        raise runtime_error('不支持的运算符: ' + op, type = 'type_error')

    def _arith(self, op, left, right):
        if isinstance(left, int) and isinstance(right, int):
            return self._int_arith(op, left, right)

        # 字符串插值胶水：string + 非 string 时先把右操作数按 string
        # 特殊成员转成字符串（拍板设计 "hello ${a}" 等价 "hello " + a.string），
        # 再复用 string.addition 拼接
        if op == '+' and isinstance(left, instance) and self._is_current('string', left.type) and (not (isinstance(right, instance) and self._is_current('string', right.type))):
            if isinstance(right, int):
                right = self._build_string_from_py(str(right))
            else:
                codes = self._list_to_py(self._get_string_value(right))
                right = self._build_string_from_py(
                    ''.join((chr(c) for c in codes))
                )
        method = self._find_method(left, _arith_slot[op])
        if method is not None:
            receiver = self.address_space.allocate(left)
            arg = self.address_space.allocate(right)
            return self._call(method, [receiver, arg])

        # 反向兜底：左操作数无对应方法时，尝试右操作数的 other_<method>
        # 例如 a + b：先试 a.addition(b)，失败则试 b.other_addition(a)
        other_method_name = _other_arith_slot.get(op)
        if other_method_name:
            other_method = self._find_method(right, other_method_name)
            if other_method is not None:
                receiver = self.address_space.allocate(right)
                arg = self.address_space.allocate(left)
                return self._call(other_method, [receiver, arg])
        raise runtime_error('类型不支持运算: ' + op, type = 'type_error')

    def _int_arith(self, op, a, b):
        if op == '+':
            return a + b
        if op == '-':
            return a - b
        if op == '*':
            return a * b
        if op == '/' or op == '\\':
            if b == 0:
                raise runtime_error('除数不能为 0', type = 'zero_division_error')
            return a // b
        if op == '%':
            if b == 0:
                raise runtime_error('模运算除数不能为 0', type = 'zero_division_error')
            return a % b
        if op == '^':
            if b < 0:
                raise runtime_error('不支持负指数', type = 'arith_error')
            return a ** b
        raise runtime_error('不支持的运算符: ' + op, type = 'type_error')

    def _compare(self, op, left, right):
        left_is_type = self._is_type(left) or isinstance(left, type_object)
        right_is_type = self._is_type(right) or isinstance(right, type_object)
        if left_is_type or right_is_type:
            # 类型相等按继承表匹配：子类型等于自身及其全部祖先，
            # 因此 type_of a{} == b 在 a 继承 b 时为真
            if left_is_type and right_is_type and (op in ('==', '!=')):
                matched = self._type_matches(left, right)
                return self._boolean(matched if op == '==' else not matched)
            return self._compare_identity(op, left, right)
        if isinstance(left, int) and isinstance(right, int):
            if op == '>':
                return self._boolean(left > right)
            if op == '<':
                return self._boolean(left < right)
            if op == '>=':
                return self._boolean(left >= right)
            if op == '<=':
                return self._boolean(left <= right)
            if op == '==':
                return self._boolean(left == right)
            if op == '!=':
                return self._boolean(left != right)
        method = self._find_method(left, _cmp_slot[op])
        if method is not None:
            receiver = self.address_space.allocate(left)
            arg = self.address_space.allocate(right)
            return self._call(method, [receiver, arg])

        # 反向兜底：左操作数无对应比较方法时，尝试右操作数的 other_<method>
        other_method_name = _other_cmp_slot.get(op)
        if other_method_name:
            other_method = self._find_method(right, other_method_name)
            if other_method is not None:
                receiver = self.address_space.allocate(right)
                arg = self.address_space.allocate(left)
                result = self._call(other_method, [receiver, arg])
                return result
        slots, combine = _fallback_map[op]
        results = []
        for slot in slots:
            m = self._find_method(left, slot)
            if m is None:
                return self._compare_fallback(op, left, right)
            receiver = self.address_space.allocate(left)
            arg = self.address_space.allocate(right)
            results.append(self.truthy(self._call(m, [receiver, arg])))
        if combine == 'or':
            return self._boolean(not any(results))
        return self._boolean(not results[0])

    def _compare_fallback(self, op, left, right):
        method = self._find_method(left, 'compare')
        if method is not None:
            receiver = self.address_space.allocate(left)
            arg = self.address_space.allocate(right)
            sign = self._compare_sign(self._call(method, [receiver, arg]))
            if op == '>':
                return self._boolean(sign > 0)
            if op == '<':
                return self._boolean(sign < 0)
            if op == '>=':
                return self._boolean(sign >= 0)
            if op == '<=':
                return self._boolean(sign <= 0)
            if op == '==':
                return self._boolean(sign == 0)
            if op == '!=':
                return self._boolean(sign != 0)
            raise runtime_error('不支持的运算符: ' + op, type = 'type_error')
        return self._compare_identity(op, left, right)

    def _compare_identity(self, op, left, right):
        identical = left is right
        if op == '==':
            return self._boolean(identical)
        if op == '!=':
            return self._boolean(not identical)
        if op == '<=' or op == '>=':
            return self._boolean(identical)
        if op == '<' or op == '>':
            return self._boolean(False)
        raise runtime_error('不支持的运算符: ' + op, type = 'type_error')

    def _compare_sign(self, value):
        if isinstance(value, int):
            return value
        if isinstance(value, instance):
            if self._is_current('number', value.type):
                front_cell = value.members.get('front')
                back_cell = value.members.get('back')
                front = front_cell.value if front_cell is not None else 0
                back = back_cell.value if back_cell is not None else 0
                return front if front != 0 else back
        raise runtime_error('compare 特殊成员的返回值必须是 integer 或 number', type = 'type_error')

    def _eval_logic(self, node, env):
        op = node['binary']['operator']
        left = self.eval_node(node['binary']['left'], env)
        if op == '&&':
            if not self.truthy(left):
                return self._boolean(False)
            return self._boolean(self.truthy(self.eval_node(node['binary']['right'], env)))
        if self.truthy(left):
            return self._boolean(True)
        return self._boolean(self.truthy(self.eval_node(node['binary']['right'], env)))

    # 匿名函数
    def _eval_arrow(self, node, env):
        # 参数求值在独立的子作用域进行，声明表达式只在这里建单元，
        # 不会污染函数定义处的外层作用域。
        param_scope = scope(env)
        param_scope.is_function = True
        params, defaults, types, modes, addresses = self._extract_params(
            node['binary']['left'],
            param_scope
        )
        right_ast = node['binary']['right']
        if next(iter(right_ast)) != 'code':
            raise runtime_error('=> 右侧必须是代码块 { ... }', type = 'type_error')
        cv = code_value(
            right_ast['code']['statements'],
            env,
            params = params,
            defaults = defaults,
            types = types,
            param_modes = modes,
            file = self._current_file
        )
        cv.param_addresses = addresses
        fn_type = self._resolve_global('function_type')
        if fn_type is None:
            raise runtime_error('function_type 类型未就绪', type = 'type_error')
        fn = instance(fn_type)
        self._set_own_member(fn, 'code', cv)
        self._set_own_member(fn, 'params', params)
        self._set_own_member(fn, 'defaults', defaults)
        self._set_own_member(fn, 'types', types)
        self._set_own_member(fn, 'param_modes', modes)
        self._set_own_member(fn, 'param_addresses', addresses)
        self._set_own_member(fn, 'param_scope', param_scope)
        return fn

    # 参数项按普通表达式求值：结果应为地址，或 [地址, 类型, 默认值] 列表值。
    # 不根据 AST 种类做特殊分支。
    def _parse_param_value(self, value):
        if isinstance(value, instance) and self._is_current('list', value.type):
            items = self._list_to_py(value)
            if not items:
                raise runtime_error('无效的参数声明: []', type = 'arg_error')
            address = items[0]
            type_value = items[1] if len(items) >= 2 else None
            default_value = items[2] if len(items) >= 3 else None
        else:
            address = value
            type_value = None
            default_value = None
        if isinstance(address, bool) or not isinstance(address, int) or self.address_space.get(address) is None:
            raise runtime_error('参数必须是地址或 [地址, 类型, 默认值]', type = 'arg_error')
        return address, type_value, default_value

    # 类型标注在参数求值后已经是值，不再保留 AST。
    def _param_types_from_value(self, value):
        if value is None:
            return None
        if isinstance(value, matcher_value) or isinstance(value, type_object) or self._is_type(value):
            return [value]
        if isinstance(value, instance) and self._is_current('list', value.type):
            specs = []
            for item in self._list_to_py(value):
                if isinstance(item, matcher_value) or isinstance(item, type_object) or self._is_type(item):
                    specs.append(item)
                else:
                    raise runtime_error('类型标注必须是类型或匹配器', type = 'type_error')
            if not specs:
                raise runtime_error('类型标注不能为空', type = 'type_error')
            return specs
        raise runtime_error('类型标注必须是类型或匹配器', type = 'type_error')

    # 通过地址找回定义处作用域里的名字；无名空间用其声明名或合成名。
    def _find_param_name(self, address, env):
        cell = self.address_space.get(address)
        s = env
        while s is not None:
            for name, named_cell in s.names.items():
                if named_cell is cell:
                    return name
            s = s.parent
        return getattr(cell, 'decl_name', None) or '__param_' + str(address)

    def _extract_params(self, left, env):
        # 参数项按正常表达式求值，求值结果直接存入函数对象成员：
        #   地址               普通参数（地址来自 *name、*name: 类型 等声明表达式）
        #   [地址, 类型, 默认值] 带类型约束和默认值的参数
        params = []
        defaults = []
        types = []
        modes = []
        addresses = []
        for item_ast in left['list']['items']:
            value = self.eval_node(item_ast, env)
            address, type_value, default_value = self._parse_param_value(value)
            cell = self.address_space.get(address)
            params.append(self._find_param_name(address, env))
            modes.append('**' if cell.is_ref else '*')
            types.append(self._param_types_from_value(type_value))
            defaults.append(default_value)
            addresses.append(address)
        return params, defaults, types, modes, addresses

    # $$ 循环
    def _eval_loop(self, node, env):
        results = []
        while True:
            try:
                cond_value = self.eval_node(node['binary']['left'], env)
                cond_result = self._eval_condition_value(cond_value)
            except return_signal as rs:
                # 循环条件块中的 return 是条件返回值，不作为函数返回；
                # 多层跳出在此穿透，由外层函数/代码块承接
                if rs.depth > 1:
                    rs.depth -= 1
                    raise
                cond_result = rs.value
            if not self.truthy(cond_result):
                break
            body_value = self.eval_node(node['binary']['right'], env)
            try:
                if isinstance(body_value, code_value):
                    result = self.execute_code_value(body_value)
                else:
                    result = body_value
                results.append(result)
            except break_signal:
                break
            except contiune_signal:
                continue
        return self._build_list(results)

    def _eval_condition_value(self, value):
        if isinstance(value, instance):
            init = self._find_method(value, 'initialize')
            if init is not None:
                return self._call(init, [self.address_space.allocate(value)])
            return self._boolean(False)
        if isinstance(value, code_value):
            return self.execute_code_value(value)
        return value

    # 输出 <<（左操作数为 output 对象；兼容旧函数式）
    def _eval_output(self, node, env):
        right = self.eval_node(node['binary']['right'], env)
        left = self.eval_node(node['binary']['left'], env)
        if self._is_io_object(left):
            stream = self._read_member_string(left, 'target')
            handler = self._read_member_value(left, 'handler')
            mode = self._read_member_string(left, 'mode') or 'w'
            encoding = self._read_io_encoding(left)
            if encoding == '':
                self._write_binary_output(left, stream, mode, right)
                return self._get_none()
            char_list = self._get_string_value(right)
            list_cell = self.address_space.allocate(char_list)
            if self._is_none_value(handler):
                processed = char_list
            else:
                processed = self._call(handler, [list_cell])
            codes = self._list_to_py(processed)
            text = ''.join((chr(c) for c in codes))
            if stream == 'console':
                sys.stdout.write(text)
            else:
                handle = self._get_output_handle(left, stream, mode, encoding)
                handle.write(text)
                handle.flush()
            return self._get_none()
        char_list = self._get_string_value(right)
        list_cell = self.address_space.allocate(char_list)
        processed = self._call(left, [list_cell])
        codes = self._list_to_py(processed)
        sys.stdout.write(''.join((chr(c) for c in codes)))
        return self._get_none()

    # 读取 io 对象的编码名；成员缺失时按旧行为走 UTF-8
    def _read_io_encoding(self, obj):
        cell = self._find_member_cell(obj, 'encode')
        if cell is None or cell.value is None:
            return 'utf-8'
        return self._read_member_string(obj, 'encode')

    # 整数转 8 字节大端补码
    def _integer_to_bytes(self, value):
        if not isinstance(value, int) or isinstance(value, bool):
            raise runtime_error('二进制写入只接受 integer', type = 'type_error')
        if not -(1 << 63) <= value < 1 << 63:
            raise runtime_error('二进制写入的整数超出 8 字节范围: ' + str(value), type = 'value_error')
        return value.to_bytes(8, 'big', signed = True)

    # 8 字节大端补码转整数
    def _bytes_to_integer(self, data):
        if len(data) != 8:
            raise runtime_error('二进制读取需要 8 字节，实际读到 ' + str(len(data)) + ' 字节', type = 'io_error')
        return int.from_bytes(data, 'big', signed = True)

    # 取输出文件句柄；编码或模式变化时重新打开
    def _get_output_handle(self, obj, stream, mode, encoding):
        key = mode + '|' + encoding
        cell = obj.members.get('_handle')
        handle = cell.value if cell is not None else None
        key_cell = obj.members.get('_handle_key')
        current_key = key_cell.value if key_cell is not None else None
        if handle is not None and current_key == key:
            return handle
        if handle is not None:
            handle.close()
        try:
            if encoding == '':
                handle = open(stream, mode + 'b')
            else:
                handle = open(stream, mode, encoding = encoding)
        except LookupError:
            raise runtime_error('未知编码: ' + encoding, type = 'io_error')
        except OSError as e:
            raise runtime_error('无法打开输出文件: ' + stream + '（' + str(e) + '）', type = 'io_error')
        obj.members['_handle'] = self.address_space.allocate(handle)
        obj.members['_handle_key'] = self.address_space.allocate(key)
        return handle

    # 二进制写入：整数按 8 字节大端补码写入文件
    def _write_binary_output(self, obj, stream, mode, value):
        if stream == 'console':
            raise runtime_error('二进制模式仅支持文件目标', type = 'io_error')
        data = self._integer_to_bytes(value)
        handle = self._get_output_handle(obj, stream, mode, '')
        try:
            handle.write(data)
            handle.flush()
        except OSError as e:
            raise runtime_error('无法写入文件: ' + stream + '（' + str(e) + '）', type = 'io_error')

    # 输入 >>（左操作数为 input 对象；兼容旧函数式）
    def _eval_input(self, node, env):
        left = self.eval_node(node['binary']['left'], env)
        target = self._assign_target(node['binary']['right'], env)
        if self._is_io_object(left):
            stream = self._read_member_string(left, 'target')
            handler = self._read_member_value(left, 'handler')
            encoding = self._read_io_encoding(left)
            if encoding == '':
                result = self._read_binary_input(left, stream)
                self.address_space.write(target, result)
                return result
            if stream == 'console':
                line = sys.stdin.readline()
                if line.endswith('\n'):
                    line = line[:-1]
                if line.endswith('\r'):
                    line = line[:-1]
                text = self._build_string_from_py(line)
            else:
                try:
                    with open(stream, 'r', encoding = encoding) as f:
                        content = f.read()
                except LookupError:
                    raise runtime_error('未知编码: ' + encoding, type = 'io_error')
                except OSError as e:
                    raise runtime_error('无法读取输入文件: ' + stream + '（' + str(e) + '）', type = 'io_error')
                text = self._build_string_from_py(content)
            char_list = self._get_string_value(text)
            list_cell = self.address_space.allocate(char_list)
            if self._is_none_value(handler):
                processed = char_list
            else:
                processed = self._call(handler, [list_cell])
            codes = self._list_to_py(processed)
            result_text = self._build_string_from_py(''.join((chr(c) for c in codes)))
            self.address_space.write(target, result_text)
            return result_text
        line = sys.stdin.readline()
        if line.endswith('\n'):
            line = line[:-1]
        if line.endswith('\r'):
            line = line[:-1]
        text = self._build_string_from_py(line)
        handler = left
        text_cell = self.address_space.allocate(text)
        processed = self._call(handler, [text_cell])
        self.address_space.write(target, processed)
        return processed

    # 二进制读取：从文件读 8 字节并还原为整数
    def _read_binary_input(self, obj, stream):
        if stream == 'console':
            raise runtime_error('二进制模式仅支持文件目标', type = 'io_error')
        cell = obj.members.get('_input_handle')
        handle = cell.value if cell is not None else None
        if handle is None:
            try:
                handle = open(stream, 'rb')
            except OSError as e:
                raise runtime_error('无法读取输入文件: ' + stream + '（' + str(e) + '）', type = 'io_error')
            obj.members['_input_handle'] = self.address_space.allocate(handle)
        try:
            data = handle.read(8)
        except OSError as e:
            raise runtime_error('无法读取文件: ' + stream + '（' + str(e) + '）', type = 'io_error')
        return self._bytes_to_integer(data)

    # 判断值是否为 io 类型的实例
    def _is_io_object(self, obj):
        typ = self._io_type
        if typ is None or not isinstance(obj, instance):
            return False
        return obj.type is typ

    # 读取实例成员值（cell.value）
    def _read_member_value(self, obj, name):
        cell = self._find_member_cell(obj, name)
        if cell is None:
            raise runtime_error('成员不存在: ' + name, type = 'attribute_error')
        return cell.value

    # 读取实例字符串成员值（如 stream / mode），返回 Python 字符串
    def _read_member_string(self, obj, name):
        value = self._read_member_value(obj, name)
        if value is None:
            return None
        char_list = self._get_string_value(value)
        codes = self._list_to_py(char_list)
        return ''.join((chr(c) for c in codes))

    # 判断值是否为 none
    def _is_none_value(self, value):
        if not isinstance(value, instance):
            return False
        none_type = self._resolve_global('none_type')
        return none_type is not None and value.type is none_type

    def _get_string_value(self, obj):
        if isinstance(obj, int):
            if not 0 <= obj <= 0x10FFFF:
                raise runtime_error('无效的字符码: ' + str(obj), type = 'value_error')
            return self._build_list([obj])
        method = self._find_method(obj, 'string')
        if method is None:
            raise runtime_error('缺少 string 特殊成员', type = 'type_error')
        return self._call(method, [self.address_space.allocate(obj)])

    def _list_to_py(self, obj):
        if not isinstance(obj, instance):
            raise runtime_error('输出结果必须是字符链表', type = 'type_error')

        # 新 list：data 为连续空间首地址，size 为有效元素数，O(1) 逐槽读取。
        data_cell = obj.members.get('data')
        size_cell = obj.members.get('size')
        if data_cell is not None and size_cell is not None and (obj.members.get('capacity') is not None):
            start = data_cell.value
            if isinstance(start, instance):
                ac = start.members.get('address_string')
                start = ac.value if ac is not None else None
            count = size_cell.value if isinstance(size_cell.value, int) else 0
            result = []
            for i in range(count):
                cell = self.address_space.get(start + i) if isinstance(start, int) else None
                result.append(cell.value if cell is not None else self._get_none())
            return result

        # 旧链表：standard/container 模块中的 linked_list 仍保留此结构。
        node = None
        head_cell = obj.members.get('head')
        if head_cell is not None:
            node = head_cell.value
        else:
            data_cell = obj.members.get('data')
            if data_cell is not None and isinstance(data_cell.value, instance):
                if data_cell.value.members.get('capacity') is not None:
                    return self._list_to_py(data_cell.value)
                inner = data_cell.value.members.get('head')
                if inner is not None:
                    node = inner.value
        result = []
        none = self._get_none()
        while node is not None and node is not none:
            value_cell = node.members.get('value')
            if value_cell is None:
                break
            result.append(value_cell.value)
            next_cell = node.members.get('next')
            node = next_cell.value if next_cell is not None else none
        return result

    # 值的显示转换：优先 string 特殊成员，缺失时结构化转储
    def _display_string(self, obj) -> str:
        return self._display_string_indented(obj, '', set())

    def _display_string_indented(self, obj, pad, seen):
        if obj is None:
            return '<none>'
        if isinstance(obj, bool):
            return 'true' if obj else 'false'
        if isinstance(obj, int):
            return str(obj)
        if isinstance(obj, str):
            return obj
        if isinstance(obj, (instance, type_object)):
            # 类型对象（type_type 实例）与函数不是普通数据实例：
            # 它们没有面向实例数据的 string/hash 特殊成员语义，
            # 若沿用实例特殊成员查找会崩（dictionary.hash 读 bucket_count）、
            # 错显（list.string 返回 self 被 dump 成 []）或显示成 hash 值（函数 hash 恒 0）。
            if isinstance(obj, type_object) or self._is_type(obj):
                return self._display_type_object(obj)
            if isinstance(obj, instance) and self._is_current('function_type', obj.type):
                return '<function>'
            try:
                char_list = self._get_string_value(obj)
                if char_list is obj:
                    oid = id(obj)
                    if oid in seen:
                        return '<循环引用>'
                    seen.add(oid)
                    try:
                        elements = self._list_to_py(char_list)
                        return '[' + ', '.join(
                            (self._display_string_indented(e, pad, seen) for e in elements)
                        ) + ']'
                    finally:
                        seen.discard(oid)
                codes = self._list_to_py(char_list)
                return ''.join((chr(c) for c in codes))
            except Exception:
                hash_method = self._find_method(obj, 'hash')
                if hash_method is not None:
                    result = self._call(
                        hash_method,
                        [self.address_space.allocate(obj)]
                    )
                    if isinstance(result, int):
                        return str(result)
                    return self._display_string_indented(result, pad, seen)
                return self._dump_object(obj, pad, seen)
        if isinstance(obj, code_value):
            return '<code>'
        if isinstance(obj, builtin_function):
            return '<builtin ' + obj.name + '>'
        if isinstance(obj, python_function):
            return '<python_function ' + obj.name + '>'
        return repr(obj)

    # 类型对象（type_type 实例 / Python type_object）的专用显示：
    # 只给 `<type 名称: 地址>`，不展开其上挂载的成员（实例级 string/hash 等
    # 特殊方法属于该类型的实例语义，不应作用于类型对象本身）。
    def _display_type_object(self, obj):
        label = self._type_label(obj)
        addr = self._find_cell_address(obj)
        if addr == '<addr>':
            return '<%s>' % label
        return '<%s: %s>' % (label, addr)

    def _dump_object(self, obj, pad, seen):
        oid = id(obj)
        if oid in seen:
            return '<循环引用>'
        seen.add(oid)
        try:
            type_name = self._type_label(obj)
            addr = self._find_cell_address(obj)
            head = type_name if addr == '<addr>' else '%s: %s' % (type_name, addr)
            parts = []
            visible = getattr(obj, 'public_names', None)
            for name, cell in obj.members.items():
                if cell is None or name in _dump_skip:
                    continue
                if visible is not None and name not in visible:
                    continue
                value = cell.value
                text = self._display_string_indented(value, pad, seen)
                parts.append('%s = %s' % (name, text))
            if parts:
                return '<%s, %s>' % (head, ', '.join(parts))
            return '<%s>' % head
        finally:
            seen.discard(oid)

    def _type_label(self, obj):
        if isinstance(obj, type_object):
            return 'type ' + obj.name if obj.name else 'type'
        if isinstance(obj, instance):
            if self._is_type(obj):
                gname = self._global_name_of(obj)
                return 'type ' + gname if gname else 'type'
            return self._name_of_type(obj.type)
        return type(obj).__name__

    def _name_of_type(self, typ):
        name = getattr(typ, 'name', None)
        if name:
            return name
        return self._global_name_of(typ) or 'instance'

    def _global_name_of(self, value):
        for gname, gcell in self.global_scope.names.items():
            if gcell.value is value:
                return gname
        return None

    def _find_cell_address(self, obj):
        for cell in self.address_space.cells.values():
            if cell.value is obj:
                return cell.address
        return '<addr>'

    # 字符串实例 → Python 字符串
    def _string_to_py(self, obj):
        char_list = self._get_string_value(obj)
        codes = self._list_to_py(char_list)
        return ''.join((chr(c) for c in codes))

    # number 实例 → Python float
    def _number_to_py(self, obj):
        front_cell = obj.members.get('front')
        back_cell = obj.members.get('back')
        digits_cell = obj.members.get('back_digits')
        if front_cell is None or back_cell is None or digits_cell is None:
            raise runtime_error('number 实例结构不完整', type = 'type_error')
        front = front_cell.value
        back = back_cell.value
        digits = digits_cell.value
        sign = -1 if front < 0 else 1

        from decimal import Decimal

        value = Decimal(abs(front)) + (Decimal(back) / Decimal(10) ** digits if digits else 0)
        return float(value) * sign

    # Python 对象（JSON 解析结果）→ TSuc 值
    def _py_to_value(self, obj):
        if obj is None:
            return self._get_none()
        if isinstance(obj, bool):
            return self._boolean(obj)
        if isinstance(obj, int):
            return obj
        if isinstance(obj, float):
            return self._make_number_from_float(obj)
        if isinstance(obj, str):
            return self._build_string_from_py(obj)
        if isinstance(obj, list):
            return self._build_list([self._py_to_value(e) for e in obj])
        if isinstance(obj, dict):
            return self._make_dictionary_from_py(obj)
        raise runtime_error('网关返回了无法转换的值: ' + type(obj).__name__, type = 'type_error')

    # Python float → number 实例（front/back/back_digits 结构，与 number 字面量一致）
    def _make_number_from_float(self, value):
        if value != value or value in (float('inf'), float('-inf')):
            raise runtime_error('网关返回了非有限数值', type = 'value_error')

        from decimal import Decimal

        text = format(Decimal(repr(value)), 'f')
        neg = text.startswith('-')
        if neg:
            text = text[1:]
        if '.' in text:
            int_part, frac_part = text.split('.', 1)
        else:
            int_part, frac_part = text, ''
        front = int(int_part) if int_part else 0
        back = int(frac_part) if frac_part else 0
        back_digits = len(frac_part)
        if neg:
            front = -front
        number_type = self._resolve_global('number')
        obj = instance(number_type) if number_type is not None else instance(self._core_placeholders['number'])
        self._set_own_member(obj, 'front', front)
        self._set_own_member(obj, 'back', back)
        self._set_own_member(obj, 'back_digits', back_digits)
        return obj

    # Python dict → dictionary 实例（键经 _dictionary_set_key 转为 TSuc 字符串）
    def _make_dictionary_from_py(self, obj):
        dict_type = self._resolve_global('dictionary')
        if dict_type is None:
            raise runtime_error('dictionary 类型未就绪', type = 'type_error')
        d = self.construct(dict_type, [])
        for key, value in obj.items():
            self._dictionary_set_key(d, key, self._py_to_value(value))
        return d

    # in 运算符
    def _eval_in(self, node, env):
        left = self.eval_node(node['binary']['left'], env)
        right = self.eval_node(node['binary']['right'], env)
        if not isinstance(right, instance):
            raise runtime_error('in 的右侧必须是实例', type = 'type_error')

        # 特殊成员 include：类型链上定义 include 时以其调用结果作为 in 判定
        include_method = self._find_method(right, 'include')
        if include_method is not None:
            result = self._call(
                include_method,
                [
                    self.address_space.allocate(right),
                    self.address_space.allocate(left)
                ]
            )
            return self._boolean(self.truthy(result))
        index_method = self._find_method(right, 'index')
        if index_method is None:
            raise runtime_error('in 要求右侧类型注册 index 特殊成员', type = 'type_error')
        size_cell = right.members.get('size')
        size = size_cell.value if size_cell is not None else None
        if size is None:
            size_method = self._find_method(right, 'size')
            if size_method is not None:
                size = self._call(size_method, [self.address_space.allocate(right)])
        i = 0
        while True:
            if size is not None and isinstance(size, int) and (i >= size):
                return self._boolean(False)
            try:
                element = self._call(
                    index_method,
                    [
                        self.address_space.allocate(right),
                        self.address_space.allocate(i)
                    ]
                )
            except runtime_error:
                return self._boolean(False)
            if self.truthy(self._compare('==', left, element)):
                return self._boolean(True)
            i += 1

    # 尝试结构
    def eval_try(self, node, env):
        try:
            result = self._eval_branch(node['try']['left'], env)
        except (throw_signal, runtime_error) as e:
            if isinstance(e, throw_signal):
                error_value = e.value
            else:
                error_value = self._build_error_value(e.message, e.type)
            self._bind_error_arg(node['try']['error_arg'], error_value, env)
            return self._eval_branch(node['try']['catch_block'], env)
        except KeyboardInterrupt:
            # Ctrl+C 转成可捕获的键盘中断错误：catch 块可做清理后继续或重新抛出，
            # 外层没有 | 时仍按原样冒泡到顶层，由入口打印「已中断」
            error_value = self._build_error_value('键盘中断（Ctrl+C）', 'keyboard_interrupt')
            self._bind_error_arg(node['try']['error_arg'], error_value, env)
            return self._eval_branch(node['try']['catch_block'], env)
        else_block = node['try']['else_block']
        if else_block is not None:
            return self._eval_branch(else_block, env)
        return result

    # 运行时错误 → 引导库错误实例：error_type 有对应子类型时按子类型构造，
    # catch 块因此能用 type_of(e) 区分错误类别；无对应类型时退回 error
    def _build_error_value(self, message, error_type = None):
        err_type = None
        if error_type:
            err_type = self._resolve_global(error_type)
        if err_type is None:
            err_type = self._resolve_global('error')
        if err_type is not None:
            try:
                return self.construct(err_type, [self._build_string_from_py(message)])
            except Exception:
                warning(['error 类型构造失败，已回退为字符串'])
        return self._build_string_from_py(message)

    # 顶层未捕获的 <- 抛出值：转成带类型的运行时错误，让错误提示能显示类型与内容
    def _thrown_to_runtime_error(self, value):
        kind = None
        message = None
        if isinstance(value, instance):
            kind = self._type_name(value.type)
            if kind not in _error_type_names:
                kind = None
            cell = self._find_member_cell(value, 'what')
            if cell is not None:
                value = cell.value
        if isinstance(value, instance) and self._is_current('string', value.type):
            message = self._string_to_py(value)
        elif isinstance(value, str):
            message = value
        if not message:
            message = kind or '未捕获的抛出值'
        return runtime_error(message, type = kind)

    def _bind_error_arg(self, error_arg, value, env):
        node = error_arg
        if next(iter(node)) == 'unary':
            node = node['unary']['operand']
        if next(iter(node)) != 'name':
            raise runtime_error('try 的错误参数必须是名字', type = 'type_error')
        cell = self._resolve_or_declare(node['name']['value'], env)
        self.address_space.write(cell, value)

    # 下标 / 调用
    def eval_subscript(self, node, env):
        obj = self.eval_node(node['subscript']['left'], env)
        idx = self.eval_node(node['subscript']['right'], env)
        if not isinstance(obj, instance):
            raise runtime_error('类型不支持下标操作', type = 'index_error')
        slot = self._list_slot_cell(obj, idx)
        if slot is not None:
            return slot.value
        index_method = self._find_method(obj, 'index')
        if index_method is not None:
            receiver = self.address_space.allocate(obj)
            idx_cell = self.address_space.allocate(idx)
            result = self._call(index_method, [receiver, idx_cell])
            if isinstance(result, instance):
                value_cell = result.members.get('value')
                if value_cell is not None:
                    return value_cell.value
            return result
        init = self._find_method(obj, 'initialize')
        if init is not None:
            return self.construct(obj.type, [idx])
        raise runtime_error('类型不支持下标操作', type = 'index_error')

    # 实参 cell 构建：普通实参求值后分配新 cell；
    # **name / **obj.x 引用实参求值得到地址整数，还原为原 cell（引用传递载体）
    def _eval_arg_cell(self, a, env):
        if next(iter(a)) == 'unary' and a['unary']['operator'] == '**':
            addr = self.eval_node(a, env)
            if isinstance(addr, int):
                cell = self.address_space.get(addr)
                if cell is not None:
                    # **name 求值得到的是存原地址的新 cell，继续解一层取原 cell
                    inner = cell.value
                    if isinstance(inner, int):
                        inner_cell = self.address_space.get(inner)
                        if inner_cell is not None:
                            return inner_cell
                    return cell
            return self.address_space.allocate(addr)
        return self.address_space.allocate(self.eval_node(a, env))

    def eval_function(self, node, env):
        name_node = node['function']['name']
        arg_asts = node['function']['arg']
        if next(iter(name_node)) == 'name' and name_node['name']['value'] == 'help':
            if len(arg_asts) != 1 or next(iter(arg_asts[0])) != 'name':
                raise runtime_error('help 的参数必须是标识符', type = 'type_error')
            target = arg_asts[0]['name']['value']
            content = self.annotations.get(target)
            if content is None:
                return self._get_none()
            return self._build_string_from_py(content)

        # 实参 cell：普通实参求值后分配新 cell（值传递的载体）；
        # **name / **obj.x 引用实参求值得到原 cell 的地址，还原为原 cell 直传，
        # 供 ** 形参引用传递使用（直接改原对象）。
        arg_cells = [self._eval_arg_cell(a, env) for a in arg_asts]
        if next(iter(name_node)) == 'member':
            receiver = self.eval_node(name_node['member']['left'], env)
            member_name = name_node['member']['right']['name']['value']
            callable_obj = self._get_member(receiver, member_name)

            # python_function 一律不注入 receiver（无论接收者是否为 library 类型），
            # 使 python_api.demo.fn(a, b) 与 f = python_api.demo.fn; f(a, b) 语义一致。
            if isinstance(callable_obj, python_function):
                return self._call(
                    callable_obj,
                    arg_cells,
                    frame_label = self._frame_label_from_call(name_node)
                )
            lib_type = self._resolve_global('library')
            if lib_type is not None and receiver.type is lib_type:
                return self._call(
                    callable_obj,
                    arg_cells,
                    frame_label = self._frame_label_from_call(name_node)
                )
            receiver_cell = self.address_space.allocate(receiver)
            return self._call(
                callable_obj,
                [receiver_cell] + arg_cells,
                frame_label = self._frame_label_from_call(name_node)
            )
        callable_obj = self.eval_node(name_node, env)
        return self._call(
            callable_obj,
            arg_cells,
            frame_label = self._frame_label_from_call(name_node)
        )
