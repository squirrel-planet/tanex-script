# 编译流程与产物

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

> Tanex Script 编译器内部流程、编译产物格式。`import` / `->` 路径统一在运行时解析，编译阶段只产出 AST 与注解。

---

## 1. 编译流程总览

```mermaid
graph TD
    A[源码 .tsuc] --> B[词法分析]
    B --> C[Token 列表]
    C --> D[语法分析]
    D --> E[AST 字典与注解]
    E --> F[生成 .tscc]
    F --> G[可选: 打包为 .tscl]
    H[运行时 import 求值] --> I[路径解析 / 远程下载]
    I --> J[加载 .tscc / .tscl / .py]
```

---

## 2. 词法分析

### 2.1 输入
- UTF-8 编码源文件 (`.tsuc`)
- 按字符流处理

### 2.2 输出
- Token 列表，每个 Token 含：
  - `type`: Token 类型 (`integer`、`string`、`identifier`、`operator`、`keyword` 等)
  - `value`: 原始文本值
  - `pos`: 位置 `[line, column]` (1-based)

### 2.3 关键规则
- 注释 `#...#` 识别为单个 `comment` Token，后续忽略
- 注解 `@ ident # content #;` 识别为 `annotation` Token，含目标标识符与内容
- 字符串/数字字面量保持原始引号
- 关键字别名 (`and`/`or`/`not`/`is`) 词法阶段自动替换为对应运算符

---

## 3. 语法分析

### 3.1 算法
- Pratt 解析器 (Top-down Operator Precedence)
- 按运算符优先级构建 AST
- 表达式符号 `import`/`->` 作为 Pratt 前缀运算符，绑定优先级 `prec_assign + 1`

### 3.2 AST 节点统一字段
所有 AST 节点含 `pos: [line, column]` (1-based)。

### 3.3 主要节点类型
| 节点类型 | 说明 |
|----------|------|
| `integer`/`number`/`string`/`boolean`/`none_type`/`nan_type`/`infinite_type` | 字面量 |
| `name` | 标识符引用 |
| `unary` | 一元运算符 |
| `binary` | 二元运算符 |
| `ternary` | 三目运算符 |
| `try` | 尝试结构 |
| `assignment` | 赋值 |
| `subscript` | 下标访问 |
| `member` | 成员访问 |
| `new` | 实例创建 `Type{...}` |
| `function` | 函数调用 |
| `code` | 代码块字面量 |
| `list` | 列表字面量 |
| `break`/`contiune` | 零元运算符 |
| `import`/`include` | 导入语句 |

---

## 4. 编译阶段：不解析导入

### 4.1 预处理器的职责
- 保留 `import` / `->` 的原始 Token 序列，不做路径解析、不重写绝对路径
- 维护行级源映射，供错误信息定位
- 注解由 parser 在语法分析阶段收集，写入 `annotations` / `annotation` 字段

### 4.2 不再存在的机制
- 编译期静态 import 识别、依赖图构建、拓扑排序、循环依赖检测均已移除
- 编译产物中的 `import` 节点 `name` 可能为 `null`，默认名由运行时按路径推导
- `.tsuc` 依赖不再在编译期自动编译，改为运行时首次引用时编译

### 4.3 运行时统一解析
- 所有 `import` / `->` 操作数在运行时求值为字符串路径
- 本地候选搜索、`library/` 搜索、歧义消除、远程下载都在运行时完成
- 循环导入在运行时检测

---

## 5. 编译产物：`.tscc` (JSON AST)

### 5.1 完整结构

```json
{
  "Tanex Script": [
    // 语句1 AST 节点
    // 语句2 AST 节点
    // ...
  ],
  "annotations": {
    // 目标标识符: 注解内容字符串
    // 如 "for": "遍历可遍历值...",
    // "String.length": "返回字符串长度"
  },
  "annotation": "文件级注解内容(可选，仅存在文件级注解时出现)",
  "version": 1  // 编译产物格式版本/引导库版本 [待确认]
}
```

### 5.2 import 节点保持原始表达式
- 无论路径是字符串字面量还是动态表达式，AST 中均为对应的**表达式节点**
- 不会改写为绝对路径，编译产物可跨机器、跨目录复用

### 5.3 运行时求值
- 运行时求值表达式得字符串路径，再解析并加载
- 远程地址在此阶段下载到工作目录缓存，详见[模块系统](../reference/modules.md#45-远程导入)

---

## 6. 编译库：`.tscl` (二进制打包)

### 6.1 打包格式

```
.tscl 文件 (二进制，自定义格式)
├── 头部：魔数、版本、文件数
├── 索引表：相对路径 → 偏移/长度
├── 数据区：多个 .tscc 内容 (压缩存储)
└── 尾部：校验和
```

### 6.2 打包流程

1. 收集库目录下所有 `.tscc` (含递归子目录)
2. 相对路径作为键 (如 `main.tscc`、`utils/string.tscc`)
3. 依次写入数据区，记录偏移
4. 写入索引表、头部、尾部校验和

### 6.3 库文件夹编译
```
lib/
  main.tsuc
  utils/
    string.tsuc
```
编译为 `lib.tscl`：
```json
{
  "/main.tscc": "...",
  "/utils/string.tscc": "..."
}
```

### 6.4 main 入口逻辑
- 库加载时执行最深层 `main/main/.../main.tscc`
- 无 main 文件：不报错，需用户手动引入库内内容

### 6.5 嵌套库扁平化
- 库中包含其他 `.tscl` 时，**不直接写入**编译产物
- 而是将内部文件**重新写入**外层 `.tscl` (扁平化)
- 避免运行时递归解包开销

---

## 7. 增量编译 (计划中)

> 未来版本支持基于文件修改时间的增量编译。

### 7.1 缓存机制
- `.tscc` 文件含源文件修改时间戳
- 编译前比对时间戳，未变则跳过

### 7.2 依赖感知
- 修改文件 → 重新编译该文件 + 所有反向依赖文件
- 依赖图需由工具链另行维护（编译器不再在编译期收集）

---

## 8. 编译器 API (Python)

```python
from compile.main import compile_source, compile_folder

# 一体化编译：返回序列化后的 AST 字符串（JSON）
compiled = compile_source(source, "hello.tsuc")  # 默认 exit_on_error=True

# 批量编译整个目录：返回 相对路径 -> 编译产物 的 JSON 字符串
entries_json = compile_folder("src")

# 编译期不解析导入；路径在运行时求值。
# 想读取源码里 import/include 的原始路径，对 compile_source 的返回值做
# json.loads 后遍历 AST 节点即可。
import json
ast = json.loads(compiled)
```

---

## 相关链接

- [语言参考：语句](../reference/statements.md#92-编译产物-json-schema) — 编译产物完整 Schema
- [语言参考：模块系统](../reference/modules.md) — import/-> 语义与路径解析
- [扩展与嵌入：Python API](../extending/) — 编译器程序化调用
- [运行时内部：模块加载器](../reference/runtime_internals.md#4-模块加载器内部实现) — 运行时加载 .tscc/.tscl