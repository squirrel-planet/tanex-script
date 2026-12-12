# 嵌入与扩展常见问题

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

> Tanex Script 解释器嵌入 Python、注册自定义类型/函数、C API 等问题。

---

## Python 嵌入

### Q: 如何在 Python 中运行 Tanex Script 代码？
**A**:
```python
import sys
sys.path.insert(0, '核心')
from runtime.interpreter import interpreter
from compile.main import compile_source

interp = interpreter()
interp.init_core()
interp.load_bootstrap()
result, returned = interp.run_compiled(compile_source('''
    import "standard" = *std;
    standard_output << "Hello from Python!\n";
''', '<string>'), '<string>')
```

### Q: 如何向 Tanex 注入 Python 变量/常量？
**A**: 解释器没有 `builtin_constants={...}` 构造参数。用内部机制把只读常量注入全局作用域：
```python
cell = interp.address_space.allocate("sk-12345")
interp.global_scope.declare("API_KEY", cell)
interp.address_space.mark_const(cell)
# Tanex 中直接使用 API_KEY
```

### Q: 如何注册 Python 函数供 Tanex 调用？
**A**:
```python
from runtime.values import python_function

def py_factorial(n):
    # Tanex 原语以 Python 原生值传入（int/str/bool/list）
    if n < 0:
        from runtime.values import runtime_error
        raise runtime_error("factorial: negative argument")
    result = 1
    for i in range(2, n + 1):
        result *= i
    return result   # 返回 Python int，即 Tanex integer

cell = interp.address_space.allocate(python_function(py_factorial, name = 'factorial'))
interp.global_scope.declare("factorial", cell)
interp.address_space.mark_const(cell)
```
```python
interp.run_compiled(compile_source('std.print_line(factorial(5).string());  # => 120', '<string>'), '<string>')
```

### Q: 如何注册自定义类型（运算符重载）？
**A**: 真实 `type_object` 只有 `name` / `members` / `inherit` 三个字段——**不要**继承它，也没有 `members` 属性。直接构造一个 `type_object` 实例，把特殊成员写成 `python_function` 塞进它的 `members` 字典，再用内部机制注入全局作用域（没有 `custom_types={...}` 构造参数）：

```python
from runtime.values import type_object, python_function

def _init(self_val, x, y):
    self_val.members["x"] = x
    self_val.members["y"] = y

def _add(self_val, other_val):
    # 特殊成员收到/返回的是运行时值，按真实值模型处理
    return type_object("Vector2D"), {
        "x": self_val.members["x"] + other_val.members["x"],
        "y": self_val.members["y"] + other_val.members["y"],
    }

def _str(self_val):
    return f"Vector2D({self_val.members['x']}, {self_val.members['y']})"

Vector2D = type_object("Vector2D")
Vector2D.members["initialize"] = python_function(_init, name = 'Vector2D.initialize')
Vector2D.members["addition"]   = python_function(_add,  name = 'Vector2D.addition')
Vector2D.members["string"]     = python_function(_str,  name = 'Vector2D.string')

cell = interp.address_space.allocate(Vector2D)
interp.global_scope.declare("Vector2D", cell)
interp.address_space.mark_const(cell)
```

### Q: 如何捕获 Tanex 运行时错误？
**A**:
```python
from errors import tanex_script_error, runtime_error

try:
    result, returned = interp.run_compiled(compile_source(user_code, '<string>'), '<string>')
except tanex_script_error as e:
    # 编译错误（词法/语法）或一般错误
    print(f"Tanex error: {e.message} @ {e.file}:{e.line}")
except runtime_error as e:
    # 运行时错误（未捕获），可能带调用链回溯 e.trace
    print(f"Runtime error: {e.message}")
```
> 错误对象**没有** `diagnostics` 属性；使用 `message` / `file` / `line` / `col` / `code` 字段。没有 `TSArithError` / `TSError` 之类的子类，错误统一是 `tanex_script_error` 或 `runtime_error`。

---

## 编译器 API

### Q: 如何程序化编译 Tanex Script 源码？
**A**: 真实公开函数只有 `compile.main.compile_source(source, file_path, exit_on_error=True, output_mode='standard') -> str` 与 `compile_folder(folder_path, output_mode)`：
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

### Q: 如何获取编译错误详细信息？
**A**:
```python
from compile.main import compile_source
from errors import tanex_script_error

try:
    compiled = compile_source(source, "app.tsuc")
except tanex_script_error as e:
    print(f"[{e.code}] {e.file}:{e.line}:{e.col}")
    print(f"  {e.message}")
```

---

## 运行时值操作

### Q: 如何在 Python 中构造 Tanex 值？
**A**: 直接返回对应的 Python 原生值即可——**没有** `make_integer` / `make_string` / `make_number` / `make_boolean` / `make_list` 等工厂函数：
```python
i = 42          # Tanex integer
s = "hello"     # Tanex string
b = True        # Tanex boolean
lst = [1, 2]    # Tanex list（原生 Python list）
none_val = None # Tanex none
```
需要对象 / 函数 / 类型时返回 `instance` / `code_value` / `type_object` 等真实对象（见 [运行时值模型](../extending/values.md)）。

### Q: 如何在 Python 中判断 Tanex 值的真假？
**A**: `truthy` 是 `interpreter` 的**实例方法**，不是模块级函数，也没有 `truthy()` 无参调用：
```python
interp = interpreter()
interp.truthy(0)      # False
interp.truthy(1)      # True
interp.truthy("")     # False
interp.truthy("hi")   # True
```

---

## C API (计划中)

### Q: 有 C API 吗？
**A**: 目前**仅提供 Python API**。C API 在规划中。计划接口（名称待定）包括：
- 创建解释器
- 运行源码
- 注册函数
- 注册类型

### Q: 如何调用现有 C 库？
**A**: 目前建议：
1. 编写 Python C 扩展封装 C 库
2. 通过 `python_function` 注册为可调用值
3. Tanex 通过 Python API 调用

---

## 互操作场景

### Q: Tanex 能作为配置语言嵌入应用吗？
**A**: **非常适合**。优势：
- 语法简洁、无副作用的声明式配置
- 支持代码块作为回调/钩子
- Python API 便于注入应用对象
- 沙箱执行可限制权限

### Q: Tanex 能做 Web 后端脚本吗？
**A**: 可以，但需注意：
- 无原生异步/并发支持
- 建议将 I/O 移至 Python 层，Tanex 只处理业务逻辑
- 性能敏感路径用 Python/NumPy 实现

### Q: 如何实现插件系统？
**A**:
```python
# 主程序
cell = interp.address_space.allocate(python_function(py_register, name = 'register_plugin'))
interp.global_scope.declare("register_plugin", cell)
interp.address_space.mark_const(cell)

# 插件代码 (plugin_auth.tsuc) 调用 register_plugin(...)
# 主程序加载插件
interp.run_file("plugin_auth.tscc")
```

---

## 性能与调试

### Q: 嵌入 Tanex 会影响主程序性能吗？
**A**:
- 解释器启动 ~10-50ms（含引导库加载）
- 热代码路径建议移至 Python 自定义函数/类型
- 复用解释器实例避免重复初始化

### Q: 如何调试嵌入的 Tanex 代码？
**A**:
- 解释器没有详细输出模式；可用 `-q` / `--quiet` 抑制普通信息
- REPL 由 CLI 提供：`python main.py -s`（Ctrl+D 打开菜单）
- 捕获异常查看 `message` / `line` / `col`

### Q: 如何热重载插件？
**A**: 重新构造解释器并再次 `run_file` 即可；解释器内部状态不在一次运行之外持久化。

---

## 常见错误

### Q: `runtime_error: Type 'X' does not support operator '+'`？
**A**: 类型 `X` 未注册 `addition` 特殊成员。需在 Python 侧注册或 Tanex 中定义：
```tanexscript
*** X.addition = [*self, *other] => { ... };
```

### Q: `runtime_error: Ambiguous import path`？
**A**: 同名多内容（如 `lib.tsuc`、`lib.tscc`、`lib/` 共存）。加后缀消除歧义：
```tanexscript
import "lib/";      # 文件夹 #;
import "lib.tsuc";  # 源码文件 #;
```

### Q: `runtime_error: Cannot assign to constant`？
**A**: 尝试修改 `***` 声明的常量，或 `external_read_only` 成员。

---

## 相关链接

- [扩展与嵌入指南](../extending/) — 完整 API 参考
- [语言参考：模块系统](../reference/modules.md) — import 语义
- [专题指南：互操作](../howto/interop.md) — 实战案例
- [GitHub Issues](https://github.com/tanex-script/tanex-script/issues) — Bug 报告、功能请求
