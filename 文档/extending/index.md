# 扩展与嵌入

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

> 对标 [Python Extending and Embedding](https://docs.python.org/zh-cn/3.16/extending/)
>
> 面向 C/C++ 与 Python 开发者，提供 Tanex Script 解释器的嵌入、扩展、工具开发完整 API 参考。

---

## 章节导航

| 文档 | 说明 | 目标读者 |
|------|------|----------|
| [embedding.md](embedding.md) | 解释器嵌入指南 | 应用开发者、引擎集成 |
| [compiler_api.md](compiler_api.md) | 编译器 API | 工具链开发者、IDE 插件 |
| [values.md](values.md) | 运行时值模型 | 扩展开发者、调试工具 |
| [environment.md](environment.md) | 地址空间与作用域 | 运行时内部开发 |
| [interpreter.md](interpreter.md) | 核心执行器 | 虚拟机开发、JIT 研究 |
| [loader.md](loader.md) | 模块加载器 | 插件系统、热重载 |
| [annotations.md](annotations.md) | 注解系统 | 文档生成、元编程工具 |
| [stdlib_registration.md](stdlib_registration.md) | 标准库注册机制 | 标准库维护者 |
| [errors.md](errors.md) | 错误与诊断 | 调试器、静态分析工具 |

---

## 快速开始：Python 嵌入

```python
import sys
sys.path.insert(0, r"路径/到/核心")  # 让 runtime.* / compile.* 可导入
from runtime.interpreter import interpreter
from runtime.main import run_compiled_entry
from compile.main import compile_source

# 构造解释器并初始化核心（解释器不接受任何构造参数）
interp = interpreter()
interp.init_core()
interp.load_bootstrap()

# 编译并运行源码字符串
compiled = compile_source('''
    import "standard" = *std;
    standard_output << "Hello from embedded Tanex!\n";
''', "<string>", exit_on_error = False)
result, returned = interp.run_compiled(compiled, "<string>")

# 运行已存在的源文件（.tsuc）
result, returned = interp.run_file("app.tsuc")
```

---

## 快速开始：注册 Python 函数作为内置

```python
import sys
sys.path.insert(0, r"路径/到/核心")
from runtime.interpreter import interpreter
from runtime.values import python_function

interp = interpreter()
interp.init_core()
interp.load_bootstrap()

# 用 python_function 包装一个 Python 可调用对象
def vector_add(a, b):
    # a, b 是 Tanex 侧的 instance；返回原生 Python 值即可
    return (a.members["x"] + b.members["x"], a.members["y"] + b.members["y"])

wrapped = python_function(vector_add, name = "vector_add")

# 分配地址单元、声明到全局作用域、标记为常量
cell = interp.address_space.allocate(wrapped)
interp.global_scope.declare("vector_add", cell)
interp.address_space.mark_const(cell)
```

> 说明：`type_object` 是运行时内部类（只有 `name` / `members` / `inherit` 三个
> 字段），**不要**通过继承它来自定义类型；自定义类型通常在 Tanex 语言内部定义，
> 或复用引导库使用的内部注册方式。对外可用的扩展入口是 `python_function`
> （注册 Python 函数）与 `python_lazy_module`（注册 Python 模块）。

---

## 核心概念速查

| 概念 | Python 类型 | 说明 |
|------|-------------|------|
| 解释器 | `interpreter` | 主入口，管理地址空间、作用域、模块缓存 |
| 地址空间 | `address_space` | 存储所有运行时值的仓库，地址为整数 |
| 作用域 | `scope` | 变量名→地址映射，支持嵌套与父链查找 |
| 运行时值 | `instance` 子类 | `integer`、`number`、`string` 等 |
| 控制流信号 | Exception 子类 | `break_signal`、`contiune_signal`、`return_signal`、`throw_signal` |
| 注解表 | `annotations` | 编译期注解的运行时存储，支持库隔离 |

---

## 相关链接

- [专题指南：类型设计模式](../howto/type_design.md) — 自定义类型、继承与运算符重载
- [专题指南：互操作](../howto/interop.md) — Python/C 互操作实战
- [语言参考：运行时内部](../reference/runtime_internals.md) — 解释器内部机制
- [语言参考：模块系统](../reference/modules.md) — import/-> 语义
- [标准库参考](../library/) — 可复用的工具函数