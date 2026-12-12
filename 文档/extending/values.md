# 运行时值模型

<!-- 实现对照说明 -->
> **实现对照（请先看这里）**：仓库中**没有 `tanex` 包**，也没有
> `TanexInterpreter`、`TSValue`、`make_integer`、`AddressSpace`、
> `TSError` 之类的类或工厂函数。真实模块名是 `compile.main`、
> `runtime.interpreter`、`runtime.values`、`runtime.environment`、
> `runtime.main`、`errors`、`cli_args`，类名一律小写
> （`interpreter`、`type_object`、`instance`、`code_value`、
> `address_space`、`scope`、`storage_cell`、`tanex_script_error`）。
>
> `interpreter` 没有 `run_source()` / `run_ast()` / `repl()` 方法；
> REPL 入口是 `runtime.repl.repl_entry()`，由 `python main.py -s` 调用。
> `interpreter` 也没有 `run_compiled_entry`（该函数在 `runtime.main`）。
> `make_integer` / `make_string` / `make_number` / `make_boolean` / `make_list`
> 等工厂函数同样不存在：整数、字符串、布尔、列表直接用 Python 原生值，
> 精确十进制没有 Python 侧工厂。文中残留的 `run_source(...)`、
> `make_number(front, back, scale)` 等是历史伪代码，**请勿直接运行**；
> 正确做法是先 `compile_source(...)` 再 `run_compiled_entry(...)`。
> 使用前需把 `核心/` 加入 `sys.path`。完整签名见
> [Python API 参考](文档_第4部分_Python_API参考.md)。

> Tanex Script 运行时值的 Python 侧表示，供嵌入、扩展、工具开发使用。

---

## 1. 嵌入视角下的值表示

在 Python 嵌入 / 扩展 / 工具开发中，Tanex Script 的值按如下方式映射到 Python 对象：

| Tanex 概念 | Python 侧真实表示 |
|------------|-------------------|
| 整数（`integer`） | Python `int`（任意精度，无封装类） |
| 字符串（`string`） | Python `str` |
| 布尔（`boolean`） | Python `bool` |
| 列表（`list`） | Python `list` |
| 空值（`none`） | Python `None` |
| `nan` / `infinite` | 语言内置特殊值，对应 `nan_type` / `infinite_type` 类型对象（以 `instance` 或哨兵表示，无独立 Python 类） |
| 用户对象 / 实例 | `runtime.values.instance`（字段 `.type` 为 `type_object`，`.members` 为成员字典） |
| 类型 | `runtime.values.type_object` |
| 用户函数 | `runtime.values.code_value` |
| 内建函数 | `runtime.values.builtin_function(fn, name)` |
| Python 可调用（包装后供脚本调用） | `runtime.values.python_function(py_callable, name)` |
| 惰性模块占位 | `runtime.values.python_lazy_module(dotted)` |

> 没有 `instance` 抽象基类，也没有 `ts_type` / `ts_repr` / `ts_equal` / `truthy` 之类的协议方法。解释器直接对 Python 原生值做运算，对用户对象则按 `instance.type` 与成员字典派发。不要照搬旧文档里的 `class instance(ABC)`、`def ts_type(self)` 等伪代码。

## 2. 存储模型：地址空间与作用域

值并非直接塞进变量，而是先分配到地址空间中的一个存储单元，作用域把名字绑定到该单元。

- `runtime.environment.storage_cell`：一个存储单元，字段有 `address`（整数地址）、`value`、`is_const`、`is_ref`、`initialized`、`decl_kind`；定类声明再挂 `decl_types`（类型对象列表，`None` 表示不限类型）、`decl_type_names`（类型名列表，供报错展示）、`decl_name`（声明所用标识符）。
- `runtime.environment.address_space`：管理 `cells: dict[int, storage_cell]`。常用方法：
  - `allocate(value=None) -> storage_cell`：分配一个新单元并返回它；
  - `write(cell, value)`：写入值（常量已初始化后写入会抛 `RuntimeError`）；
  - `get(addr)` / `deallocate(addr)` / `mark_const(cell)`。
- `runtime.environment.scope`：名字 → `storage_cell` 的绑定层，支持 `parent` 链式查找（`declare` / `find` / `resolve`）。

> 文档里出现的 `address`（作为值的子类、`addr: int`）对应的是这里 `storage_cell` 的整数字段，而不是一个 `instance` 子类；`AddressSpace`（大写）这个类名不存在，真实类名是小写 `address_space`。

## 3. 错误表示

- `errors.tanex_script_error`：所有错误的基类（带 `message` / `file` / `line` / `col` / `code` 字段）。
- `runtime.values.runtime_error(tanex_script_error)`：运行时错误，带有调用链回溯 `trace`。
- 语法 / 词法 / 导入等错误也都以 `tanex_script_error`（或其子类在需要时）表示，**没有 `tanex_script_error` / `tanex_script_error` / `runtime_error` / `runtime_error` / `runtime_error` 这些子类**；不要 import 或继承它们。

## 4. 把 Python 函数暴露给脚本

不要使用虚构的 `python_function(...)`。真实做法是直接用 `python_function` 包装一个 Python 可调用对象：

```python
from runtime.values import python_function, builtin_function

# 包装任意 Python callable（普通函数 / bound method / 类）
wrapped = python_function(my_python_func, name = 'my_python_func')

# 内建函数（由解释器在初始化时注册）
bf = builtin_function(self._builtin_import, 'import')
```

## 5. 从嵌入代码返回 Tanex 值

直接返回对应的 Python 原生值即可：整数返回 `int`、字符串返回 `str`、布尔返回 `bool`、列表返回 `list`、空值返回 `None`；需要对象 / 函数 / 类型时返回 `instance` / `code_value` / `type_object` 等真实对象。没有 `make_integer` / `make_string` / `make_number` / `make_boolean` / `make_list` 之类的工厂函数。

---

## 相关链接

- [解释器嵌入](embedding.md) — 使用值模型进行嵌入开发
- [核心执行器](interpreter.md) — 值在执行中的流转
- [地址空间与作用域](environment.md) — 值的存储与查找
- [语言参考：类型系统](../reference/types.md) — 语言层面类型规范
- [语言参考：表达式](../reference/expressions.md) — 值的求值语义
