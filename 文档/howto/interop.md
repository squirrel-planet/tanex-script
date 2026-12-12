# 互操作指南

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

> Tanex Script 与 Python、C、外部库的互操作。

---

## 1. Python 嵌入 Tanex Script

### 1.1 基础嵌入

```python
import sys
sys.path.insert(0, '核心')
from runtime.interpreter import interpreter
from compile.main import compile_source

# 解释器无参构造；随后初始化核心并加载引导库
interp = interpreter()
interp.init_core()
interp.load_bootstrap()

# 运行源码（先编译再 run_compiled）
result, returned = interp.run_compiled(compile_source('''
    import "standard" = *std;
    standard_output << "Hello from embedded!\n";
''', '<string>'), '<string>')

# 运行 .tscc / .tsuc 文件（run_file 是真实方法）
result, returned = interp.run_file("build/app.tscc")
```

> 没有 `interpreter(recursion_limit=..., stack_size=..., bootstrap_path=...)` 这类构造参数；也没有 `run_source` / `run_ast`。编译用 `compile.main.compile_source`，执行用 `interpreter.run_compiled` / `run_file`。

### 1.2 注入全局常量

```python
# 解释器没有 builtin_constants={...} 构造参数；用内部机制注入只读常量
cell = interp.address_space.allocate('{"debug": true}')
interp.global_scope.declare("app_config", cell)
interp.address_space.mark_const(cell)

interp.run_compiled(compile_source('''
    std.print_line("Endpoint: " + api_endpoint);
    std.print_line("Retries: " + max_retries.string());
''', '<string>'), '<string>')
```

### 1.3 注册自定义函数

```python
from runtime.values import python_function

def py_add(a, b):
    """Tanex 原语以 Python 原生值传入（int/str/bool/list）"""
    return a + b

cell = interp.address_space.allocate(python_function(py_add, name = 'py_add'))
interp.global_scope.declare("py_add", cell)
interp.address_space.mark_const(cell)

interp.run_compiled(compile_source('''
    * result = py_add(10, 20);
    std.print_line("Python add: " + result.string());  # => 30
''', '<string>'), '<string>')
```

> 没有 `from runtime.values import integer`（`integer` 不是可导入的类），也没有 `interpreter(custom_functions={...})` 构造参数；Python 侧收到的是原生值，直接返回原生值即可。

### 1.4 注册自定义类型与特殊成员

```python
from runtime.values import type_object, python_function

MyType = type_object("MyType")
MyType.members["initialize"] = python_function(
    lambda self_val, value: setattr(self_val, 'value', value),
    name = 'MyType.initialize')

def my_addition(self_val, other_val):
    return self_val.members["value"] + other_val.members["value"]

MyType.members["addition"] = python_function(my_addition, name = 'MyType.addition')

cell = interp.address_space.allocate(MyType)
interp.global_scope.declare("MyType", cell)
interp.address_space.mark_const(cell)

interp.run_compiled(compile_source('''
    * a = MyType{5};
    * b = MyType{3};
    std.print_line((a + b).string());  # => 8
''', '<string>'), '<string>')
```

> 没有 `interpreter(custom_types=..., custom_special_members=...)` 构造参数；类型对象通过 `global_scope` + `address_space` 注入。

### 1.5 捕获解释器错误

```python
from errors import tanex_script_error, runtime_error

try:
    interp.run_compiled(compile_source(user_code, '<string>'), '<string>')
except tanex_script_error as e:
    print(f"编译错误 [{e.line}:{e.col}]: {e.message}")
except runtime_error as e:
    print(f"运行时错误: {e.message}")
```

> `runtime_error` 位于 `runtime.values`，`tanex_script_error` 位于 `errors`；错误对象**没有** `diagnostics` / `pos` 属性，使用 `message` / `file` / `line` / `col` / `code`。

---

## 2. 编译器 API 使用

### 2.1 编译源码

真实公开函数只有 `compile.main.compile_source(source, file_path, exit_on_error=True, output_mode='standard') -> str` 与 `compile_folder(folder_path, output_mode)`：

```python
from compile.main import compile_source

# 一体化编译，返回编译产物字符串
compiled = compile_source(source, "app.tsuc")

# 编译后运行
from runtime.interpreter import interpreter
interp = interpreter()
interp.init_core(); interp.load_bootstrap()
interp.run_compiled(compiled, "app.tsuc")
```

> `tokenize` / `parse` / `compile` / `compile_file` / `collect_imports` **不是 `compile.main` 的公开函数**，不要直接调用（词法/语法错误统一以 `tanex_script_error` 抛出，不是 `compile.tanex_script_error`）。

### 2.2 诊断信息

```python
from compile.main import compile_source
from errors import tanex_script_error

try:
    compiled = compile_source(source, "app.tsuc")
except tanex_script_error as e:
    print(f"{e.code} [{e.line}:{e.col}]: {e.message}")
    print(f"  {e.file}")
```

---

## 3. 运行时值模型操作

### 3.1 值构造

**没有** `make_integer` / `make_string` / `make_number` / `make_boolean` / `make_list` 等工厂函数，直接返回 Python 原生值：

```python
i = 42          # Tanex integer
s = "hello"     # Tanex string
b = True        # Tanex boolean
lst = [1, 2]    # Tanex list（原生 Python list）
none_val = None # Tanex none
```

### 3.2 真值判定与类型查询

`truthy` 是 `interpreter` 的**实例方法**，不是模块级函数；Python 侧没有 `type_of` 函数：

```python
interp = interpreter()
interp.truthy(0)      # False
interp.truthy(1)      # True
interp.truthy("")     # False（空串）
interp.truthy("hi")   # True
```

### 3.3 地址空间与作用域操作

```python
from runtime.environment import address_space, scope

addr_space = address_space()
cell = addr_space.allocate(42)        # allocate(value) -> storage_cell
addr_space.write(cell, 42)
val = addr_space.get(cell.address).value   # 读取：get(addr).value（没有 read 方法）
addr_space.mark_const(cell)             # mark_const(cell)，不是 mark_const(addr)

global_scope = scope()
global_scope.declare("x", cell)        # declare(name, cell)
found = global_scope.resolve("x")       # resolve(name) -> cell 或 None（没有 resolve）

child_scope = scope(parent = global_scope)
child_scope.declare("y", addr_space.allocate())
```

> 名字绑定的是 `storage_cell`；`scope` 没有 `parent=` 关键字参数构造（用 `scope()` 后设置 `.parent`），也没有 `resolve`。

---

## 4. C/C++ 扩展 (计划中)

> 未来版本将提供 C API，类似 [Python C API](https://docs.python.org/zh-cn/3.16/c-api/index.html)。计划接口（名称待定）包括：创建解释器、运行源码、注册函数、注册类型、错误处理、清理。

---

## 5. 外部库调用 (FFI, 计划中)

### 计划方案

```tanexscript
# 声明外部函数 #;
*** extern "c" malloc = [*size] => { /* C 调用 */ };
*** extern "c" free = [*ptr] => { /* C 调用 */ };

# 调用 #;
* ptr = malloc(1024);
# 使用 ptr... #;
free(ptr);
```

### 安全考虑

- 内存安全：FFI 操作绕过 Tanex 内存管理
- 类型安全：需手动保证参数类型匹配
- 建议：优先用 Python 扩展实现复杂逻辑，再通过 Python API 调用

---

## 6. 进程间通信

### 6.1 标准输入输出

```tanexscript
# 子进程模式 #;
import "standard" = *std;

* line = "";
# 标准库未提供 standard_input；控制台输入请用 io{"console", none, "r"} 构造 #;

# 写入 stdout #;
standard_output << "Result: " + result.string() + "\n";
```

### 6.2 JSON-RPC (计划中)

```tanexscript
import "jsonrpc" = *rpc;

* server = rpc.server({port: 8080});
server.register("add", { *params => params[0] + params[1] });
server.start();
```

---

## 7. 最佳实践清单

| 场景 | 推荐方案 |
|------|----------|
| Python 业务逻辑 | Python API 注册函数/类型，Tanex 调用 |
| 高性能数值计算 | Python (NumPy) 或 C 扩展，通过 Python API 桥接 |
| 现有 C 库 | 编写 Python C 扩展封装，再通过 Python API 暴露 |
| 简单配置/脚本 | 纯 Tanex Script，无需互操作 |
| 微服务通信 | HTTP/JSON-RPC/gRPC，Tanex 作为客户端或服务端 |

---

## 相关链接

- [扩展与嵌入：Python API](../extending/) — 完整 API 参考
- [语言参考：模块系统](../reference/modules.md) — import 机制
- [语言参考：运行时内部](../reference/runtime_internals.md) — 解释器内部结构
- [专题指南：性能优化](../howto/performance.md) — 跨语言调用开销
- [标准库：json](../library/json.md) — 数据序列化交互
