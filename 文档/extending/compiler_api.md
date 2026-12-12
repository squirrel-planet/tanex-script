# 编译器 API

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

> 程序化调用 Tanex Script 编译器：一体化编译、批量编译、错误处理。

---

## 1. 模块导入

```python
import sys
sys.path.insert(0, r"路径/到/核心")  # 让 import compile.main 可用
import compile.main as compile
from errors import tanex_script_error
```

编译器只有一个公开模块 `compile.main`，对外只暴露两个顶层函数：
`compile_source` 与 `compile_folder`。词法/语法分析是 `compile_source`
内部步骤，**没有** `compile.tokenize` / `compile.parse` /
`compile.compile` / `compile_file` / `collect_imports` 这类公开函数。

---

## 2. 一体化编译：compile_source

### 2.1 签名

```python
def compile_source(
    source: str,
    file_path: str,
    exit_on_error: bool = True,
    min_mode: bool = False,
) -> bytes: ...
```

- 返回值是 **TSAB 二进制字节**（`bytes`），可直接写入 `.tscc`，不是 `str`、`dict` 或 JSON。
- `file_path` 仅用于报错信息和源码定位，**不需要文件真实存在**。
- `exit_on_error=True`（默认）：出错时直接调用 `error(e)` 打印并 `sys.exit`，不会返回。
- `exit_on_error=False`：出错时抛出 `tanex_script_error`，由调用方捕获。
- `min_mode=True`：产物不带 `pos`（对应 `--omitted=true`），体积更小，报错定位能力随之丢失。
- 需要 AST 对象时用 `compile_ast(...)`，它返回类型化的 `document`，不再返回字典。

### 2.2 基本用法

```python
import compile.main as compile

source = '''
    @ # My Module #;
    import "standard" = *std;
    standard_output << "Hello\n";
'''

compiled = compile.compile_source(source, "app.tsuc")
# compiled: bytes，TSAB 二进制产物，可直接写 .tscc
```

### 2.3 捕获错误而不退出进程

```python
from compile.main import compile_source
from errors import tanex_script_error

try:
    compiled = compile_source(bad_source, "app.tsuc", exit_on_error=False)
except tanex_script_error as e:
    print(f"编译失败 @ {e.file}:{e.line}:{e.col} [{e.code}] {e.message}")
```

---

## 3. 批量编译：compile_folder

### 3.1 签名

```python
def compile_folder(folder_path: str, min_mode: bool = False) -> bytes: ...
```

递归编译一个目录：`.tsuc` 逐个编译为 `.tscc` 条目，已编译库 `.tscl`
展开为内部文件。返回值是**库产物 TSAB 字节**（一个 `.tscl` 的完整内容），
**不是**写到磁盘的文件（本函数不负责落盘）。

### 3.2 用法

```python
import compile.main as compile
from compile.tsab_codec import decode_library

blob = compile.compile_folder("src")
library = decode_library(blob)
# 例如：['/main.tscc', '/lib/util.tscc']
print(library.keys())
```

---

## 4. 编译产物格式

产物格式是 TSAB v1：无压缩的二进制 AST，字段名零开销、字符串池共享前缀、
位置增量编码。完整字节布局、节点字段表与实测体积见
[编译产物格式](../reference/compiled_format.md)。

```python
from compile.ast_io import parse_compiled
from compile.main import compile_source
from compile.tsab_codec import to_dict

source = '''
    @ # My Module #;
    import "standard" = *std;
    standard_output << "Hello\n";
'''

compiled = compile_source(source, "app.tsuc")
doc = parse_compiled(compiled)
print(doc.statements[0].kind)      # 'include'
print(to_dict(doc)['Tanex Script'][0])   # 需要旧字典结构时才用
```

旧的 BSON+zlib 与 JSON 产物仍能被 `parse_compiled` 读取（只读兼容），
但编译器不再产出这两种格式。

---

## 5. 错误信息

词法 / 语法 / 编译阶段出错，统一以 `tanex_script_error` 抛出（CLI 下由
`error()` 打印并退出）。该错误对象字段为：

| 字段 | 类型 | 说明 |
|------|------|------|
| `message` | `str` | 人类可读消息 |
| `file` | `str` | 源文件（或 `<string>`） |
| `line` | `int` | 出错行（1-based） |
| `col` | `int` | 出错列（1-based） |
| `code` | `str` | 错误码（如 `"E001"`） |

注意：该对象**没有** `diagnostics`、`pos`、`expected`、`got` 这类属性；
也不存在独立的 `Diagnostic` 数据类或固定的 `E001..W001` 错误码对照表。

```python
from errors import tanex_script_error

try:
    compile_source(bad_source, "app.tsuc", exit_on_error=False)
except tanex_script_error as e:
    print(f"[{e.code}] {e.file}:{e.line}:{e.col}")
    print(f"  {e.message}")
```

---

## 6. 完整示例：构建工具链

```python
import compile.main as compile
import sys
from pathlib import Path
from errors import tanex_script_error

def build_project(src_dir: str, out_dir: str):
    """编译整个项目，把 .tsuc 逐一编译成 .tscc"""
    for tsuc in sorted(Path(src_dir).rglob("*.tsuc")):
        rel = tsuc.relative_to(src_dir)
        out_tscc = Path(out_dir) / rel.with_suffix(".tscc")
        out_tscc.parent.mkdir(parents=True, exist_ok=True)
        try:
            compiled = compile.compile_source(
                tsuc.read_text(encoding="utf-8"),
                str(tsuc),
            )

            # 产物是 TSAB 二进制（bytes），必须用二进制写入
            out_tscc.write_bytes(compiled)
            print(f"✓ {rel}")
        except tanex_script_error as e:
            print(f"✗ {rel}: {e}")
            sys.exit(1)
    print(f"Build successful: {out_dir}")

if __name__ == "__main__":
    build_project("src", "build")
```

---

## 相关链接

- [编译产物格式](../reference/compiled_format.md) — TSAB 字节布局与节点字段表
- [语言参考：模块系统](../reference/modules.md) — import/-> 语义与路径解析
- [扩展与嵌入：嵌入指南](embedding.md) — 解释器嵌入
- [错误与诊断](errors.md) — 完整错误体系
- [专题指南：测试策略](../howto/testing.md) — 编译器测试
