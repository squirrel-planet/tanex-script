# 标准库注册机制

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

> 解释器启动时如何注册内置类型、函数、特殊成员。

---

## 1. 注册原语（真实机制）

注册内置内容只依赖三个原语，解释器内部与引导库都用它们：

- `python_function(py_callable, name=None)` —— 包装任意 Python 可调用对象，
  使其能被 Tanex 像函数一样调用（它是 `runtime.values.python_function` 类，
  **不是**返回 `code_value` 的函数）。
- `interp.address_space.allocate(value) -> storage_cell` —— 分配一个地址单元并写入值。
- `interp.global_scope.declare(name, cell)` + `interp.address_space.mark_const(cell)`
  —— 把单元登记为全局常量。

特殊成员（构造器、运算符重载等）则直接写入类型对象的 `members` 字典：
`type_obj.members[member_name] = python_function(py_callable, name=...)`。

> 下面各节的 `register_*` 都是**示意伪代码**，用于说明注册模式；
> 真实的启动流程由 `interpreter.init_core()`（建核心类型、注册内置）
> 与 `interpreter.load_bootstrap()`（执行 `bootstrap.tscc`、填充特殊成员、
> 定义控制流函数）完成，没有公开的 `register_builtin_type` /
> `register_special_member` 这类辅助函数。

---

## 2. 内置类型注册（示意）

```python
# 示意：把一个类型对象登记为全局常量
def register_builtin_type(interp, name, type_obj):
    cell = interp.address_space.allocate(type_obj)   # allocate 直接接收值
    interp.global_scope.declare(name, cell)
    interp.address_space.mark_const(cell)

# 等效于引导库初始化时对每个核心类型调用一次
register_builtin_type(interp, "integer", integer_type_obj)
register_builtin_type(interp, "number",  number_type_obj)
register_builtin_type(interp, "string",  string_type_obj)
register_builtin_type(interp, "boolean", boolean_type_obj)
register_builtin_type(interp, "none_type", none_type_obj)
register_builtin_type(interp, "nan_type", nan_type_obj)
register_builtin_type(interp, "infinite_type", infinite_type_obj)
register_builtin_type(interp, "list", list_type_obj)
register_builtin_type(interp, "code", code_type_obj)
register_builtin_type(interp, "address", address_type_obj)
register_builtin_type(interp, "error", error_type_obj)
register_builtin_type(interp, "warning", warning_type_obj)
register_builtin_type(interp, "library", library_type_obj)
```

---

## 3. 内置函数注册（示意）

```python
# 示意：把 Python 函数包装为 python_function 并登记为全局常量
def register_builtin_function(interp, name, py_callable):
    wrapped = python_function(py_callable, name = name)   # 类，非函数
    cell = interp.address_space.allocate(wrapped)
    interp.global_scope.declare(name, cell)
    interp.address_space.mark_const(cell)

# 标准库函数注册示例（真实由引导库完成）
register_builtin_function(interp, "print", py_print)
register_builtin_function(interp, "read_line", py_read_line)
register_builtin_function(interp, "time_now", py_time_now)
```

### Python 函数签名约定

```python
def py_print(*args):
    """Python 实现的 print，参数为运行时值（instance / 原生值）"""
    for arg in args:
        print(arg, end = " ")
    print()
    return args[-1] if args else None   # 返回 Python 原生值即可

def py_factorial(n):
    """单参数函数；Tanex 的原语（整数）以 Python 原生 int 传入"""
    if n < 0:
        from errors import runtime_error
        raise runtime_error("factorial: argument cannot be negative")
    result = 1
    for i in range(2, n + 1):
        result *= i
    return result          # 返回 Python int，即 Tanex integer
```

---

## 4. 特殊成员注册（示意）

特殊成员就是类型对象 `members` 字典里名为运算符/构造器的可调用值：

```python
def register_special_member(type_obj, member_name, py_callable):
    type_obj.members[member_name] = python_function(py_callable, name = member_name)

# 引导库初始化时注册核心类型特殊成员（示意）
# Boolean 类型
register_special_member(boolean_type, "boolean",  py_boolean_truthy)
register_special_member(boolean_type, "addition", py_boolean_add)
# ... 7 个算术

# Number 类型
register_special_member(number_type, "addition", py_number_add)
register_special_member(number_type, "string",   py_number_str)

# String 类型
register_special_member(string_type, "string", py_string_str)
register_special_member(string_type, "index",   py_string_index)

# List 类型
register_special_member(list_type, "string",  py_list_str)
register_special_member(list_type, "index",   py_list_index)
register_special_member(list_type, "include", py_list_include)

# type_type 自身
register_special_member(type_type, "initialize", py_type_initialize)
```

### 特殊成员 Python 实现模板

特殊成员函数收到的参数即运行时值（原生值或 `instance`），返回运行时值即可：

```python
def py_boolean_truthy(self_val):
    """Boolean.boolean: 返回自身存储值"""
    return self_val.members.get("value")

def py_number_add(left, right):
    """Number.addition: 精确十进制加法（left/right 为运行时值）"""
    # 按真实值模型从 left/right 读取字段，对齐小数位后返回结果
    ...

def py_string_str(self_val):
    """String.string: 返回自身数据链表"""
    return self_val          # String 内部已持有 List 数据

def py_list_index(self_val, key):
    """List.index: 返回第 key 个元素"""
    return self_val.members["head"]   # 按真实链表结构访问
```

---

## 5. 标准库模块注册

标准库以 `.tscl`（已编译库）形式分发（如 `run/standard.tscl`），解释器启动时
通过 `import "standard"` 加载。没有 `register_standard_library` 这类 Python API——
库内容由 `load_bootstrap()` 加载的引导/标准库 `.tscc`/`.tscl` 决定。

```python
# 用户代码中
# import "standard" = *std;
# standard_output << "hello\n";
```

---

## 6. 真实启动顺序

```python
interp = interpreter()
interp.init_core()        # 建立地址空间/全局作用域，创建核心类型空壳并注册内置
interp.load_bootstrap()   # 执行 bootstrap.tscc：填充特殊成员、定义控制流函数、加载标准库
# 之后即可运行用户代码
```

内部按依赖顺序完成：核心类型空壳 → 注册内置类型/函数/常量 → 引导库执行（填充
特殊成员、定义 `if`/`for`/`while` 等控制流函数）→ 标准库模块路径就绪。这些步骤
封装在 `init_core` / `load_bootstrap` 中，没有对外暴露的 `register_core_*` 辅助函数。

---

## 相关链接

- [解释器嵌入](embedding.md) — 使用注册机制进行嵌入开发
- [核心执行器](interpreter.md) — 特殊成员调度
- [运行时值模型](values.md) — 值类型定义
- [语言参考：类型系统](../reference/types.md) — 特殊成员槽位完备表
- [引导库内部规范](../reference/runtime_internals.md#2-核心类型初始化规范) — 引导库初始化逻辑
