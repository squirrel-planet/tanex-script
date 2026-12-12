# 解释器嵌入指南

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

> 将 Tanex Script 解释器嵌入 Python 应用程序的完整指南。

---

## 1. 基础嵌入

### 1.1 创建解释器实例

解释器**无参**构造，随后显式初始化核心类型、加载引导库、注入运行时常量：

```python
import sys
sys.path.insert(0, '核心')
from runtime.interpreter import interpreter

interp = interpreter()        # 不接受 recursion_limit / stack_size 等配置项
interp.init_core()            # 初始化核心类型
interp.load_bootstrap()       # 加载引导库（bootstrap.tscc）
interp.inject_args()          # 注入 args / path / program_path 等运行时常量
```

> 没有 `interpreter(recursion_limit=..., bootstrap_path=..., lib_paths=..., custom_functions=...)` 这类构造参数。运行配置通过 `set_program_dir` / `set_program_args` 等方法设置。

### 1.2 运行源码

没有 `run_source()`；正确做法是先用 `compile.main.compile_source` 得到编译产物字符串，再用 `interp.run_compiled` 执行：

```python
from compile.main import compile_source

compiled = compile_source('''
    import "standard" = *std;
    standard_output << "Hello!\n";
''', '<string>')

result, returned = interp.run_compiled(compiled, '<string>')
# result: 程序顶层最后一条语句的值（或 $ 返回的值）
# returned: 是否由顶层 return / $ 返回（决定 result 是否作为退出码）
```

### 1.3 运行编译产物 / 文件

```python
# 直接运行 .tscc / .tsuc 文件
result, returned = interp.run_file("build/app.tscc")

# 先编译再运行（等价于上面的 run_compiled）
from compile.main import compile_source
compiled = compile_source(source, '<string>')
result, returned = interp.run_compiled(compiled, '<string>')
```

### 1.4 启动 REPL

`interpreter` 没有 `repl()` 方法。交互式 REPL 由 CLI 提供（`python main.py -s`），或在代码中调用 `runtime.repl.repl_entry()`：

```python
from runtime.repl import repl_entry
repl_entry()   # 阻塞，进入交互环境；Ctrl+D 打开菜单
```

---

## 2. 配置与依赖注入

### 2.1 注入全局常量（内部机制）

解释器没有公开的 `builtin_constants={...}` 构造参数。要在全局作用域注入只读常量，直接操作 `interp.global_scope` 与 `interp.address_space`：

```python
# 把一个只读字符串常量注入全局作用域
cell = interp.address_space.allocate("sk-12345")
interp.global_scope.declare("API_KEY", cell)
interp.address_space.mark_const(cell)
```

> 这是**内部实现机制**，不是稳定公开 API；生产环境更推荐把常量写在引导库 / 标准库里。

### 2.2 注册自定义函数

用 `runtime.values.python_function` 包装任意 Python 可调用对象，再登记进全局作用域：

```python
from runtime.values import python_function

def py_factorial(n):
    """Tanex 的原语（整数/字符串/布尔/列表）以 Python 原生值传入，
    直接返回对应的 Python 原生值即可。"""
    if n < 0:
        from errors import runtime_error
        raise runtime_error("factorial: argument cannot be negative")
    result = 1
    for i in range(2, n + 1):
        result *= i
    return result          # 返回 Python int，即 Tanex integer

# 注册到全局作用域（内部机制）
cell = interp.address_space.allocate(python_function(py_factorial, name = 'factorial'))
interp.global_scope.declare("factorial", cell)
interp.address_space.mark_const(cell)
```

```python
# 之后即可在脚本里调用
interp.run_compiled(compile_source('''
    import "standard" = *std;
    std.print_line("5! = " + factorial(5).string());  # => 120
''', '<string>'), '<string>')
```

### 2.3 注册自定义类型（内部机制）

> 真实 `type_object` 只有 `name` / `members` / `inherit` 三个字段——**不要**通过继承
> `type_object` 来自定义类型，也没有 `members` / `addable` / `external_read_only`
> 这类属性。类型对象本身就是一个 `type_object` 实例，特殊成员（构造器、运算符重载等）
> 是挂在它的 `members` 字典里的可调用值。

用 `runtime.values.type_object` 构造一个类型对象，把特殊成员写成 `python_function`
塞进 `members`，再登记进全局作用域：

```python
from runtime.values import type_object, python_function

def _init(self_val, rows, cols):
    self_val.members["rows"] = rows
    self_val.members["cols"] = cols
    self_val.members["data"] = [0] * (rows * cols)

def _add(self_val, other_val):
    # 特殊成员收到的是运行时值（instance / 原生值），按真实模型处理
    ...

def _str(self_val):
    return f"Matrix({self_val.members['rows']}x{self_val.members['cols']})"

Matrix = type_object("Matrix")
Matrix.members["initialize"] = python_function(_init, name = 'Matrix.initialize')
Matrix.members["addition"]   = python_function(_add,  name = 'Matrix.addition')
Matrix.members["string"]     = python_function(_str,  name = 'Matrix.string')

# 把类型对象注册为全局常量（内部机制）
cell = interp.address_space.allocate(Matrix)
interp.global_scope.declare("Matrix", cell)
interp.address_space.mark_const(cell)
```

> 自定义类型通常更推荐直接在 Tanex 里用 `*** Matrix.initialize = ...` 定义；
> 上面展示的是等价的 Python 内部注册方式。特殊成员函数收到的参数是运行时值，
> 请按真实值模型处理（不要假设有 `.value` 等虚构属性）。

---

## 3. 高级嵌入场景

### 3.1 沙箱执行

```python
def run_sandboxed(interp: interpreter, source: str,
                  allowed_imports: list = None,
                  max_time_ms: int = 5000) -> object:
    """在受限环境中运行代码（import 白名单、超时、递归限制由调用方实现）"""
    compiled = compile_source(source, '<string>')
    return interp.run_compiled(compiled, '<string>')
```

### 3.2 多解释器实例

```python
def handle_request(user_code: str):
    interp = interpreter()
    interp.init_core()
    interp.load_bootstrap()
    # 每请求独立解释器（无状态共享）
    return interp.run_compiled(compile_source(user_code, '<api>'), '<api>')
```

### 3.3 解释器状态持久化

> 解释器**没有** `serialize()` / `deserialize()` 方法。地址空间 / 作用域是解释器内部状态，不在一次运行之外持久化；需要持久化的应保存编译产物字符串或源码，下次重新构造解释器运行。

---

## 4. 错误处理

```python
from errors import tanex_script_error, runtime_error

try:
    result, returned = interp.run_compiled(compiled, '<string>')
except tanex_script_error as e:
    # 编译错误（词法 / 语法）或一般错误：e.message / e.file / e.line / e.col / e.code 可用
    log.error(f"Tanex error: {e.message} @ {e.file}:{e.line}:{e.col}")
except runtime_error as e:
    # 运行时错误（未捕获）：同样带 message / line / col，并可能带调用链回溯 e.trace
    log.error(f"Runtime error: {e.message}")
```

> 没有 `TSArithError` / `TSControlError` / `TSError` 之类的子类；词法/语法/导入/算术/类型等错误都以 `tanex_script_error`（或其子类 `runtime_error`）表示。错误对象没有 `diagnostics` 属性，使用 `message` / `line` / `col` 等字段。

---

## 5. 性能优化建议

| 场景 | 建议 |
|------|------|
| 频繁调用运行 | 复用解释器实例，避免重复 `init_core` / `load_bootstrap` |
| 大量并发请求 | 使用解释器池，或每请求新实例（权衡内存 vs 隔离） |
| 热代码路径 | 将核心逻辑移至 Python 自定义函数/类型（用 `python_function` 包装） |
| 启动延迟敏感 | 预热解释器：构造后 `init_core()` + `load_bootstrap()` 一次 |

---

## 6. 完整示例：表达式计算器服务

```python
import time, uuid
import sys
sys.path.insert(0, '核心')
from flask import Flask, request, jsonify
from runtime.interpreter import interpreter
from runtime.values import python_function
from errors import tanex_script_error, runtime_error

app = Flask(__name__)

interp = interpreter()
interp.init_core()
interp.load_bootstrap()

# 预热时注册自定义函数
for name, fn in {
    "now": lambda: int(time.time()),
    "uuid": lambda: str(uuid.uuid4()),
}.items():
    cell = interp.address_space.allocate(python_function(fn, name = name))
    interp.global_scope.declare(name, cell)
    interp.address_space.mark_const(cell)

@app.route("/eval", methods=["POST"])
def eval_expr():
    expr = request.get_json().get("expr", "")
    safe_source = f'''
        import "standard" = *std;
        * result = {expr};
        standard_output << result.string();
    '''
    try:
        interp.run_compiled(compile_source(safe_source, '<api>'), '<api>')
        return jsonify({"success": True})
    except tanex_script_error as e:
        return jsonify({"success": False, "error": "CompileError", "details": str(e)}), 400
    except runtime_error as e:
        return jsonify({"success": False, "error": "RuntimeError", "details": str(e)}), 500

if __name__ == "__main__":
    app.run(port = 8080)
```

---

## 相关链接

- [编译器 API](compiler_api.md) — 程序化编译
- [运行时值模型](values.md) — 值构造与操作
- [核心执行器](interpreter.md) — 执行器内部
- [错误与诊断](errors.md) — 完整错误体系
- [专题指南：互操作](../howto/interop.md) — 更多嵌入实战
