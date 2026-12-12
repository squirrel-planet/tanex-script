# 编译产物格式（TSAB）

> **实现对照**：编解码在 `核心/compile/tsab_codec.py`，节点类型在
> `核心/compile/ast/node.py`，读写入口在 `核心/compile/ast_io.py`。
> 本文是 `.tscc` / `.tscl` 产物格式的唯一权威说明。

---

## 1. 总览

编译产物分两种：

| 扩展名 | 内容 | 对应类型 |
|--------|------|----------|
| `.tscc` | 单个源文件编译结果 | `document` |
| `.tscl` | 多文件库（内部按 `/main.tscc`、`/json.tscc` 等键分块） | `ast_library` |

两者都是 **TSAB（Tanex Script AST Binary）v1** 二进制格式，**不做任何压缩**。
体积靠结构设计而非熵编码：字段名零开销、字符串池共享前缀、位置增量编码。

```text
.tsuc ──tokenizer──▶ token ──preprocessor──▶ token ──parser──▶ AstNode 树
                                                                   │
                                                        tsab_codec │ encode
                                                                   ▼
                                                              .tscc / .tscl 字节
```

运行时反向：字节 → `parse_compiled` / `decode_*` → `document` / `ast_library` → 解释器。
旧的 BSON+zlib 与 JSON 产物仍可读（只读兼容），但编译器不再产出这两种格式。

---

## 2. AST 类型模型

AST 不再是 Python `dict`，而是类型化对象树。

- 基类 `ast_node`：持有 `pos`（`[行, 列]` 或 `None`）与各字段。
- 每个节点类型一个子类，`kind` 是产物里的类型名，`fields` 是**有序**字段声明。
- **字段声明即 schema**：TSAB 读写都按 `fields` 顺序进行，文件里不存字段名、不存类型标记。

```python
class binary_node(ast_node):
    kind = 'binary'
    fields = (('operator', field_text), ('left', field_node), ('right', field_node))
```

字段种类只有七种：

| 标记 | 含义 |
|------|------|
| `field_node` | 单个子节点（可为 `none`） |
| `field_nodes` | 节点列表 |
| `field_text` | 字符串（走字符串池） |
| `field_flag` | 布尔 |
| `field_pairs` | 成对列表（字典字面量） |
| `field_map` | 字符串映射（注解表） |
| `field_value` | 通用值（`import` 的 `name`/`by_ref` 可能是串、布尔或列表） |

节点类型清单：

| kind | 字段（按顺序） |
|------|----------------|
| `assignment` | operator, left, right |
| `binary` | operator, left, right |
| `brackets` | expr |
| `break` | — |
| `contiune` | — |
| `code` | statements |
| `dictionary_literal` | items |
| `function` | name, arg |
| `import` | path, name, by_ref |
| `include` | path |
| `integer` | value |
| `list` | items |
| `matcher` | target, args |
| `member` | left, right |
| `name` | value |
| `new` | type, include |
| `number` | value |
| `special_number` | value |
| `string` | value |
| `subscript` | left, right |
| `ternary` | operator, condition, true_branch, false_branch |
| `try` | left, error_arg, catch_block, else_block |
| `typed_declaration` | declarator, name, type, value |
| `typed_space` | operator, count, type |
| `unary` | operator, operand |

所有节点都带 `pos`；`try.else_block` 与 `typed_declaration.value` 可为 `none`。

### 2.1 读取方式

为兼容既有解释器与测试代码，节点同时支持映射式只读访问：

```python
node.kind                    # 'binary'
node['binary']               # 返回节点自身
node['binary']['operator']   # '+'
'binary' in node             # True
next(iter(node))             # 'binary'
node.get('pos')              # [1, 17]
```

这不是字典存储：字段真实存在对象属性上，映射接口只是改名后的取值方式。

`document` 额外保留历史键名 `'Tanex Script'` 作为 `statements` 的别名，
`get('annotations')` / `get('annotation')` / `get('source_file')` 可照旧读取。

---

## 3. 字节布局

```text
偏移   长度   内容
0      4     "TSAB"
4      1     version = 1
5      1     flags    bit0 = 带 pos   bit1 = 库产物（有条目表）
6      var   字符串池
       var   类型表
       var   条目表（仅库产物）
       ...   正文块
```

### 3.1 字符串池

```text
varint total            池内字符串总数
varint direct           ≤128，最高频的直存个数
direct × {varint 长度, UTF-8 字节}
(total-direct) × {varint 共享前缀长度, varint 后缀长度, 后缀字节}
```

- 池内下标即字符串 id，**前 128 个按出现频次排序**，引用只占 1 字节。
- 其余按字典序排列，与前一串共享前缀，实测省 20% 池体积。
- id 顺序必须与存储顺序一致，否则解码整体错位。

### 3.2 类型表

```text
varint count            节点类型数（≤239）
count × varint 池id
```

类型 id = 下标 + 1。保留值：`0` = `none` 节点，`0xF0` = 逃逸字典。

### 3.3 条目表与正文（库产物）

```text
varint n
n × {varint 键池id, varint 块长度}
正文：n 个块顺序拼接
```

只存长度不存偏移，解码端累加即可；每块独立解码（`pos` 基准逐块清零），
所以 `decode_entry(blob, '/json.tscc')` 可以只解一个模块。

### 3.4 节点编码

```text
varint tag
  0         none
  1..239   类型 id
  0xF0     逃逸：后接通用字典
```

后面紧跟 `pos`（`zigzag(Δ行)` + `zigzag(Δ列)`，DFS 顺序下多为各 1 字节），
再按 `fields` 顺序写字段：

| 字段种类 | 编码 |
|----------|------|
| node | 递归一个 tag |
| nodes | `varint n` + n 个 tag |
| text | `varint 池id` |
| flag | 1 字节 |
| pairs | `varint n` + 每对（`varint k` + k 个 tag） |
| map | `0x53` + `varint n` + n ×（池id + 通用值） |
| value | 通用值（1 整数 / 2 字符串 / 3 字典 / 4 列表 / 5 布尔 / 6 none / 8 节点） |

### 3.5 文档块

```text
varint 语句数 + 语句节点…
varint 注解数 + (键池id, 文本池id)…
1 字节 是否有文件注解 + [池id]
1 字节 是否有 source_file + [池id]
varint 扩展字段数 + (键池id, 通用值)…
```

---

## 4. 版本与兼容策略

- `version` 字节不匹配时直接报「TSAB 版本不支持」，不做猜测式解码。
- 类型表里出现当前解释器不认识的节点名，报「产物使用了未知节点类型 X，请升级解释器或重新编译」，
  不会静默解出错误结果。
- 节点类新增字段属于 MINOR：旧解释器会明确报错，但**旧源码照常能在新解释器上运行**。
- 旧产物（`TSBZ1` + zlib 的 BSON、紧凑 JSON）仍由 `bson_codec` 与 `ast_io` 只读兼容，
  读入后同样转成 `document`，因此运行时不区分产物年代。

---

## 5. 体积与性能

以仓库现有全部产物实测（同一棵 AST，BSON+zlib 侧用 zlib level 9）：

| 口径 | 合计字节 | 相对原始 BSON |
|------|----------|---------------|
| BSON 原始 | 3,595,262 | 100% |
| BSON + zlib（level 9） | 428,351 | 11.9% |
| **TSAB v1（无压缩）** | **263,439** | **7.3%** |

TSAB 合计是 BSON+zlib 的 **61.5%**：不压缩反而更小。

典型文件：

| 产物 | BSON+zlib | TSAB | 变化 |
|------|-----------|------|------|
| `library/standard.tscl` | 182,969 | 111,725 | −38.9% |
| `runtime/bootstrap.tscc` | 50,723 | 31,723 | −37.5% |
| `library/standard/xml.tscc` | 26,648 | 15,135 | −43.2% |
| `library/hello_world.tscc` | 182 | 82 | −54.9% |

编解码与内存（`tracemalloc` 峰值，含完整解析）：

| 指标 | BSON+zlib | TSAB | 对比 |
|------|-----------|------|------|
| 编码 `bootstrap.tscc` | 113.8 ms | 9.1 ms | 快 12.5 倍 |
| 解码 `bootstrap.tscc` | 28.1 ms | 12.6 ms | 快 2.2 倍 |
| 编码 `standard.tscl` | 493.9 ms | 39.1 ms | 快 12.6 倍 |
| 解码 `standard.tscl` | 108.8 ms | 55.2 ms | 快 2.0 倍 |
| 解码峰值内存 `standard.tscl` | 15.6 MB | 4.1 MB | 降至 26% |
| 取单个模块（`/json.tscc`） | 52.7 ms | 3.80 ms | 快 14 倍 |

`--omitted=true`（min 模式）会写入 `flags.bit0 = 0` 并整段省略 `pos`，
`standard_src` 整目录编译可再降到 67,865 字节。

---

## 6. TSAB 相对 BSON + zlib 的优点

1. **更小且不靠压缩**：同一 AST 比 BSON+zlib 再小 38%，且省掉解压这一步；
   小文件优势更大——zlib 的头部与字典开销在几百字节的产物上占比过高，
   这也是此前 24 个标准库小文件干脆退回 JSON、体积翻几倍的原因。
2. **字段名与类型标记零开销**：BSON 每个节点都要重复写 `"operator"`、`"left"`、`"pos"`
   和数组下标键，zlib 只是把这些重复压回去；TSAB 的 schema 来自节点类声明，文件里一个字节都不写。
3. **解码快约 2 倍**：没有解压，也没有字符串键的逐次比较与字典构建，直接按声明顺序读字段建对象；
   峰值内存降到 BSON+zlib 的 1/4 左右（不再有解压缓冲与中间 dict 树）。
4. **库产物可随机访问**：条目表让 `.tscl` 能只解码被 import 的那个模块（52.7 ms → 3.80 ms），
   BSON+zlib 必须整包解压后全量解析，`import` 一个模块要付全部模块的代价。
5. **编译编码快约 12 倍**：去掉 zlib level 9 的熵编码与 dict 中转，编码耗时降到约 1/12。
6. **结构即类型**：schema 与节点类同源，新增字段只改一处；BSON 里的键名与实际字段可能漂移且无人校验。
7. **错误可诊断**：版本字节、类型名、池下标、边界都做检查并给中文报错；
   zlib 损坏只会给出「解压失败」，BSON 解出半截也可能静默通过。
8. **可演进**：`flags` 保留位、逃逸标记与条目表为后续增量（如增量编译、按块校验）留了位置。

需要承认的代价：

- **格式自主**：没有通用 BSON 库可用，换语言实现要移植约 400 行编解码。
- **不可肉眼阅读**：调试需要 `tsab_codec.to_dict()` 或 `ast_io.load_any()`；BSON 至少能直接 `xxd` 看键名。
- **无校验和**：BSON+zlib 自带 adler32，TSAB 目前靠边界检查发现损坏。若需要更强保护，
  可在头部加 4 字节 CRC32（体积增加 0.003%）。

适用判断：产物由本工具链读写、且每次编译都会整体重写时，TSAB 在体积、速度、
随机访问三方面都优于 BSON+zlib；只有在需要跨语言通用容器或长期归档校验时，
BSON 的标准性才有价值。

---

## 7. 调试与迁移

```python
from compile.ast_io import load_any
from compile.tsab_codec import to_dict

doc = load_any('library/standard.tscl')     # document 或 ast_library
print(to_dict(doc)['/json.tscc']['Tanex Script'][0])
```

- 需要看旧字典结构时用 `to_dict`，它只用于调试/测试，不参与落盘。
- 迁移期可用 `document_from_dict` 把旧产物读成类型化节点。
- 新增节点类型：在 `node.py` 里加子类并登记到 `node_classes`，
  TSAB schema 自动跟随，无需改编解码器。
