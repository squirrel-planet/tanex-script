# 错误与诊断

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

> Tanex Script 解释器的错误体系、错误信息结构、运行入口错误处理。

---

## 1. 异常类型

真实实现中只有两个异常类，都在 `errors` 模块：

```python
# errors.py
from dataclasses import dataclass

@dataclass
class tanex_script_error(Exception):
    message: str
    file: str | None = None   # 源文件（或 <string>）
    line: int | None = None   # 出错行（1-based）
    col: int | None = None    # 出错列（1-based）
    code: str | None = None   # 错误码（自由字符串，如 'remote_import'）

class runtime_error(tanex_script_error):
    def __init__(self, message, file = None, line = None, col = None):
        super().__init__(message, file = file, line = line, col = col)
        self.trace = None   # 调用链回溯帧列表，由解释器挂载；None 表示未挂载

    def annotate(self, file = None, pos = None):
        # 把缺失的位置/文件信息补到错误上（已有信息不覆盖）
        ...
```

要点：

- 词法 / 语法 / 编译错误与运行时错误**都是 `tanex_script_error` 的实例**；
  运行时错误额外是 `runtime_error` 子类（带 `trace`）。
- **没有** `TSNameError` / `TSTypeError` / `TSImportError` 等按错误种类拆分的
  子类；错误种类通过 `message` 文本与可选的 `code` 字符串区分，不是通过异常类型。
- 错误对象**没有** `diagnostics`、`pos`、`severity`、`source`、`snippet` 这类属性；
  也不存在独立的 `Diagnostic` 数据类。

---

## 2. 错误信息结构

`tanex_script_error` 的可用字段：

| 字段 | 类型 | 说明 |
|------|------|------|
| `message` | `str` | 人类可读消息 |
| `file` | `str \| None` | 源文件（或 `<string>`） |
| `line` | `int \| None` | 出错行（1-based） |
| `col` | `int \| None` | 出错列（1-based） |
| `code` | `str \| None` | 错误码（自由字符串） |

`runtime_error` 额外字段：

- `trace`：`list[tuple]` 或 `None`。每个元素是 `(file, line, col, label)` 调用帧，
  从入口到出错点；CLI 下由 `error()` 渲染成「回溯（调用链）」。

CLI 中统一通过 `error(e)` 打印错误（默认打印后退出；`just_print=True` 只打印不退出）。
`error()` 会区分 `tanex_script_error` 与 `runtime_error`，运行时错误带 `trace` 时先输出回溯。

---

## 3. 错误码

`code` 是**自由格式字符串**，并非固定的 E0xx / E1xx 对照表。实现中目前显式设置的
`code` 例子是编译器远程导入失败时的 `'remote_import'`。多数错误 `code` 为 `None`，
识别错误应以 `message` 为主。

---

## 4. 错误信息输出示例

CLI 下 `error()` 的输出（示意）：

```
语法错误
文件: app.tsuc
位置: 第 3 行，第 5 列
a = 1 + 2;
    ^
```

运行时错误（带回溯）：

```
运行时错误
回溯（调用链）
  文件: app.tsuc，第 10 行，in <module>
    result = divide(10, 0);
  文件: math.tsuc，第 5 行，in divide
    $ a / b;
Type 'MyType' does not support operator '+'
文件: app.tsuc
位置: 第 10 行，第 5 列
```

---

## 5. 错误处理最佳实践

### 5.1 捕获与转换

```python
from compile.main import compile_source
from runtime.main import run_compiled_entry
from errors import tanex_script_error

try:
    compiled = compile_source(user_code, "<string>", exit_on_error = False)
    run_compiled_entry(compiled, "<string>")
except tanex_script_error as e:
    # 词法 / 语法 / 编译 / 运行时错误都走到这里
    loc = f"{e.file}:{e.line}:{e.col}" if (e.file and e.line) else "(未知位置)"
    log.error(f"[{e.code or 'ERR'}] {loc} {e.message}")
    if isinstance(e, runtime_error) and e.trace:
        for file, line, col, label in e.trace:
            log.error(f"  at {file}:{line} in {label}")
```

> 提示：若直接用 `interpreter()` 嵌入，捕获 `tanex_script_error`，再用
> `interp.run_compiled(compiled, path)` 执行 `compile_source` 的返回值；
> 不要调用不存在的 `interp.run_source()`。

### 5.2 用户友好错误页 (Web 场景)

```python
def format_error_for_web(error: tanex_script_error) -> dict:
    base = {
        "type": type(error).__name__,   # 'tanex_script_error' 或 'runtime_error'
        "message": error.message,
        "code": error.code,
        "file": error.file,
        "line": error.line,
        "col": error.col,
    }
    if isinstance(error, runtime_error) and error.trace:
        base["trace"] = [
            {"file": f, "line": ln, "col": c, "label": label}
            for (f, ln, c, label) in error.trace
        ]
    return base
```

---

## 6. 调试支持

### 6.1 调用链回溯

`runtime_error` 的 `trace` 属性就是调用链（由解释器在异常冒泡时挂一次完整快照）。
无需「未来版本」的 `stack_trace()`：

```python
from errors import runtime_error

try:
    run_compiled_entry(compiled, path)
except runtime_error as e:
    print(f"运行时错误: {e.message} @ {e.file}:{e.line}:{e.col}")
    if e.trace:
        for file, line, col, label in e.trace:
            print(f"  at {file}:{line} in {label}")
```

### 6.2 断点调试

调试通过运行入口的 `debug_lines` 参数开启（真实存在），而不是虚构的
`set_breakpoint_callback`：

```python
from runtime.main import run_entry

run_entry("app.tsuc", debug_lines = [10, 25])  # 在第 10、25 行暂停进入调试器
```

---

## 相关链接

- [编译器 API](compiler_api.md) — `compile_source` 与错误抛出方式
- [解释器嵌入](embedding.md) — 捕获与处理错误
- [核心执行器](interpreter.md) — 控制流信号与错误信号
- [语言参考：错误处理](../reference/errors.md) — 语言层面错误处理语义
- [专题指南：错误处理](../howto/error_handling.md) — 实战错误处理模式
