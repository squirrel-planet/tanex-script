# Tanex Script 版本更新记录

> 对标 [Python What's New](https://docs.python.org/zh-cn/3.16/whatsnew/)

---

## Tanex Script 0.20.0 — 编译产物改为 TSAB 二进制，AST 改为类型化节点

> **兼容性**：MINOR。语法、关键字、运算符与优先级均未改动，旧源码照常编译运行。
> `.tscc` / `.tscl` 换成了新的二进制格式，旧的 BSON+zlib 与 JSON 产物仍可读取（只读）。

### 产物格式：TSAB v1

- 编译产物统一为 `TSAB` 二进制，**不做压缩**：字段名零开销（schema 来自节点类声明）、
  字符串池前缀共享、`pos` 增量编码。
- 全仓产物实测（同一棵 AST）：BSON+zlib 428,351 字节 → TSAB 263,439 字节（再小 38.5%，为 zlib 的 61.5%）；
  `standard.tscl` 182,969 → 111,725，`bootstrap.tscc` 50,723 → 31,723，`xml.tscc` 26,648 → 15,135。
- 解码快约 2 倍（`standard.tscl` 108.8 ms → 55.2 ms），编译编码快约 12 倍（493.9 ms → 39.1 ms），
  解码峰值内存 15.6 MB → 4.1 MB。
- `.tscl` 增加条目表，`import` 单个模块只需解码该块：52.7 ms → 3.80 ms（快 14 倍）。
- 仓库内所有 `.tscc` / `.tscl`（含 `bootstrap.tscc`、`library/standard.tscl`、`library/standard/*.tscc`）已用新链路重新生成。
- 完整字节布局与优点对比见[编译产物格式](reference/compiled_format.md)。

### AST 改为类型化节点

- 新增 `核心/compile/ast/`：`ast_node` 基类 + 25 个节点子类，字段声明即 TSAB schema；
  `document` / `ast_library` 取代原来的字典文档。
- 解析器不再构造 `dict`，直接产出节点对象；解释器沿用 `node['类型']['字段']` 写法不变。
- 新增 `核心/compile/tsab_codec.py`（编解码）与 `核心/compile/ast_io.py`（读写与旧产物兼容）。

### 移除产物格式选项

- 删除 `-m=` / `--mode=`，以及 `compile_source` / `compile_folder` 的 `output_format` 参数。
- 编译器不再写出 JSON 或 BSON；`bson_codec` 只保留解码能力。
- `--omitted=true` 仍可用，改为产物中不写 `pos`。

---

## Tanex Script 0.19.0 — 新增 `cli` / `debug` / `xml` 三个标准库模块

> **兼容性**：MINOR。语法、关键字、运算符与优先级均未改动。新增三个纯 TSuc 模块，并修复了 `json` 模块原本不可用的解析与序列化路径。

### `cli` — 命令行解析

- 对标 Python `argparse`：`make_app` 建解析器，`command` / `option` / `flag` / `positional` 注册，`parse()` 取结果。
- 支持 `-o out`、`--output out`、`--output=out` 三种写法；`-1`、`-.5` 这类负数当位置参数处理。
- 帮助文本自动生成（`help_text` / `print_help` / `command_help_text`），`-h` / `--help` 优先于必填校验。
- 顶层选项（`target` 传空串）在子命令里查不到时会回退匹配，因此全局开关写在子命令前后都生效。
- 结果对象只保存用户真正给出的选项，默认值在 `result.option()` 读取时回退，`result.has()` 可区分"没传"与"传了默认值"。

### `debug` — 调试与测试辅助

- 两套开关：库根路径直接写布尔量 `std.debug.debug = true`，子模块路径用 `enable()` / `disable()` / `set_enabled()`。
- 关闭时全部带调试语义的函数静默（不打印、返回值照常），生产代码可长期保留探针。
- 提供 `log` / `log_value` / `dump` / `checkpoint` / `todo` / `mark`、`time_test` / `time_test_seconds` / `bench`，以及 `assert_true` / `assert_false` / `assert_equal` / `assert_not_equal` / `assert_raises`（断言不受开关影响）。

### `xml` — XML 序列化

- 与 `json` 对称的 `stringify` / `parse`，另有 `to_text` 与 `parse_element`。
- 映射规则对齐 `xmltodict`：元素为字典键、属性键前缀 `@`、文本键 `#text`、重复同名子元素并成列表、只有文本的元素直接返回字符串。
- 支持实体解码（含 `&#65;` / `&#x42;`）与属性转义，可选前置 XML 声明。
- 已知限制：混合内容的文本会被合并，元素交错顺序不保留。

### 修复：`json` 模块

- `parse` 之前任何输入都会报错，根因是三处：模块级游标 `_position` 在函数内赋值无效、`_parse_value` 用 `~is_none(...)` 当逻辑取反（`~` 实际是上级访问），以及解析失败与合法 `null` 都用 `none` 表示。改为单元素列表游标 + `found` 标志后，`parse` 可正常解析对象、数组、字符串、布尔与数字。
- `stringify` 之前按"鸭子类型"逐成员试探，列表/字符串/字典会走到错误分支；改为按 `type_of` 分派后，`stringify("hi")`、`stringify([1, 2])`、`stringify(字典)` 均正确输出。
- `_push_character` / `_push_string` 原先接收单星号参数，写的是副本；改为 `**` 按地址传入并用 `push_char`。
- 字典序列化改用 `dict.entries()`，不再依赖 `buckets` / `bucket_count`。

---

## Tanex Script 0.18.0 — `io.encode` 与二进制整数读写

> **兼容性**：MINOR。语法、关键字、运算符与优先级均未改动，旧代码照常运行。`io` 新增第 4 个可选构造参数 `encode`，默认 `"utf-8"`，因此已有的 `io{target, handler, mode}` 调用行为不变。

### `encode` 成员

- `io` 类型新增字符串成员 `encode`，可用 `"utf-8"`、`"gbk"` 等 Python 支持的编码名，默认 `"utf-8"`。
- 文本模式下，文件的 `<<` 写入与 `>>` 读取都使用 `encode` 指定的编码；未知编码名报 `io_error`。控制台目标仍使用宿主标准流。
- `encode` 与 `target` / `mode` / `handler` 一样是常量成员，只能在构造时指定，构造后修改报 `attribute_error`。

### 二进制模式

- `encode` 为空串 `""` 时进入二进制模式：`<<` 的右值必须是 `integer`，按 **8 字节大端补码**写入文件；`>>` 每次读 8 字节还原为整数。
- 整数范围 `-2^63` 到 `2^63 - 1`，负数按补码写入。非整数报 `type_error`，越界报 `value_error`，短读报 `io_error`。
- 二进制模式下 `handler` 不参与处理，且只支持文件目标； `"console"` 目标报 `io_error`。

```tanex script
*** f = io{"data.bin", none, write, ""};
f << 1;
f << -1;

*** r = io{"data.bin", none, read, ""};
r >> * value;   # 依次得到 1、-1 #;
```

---

## Tanex Script 0.17.0 — 类型继承表 `parents`、多继承、类型匹配与匹配器

> **兼容性**：MAJOR（含一处破坏性变更）。新增定类声明注解的匹配器语法、类型 `match` 特殊成员与 `match_value` / `matcher_of` 内置函数；`Type(...)` 的语义由「构造/转换」改为「匹配检查」，旧的 `Type(...)` 构造写法需改为 `Type{...}`。另一处行为变化：类型对象的 `==` / `!=` 改为按继承表匹配，`type_of(e) == error` 对错误子类型实例由假变真（依赖"精确类型相等"的判断需改为直接与该子类型比较）。

### 匹配器 `Type(...)`

- `类型名(候选值, 匹配参数...)` 是**匹配检查**，返回 `Boolean`（匹配 `true` / 不匹配 `false`），调用类型的 `match` 特殊成员。**构造统一用 `Type{...}`**：
  ```tanex script
  standard_output << integer(1);        # true #;
  standard_output << integer(1.5);     # false #;
  x = MyType{1, 2};                     # 构造（旧写法 MyType(1, 2) 不再构造）
  ```
- 特殊成员协议 `类型.match(self, matcher)`：`matcher` 为 `none` 时按精确类型检查，否则委托 `match_value` 处理嵌套 / 多类型匹配器。类型未定义 `match` 成员时回退为精确类型检查。
- 定类声明注解支持匹配器：`list(string)`、`list([string, integer])`、`list(list(string))`、`[string, list(integer)]`（多类型 / 多匹配器混用）。
  ```tanex script
  a: list(string) = ["Hello", 'World'];
  b: list([string, integer]) = ["x", 1];
  c: list(list(string)) = [["x"]];
  ```
- 内置辅助：`match_value(值, 匹配器)` 执行匹配判定；`matcher_of(类型, 参数...)` 在普通表达式中构造匹配器值（注解位置由编译器直接解析匹配器，无需调用）。
- 引导库为 `boolean`、`none_type`、`integer`、`number`、`string`、`address`、`dictionary`、`code`、`function_type`、`library`、`list` 补充 `match` 成员。
- 测试：新增 `tests/test_matcher.py`（30 项）。

### 继承表 `parents`

- `type_type{...}` 构造时把每个父类型的**地址**按实参顺序写入新类型的常量成员 `parents`，可直接读取、遍历、解引用：

```tanex script
*** base = type_type{};
*** child = type_type{base};

standard_output << child.parents.size;      # 1 #;
standard_output << (/child.parents[0] == base);  # true #;
```

- 无显式继承的 `type_type{}` 只隐式设置 `inherit = type_type`，`parents` 为空列表。
- `parents` 是常量成员：重新赋值报 `type_error: 常量成员不可修改`，`delete` 仍允许。
- 记录地址而非类型对象本身：类型对象按值传递后地址不变，匹配不会失效。

### 多继承与成员优先级

- `type_type{a, b}` 同时继承多个父类型；`inherit` 记录第一项，`parents` 记录全部。
- 成员冲突**按继承表靠前者优先**：`a` 与 `b` 同名成员取 `a` 的版本；子类型自身声明的成员优先级最高。
- 旧式写法 `Child.inherit = Parent` 同样合并成员并把父类型地址追加到 `parents`。
- 继承时跳过的固定字段新增 `parents`（其余仍为 `addable`、`external_read_only`、`inherit`、`readonly`、`sealed`、`closed`）。

### 类型匹配

- 两侧都是类型对象时，`==` 判断左侧是否为右侧本身或其后代（沿 `parents` 链递归，支持多级祖先），`!=` 取反；其余四个比较运算符仍按同一性。
- 匹配单向：`type_of a{} == b` 在 `a` 继承 `b` 时为真，`b == a` 为假。
- 错误类别判断因此可以跨层：`type_of(type_error{"x"}) == error` 与 `== projectile` 均为真。

### 同步改动

- `runtime/interpreter.py`：`_builtin_type_initialize` 支持多继承；新增 `_inherit_members`（靠前优先合并）、`_set_type_parents` / `_ensure_type_parents`（parents 常量成员，`list` 就绪前延迟建立）、`_type_matches`（按地址递归匹配）、`_object_address`；`_deep_copy` 对类型对象保持身份；`_compare` 中类型对象走继承匹配。
- `runtime/interpreter.py`：新增 `_check_const_member_write`，赋值路径拦截常量成员重绑定（`delete` 不受限）。
- 测试：新增回归用例 `tests/regression/cases/test_type_parents.tsuc`（18 项断言）。
- 文档：`reference/types.md` 3.2 / 3.4 / 3.5，`reference/errors.md`、`reference/operator_overloading.md`、`文档_第2部分_语言参考_词法语法优先级类型.md` 同步。

---

## Tanex Script 0.16.0 — CLI 产物路径与序列化选项

> **兼容性**：MINOR。Tanex Script 源码语法未变，旧程序照常运行；CLI 选项有调整，旧的 `-o=min` / `-o=standard` / `-o=tidy` 输出模式写法不再可用。

- `-o=<path>` / `--output=<path>`：由原来的"输出模式"改为编译产物路径。未指定时仍按输入路径推导（同名 `.tscc` 或目录旁同名 `.tscl`）；与 `-c -r` 组合时运行的是实际产物路径。`-i` 输入模式优先用 `-o=`，兼容旧的 `-f=` 写法。
- `-m=<format>` / `--mode=<format>`：新增产物格式选择，`bson` / `b`（默认，体积更小）或 `json` / `j`。
- `--omitted=<bool>`：新增 pos/注解剔除开关，沿用原 min 模式行为；真值为 `true` / `1` / `t` / `T`，假值为 `false` / `0` / `f` / `F`，默认假。
- CLI 不再暴露 `standard` / `tidy` 等旧模式名；Python API 改为 `compile_source(..., output_format, min_mode)`，并新增 `compile_ast(...)`。

---

## Tanex Script 0.15.0 — 新增定类声明，字符串插值改为 `${表达式}`

> **兼容性**：MINOR。旧代码照常运行，但行为区分两种：以 `${` 开头的串才插值，因此 `"hello [a]"` 这类旧写法不再插值，输出字面文本 `hello [a]`（原来是 `hello 42`）；需要插值处改写为 `"hello ${a}"`。方括号在字符串里重新成为普通字符，`"arr[0]"` 这类写法无需再转义。

### 插值符改回花括号（带 `$` 前缀）

- 插值符是 `${` 与 `}` 这一对：`"hello ${a}"` 等价于 `"hello " + a`；`"第 ${i} 项"` 等价于 `"第 " + i + " 项"`。
- `${` 与 `}` 不配对时整段按字面文本处理，不产生插入：`"${a"` 输出 `${a`，`"${"` 输出 `${`。这条规则取代了旧版「未配对 `]` 的裸 `[` 按普通字符处理」的退化规则。
- 花括号内仍是完整表达式，表达式内的构造、字典等花括号按深度配对，表达式内的字符串按引号整体跳过。
- 加 `$` 前缀的原因：花括号已被 `\N{字符名称}` 这类 Unicode 名称转义占用，加前缀后两者不再在同一串里抢花括号。
- 新增转义 `\$` 输出字面 `$`（`"\${a}"` 得到 `${a}`）；`\{` `\}` `\[` `\]` 继续输出对应字面字符，旧写法不受影响。
- 空表达式 `"${}"` 仍在编译期报错「插值表达式不能为空」。

### 同步改动

- `compile/parser/parser.py`：扫描器由方括号配对改为 `${` / `}` 配对；单引号串与双引号串共用同一套规则，重建字符串片段时沿用原引号。
- `compile/tokenizer/tokenizer.py`：`\$` 纳入合法单字符转义；`runtime/interpreter.py` 的转义解码同步。
- 测试：`tests/test_string_interpolation.py` 迁移到 `${}`，新增不配对退化、`\$`、单引号、嵌套花括号用例；`tests/test_string_escape.py`、`tests/test_number_literals.py`、`tests/test_repl_constants.py` 中的方括号插值用例一并改写。
- 文档：`reference/lexical.md` 与 `文档_第2部分_语言参考_词法语法优先级类型.md` 的转义表与插值小节。

### 新增定类声明（`名字 : 类型`）

- 语法：`[声明符] 标识符 : 类型 [= 表达式];`。声明符可为 `*`（普通变量，**省略即等价**）、`**`（引用）、`***`（常量）；类型为类型名或类型名列表 `[T1, T2]`。
- 例：`* my_var: integer = 1;`、`other_var: string = "123";`、`*** limit: integer = 100;`、`flexible: [integer, string] = 1;`。
- 语义：类型约束挂在**存储单元**上，声明后任何写入（直接赋值、复合赋值、经 `**` 引用写、经 `/地址` 写）都要命中声明类型，否则报「类型不匹配」。
- 类型**严格比较**：`integer` 与 `number` 不互认（`x: integer = 1.5` 报错），这一点与函数形参标注的宽松规则刻意不同。
- `** r: 类型 = 目标`：约束挂到**被指向的存储单元**；目标为解地址表达式时复用该单元，`** r: 类型;` 缺少目标直接报错。
- 同一单元重复声明同一组类型幂等；换成别的类型须先 `delete`。
- 兼容性：`:` 在此之前只作三目/字典/尝试的分隔符，没有任何合法语句以「标识符 `:`」开头，因此是纯增量，旧代码不受影响。
- 改动文件：`compile/parser/parser.py`（语句首识别与 `{...}` 探测）、`runtime/environment.py`（`storage_cell` 新增 `decl_types` / `decl_type_names` / `decl_name`）、`runtime/interpreter.py`（`typed_declaration` 求值与写入校验）、`runtime/repl.py`、`runtime/debugger.py`（静默语句判定）。
- 测试：新增 `tests/test_typed_declaration.py`（34 项）。
- 文档：`文档_第2部分_语言参考_词法语法优先级类型.md` 新增 2.2.3 节并顺延后续小节；`extending/values.md` 补充 `storage_cell` 字段。

---

## Tanex Script 0.14.0 — `error` 细分为十三个错误子类型，报错提示显示错误类型

> **兼容性**：MINOR。语法、关键字、运算符与优先级均未改动，旧代码照常运行：`error` 仍是所有错误的基类型，`e.what` 仍可取到消息。新增的类型只是 `error` 的子类型，运行时错误实例由 `error` 换成对应子类型；类型对象的 `==` 按继承表匹配（见 0.17.0），因此 `type_of(e) == error` 对子类型实例仍为真，`catch` 块判断大类时不受影响。

### 新增错误子类型

- `error` 之下新增十三个类型：`type_error`、`name_error`、`attribute_error`、`import_error`、`index_error`、`key_error`、`arg_error`、`value_error`、`arith_error`、`zero_division_error`、`control_error`、`io_error`、`keyboard_interrupt`，均继承 `error`，不定义新成员。
- 分类调整：成员不存在、不可读写、外部只读、常量成员不可修改改为 `attribute_error`（原为 `name_error`/`type_error`）；整数除法与取余的除数为 0 改为 `zero_division_error`（原为 `arith_error`），`arith_error` 只保留负指数这类算术定义域错误。
- `keyboard_interrupt`：Ctrl+C 在进入 `|` 尝试结构时被转成该类型实例，catch 块可接住做清理后继续，或在 `e.throw()` 后按运行时错误处理；外层没有 `|` 时仍由入口打印「已中断，正在退出」。
- `key_error` 供库与用户代码显式抛出；引导库 `dictionary.index` 对缺键仍返回 `none`，取值语义未变。
- 引导库自身抛错改用对应子类型：`list.slot` 越界抛 `index_error`，字符串比较与 `number`/`address`/`dictionary` 参数校验抛 `type_error`，`poly_function` 子句匹配失败与字典扁平格式数量为奇数抛 `arg_error`。
- 运行时错误按类别构造对应子类型，`|` 捕获后可用 `type_of(e)` 区分：

```tanex script
{ * x = [1, 2][5]; } | *e : {
    type_of(e) == index_error ? { standard_output << "越界"; } : { e.throw(); };
};
```

### Python 层 `tanex_script_error` 增加 `type`

- `tanex_script_error` 新增 `type` 字段，`runtime_error(message, ..., type = 'name_error')` 可标注类别；解释器每个抛错点都已标注，未分类的运行时错误为 `None`。
- 报错首行改为 `运行时错误（类型名）`，未分类时仍是 `运行时错误`：

```
·运行时错误（index_error）
  ·list: 下标越界
  ·文件: demo.tsuc
  ·位置: 第 1 行，第 13 列
```

- 顶层未被 `|` 捕获的 `<-` 抛出值不再显示内部信号 `<throw>`：按其所属错误子类型转成运行时错误，`what` 作为消息；抛出非错误值（如字符串）时直接显示该值。

### 同步改动

- 已重编译 `runtime/bootstrap.tscc`；新增 `tests/test_error_types.py`（22 项）覆盖类型继承、各类错误的捕获与显示、键盘中断与继承表匹配。
- 文档：`reference/errors.md`、`reference/types.md`、`builtins/index.md`、`文档_第4部分_Python_API参考.md`、`文档_第5部分_引导库内部规范.md` 同步。

---

## Tanex Script 0.13.0 — 字符串转义对齐 CPython，插值符改为方括号

> **兼容性**：MINOR（0.x 阶段用于破坏性语法调整）。字符串插值由 `{表达式}` 改为 `[表达式]`：旧写法 `"{a}"` 不再插值，而是字面文本 `{a}`；字符串里原本直接写的 `[`（如 `"arr[0]"`、`"[key, value]"`）现在会被当作插值起点，需改写为 `\[` `\]`。转义扩展为纯增量，旧转义写法不受影响。

### 字符串转义对齐 CPython

- 新增 `\a`、`\ooo`（八进制 1-3 位，≤ `0o377`）、`\xhh`、`\uxxxx`、`\Uxxxxxxxx`（≤ `10FFFF`）、`\N{字符名称}`，以及反斜杠加换行续行。
- `\N{名称}` 只接受 Unicode 名称库里的单个字符，命名序列（如 `LATIN SMALL LETTER A WITH MACRON AND GRAVE`）不受支持，与 CPython 一致。
- 双引号内现在也允许 `\'`。
- 与 CPython 的差异：CPython 对未知字符名称、越界八进制（`\777`）只给 `SyntaxWarning` 并照常产出结果；本语言没有警告通道，一律按无效转义在编译期报错，不会静默产出可疑字符。
- 定长十六进制转义必须写足位数（`\x` 两位、`\u` 四位、`\U` 八位），不足即报错并指出成因。

### 插值符由花括号改为方括号

- 解析器扫描 `[表达式]`，按方括号深度配对，表达式内可嵌套列表字面量与索引（如 `"a\[0\]=[a[0]]"`）。
- 新增转义 `\[` `\]` 输出字面方括号；`\{` `\}` 仍被接受，但已无必要。
- 改用方括号的原因：花括号已被 `\N{字符名称}` 这类 Unicode 名称转义占用，两套花括号语义挤在同一串里容易混淆。

### 同步改动

- 引导库与标准库不含插值用法；`bootstrap.tsuc` 的两处 `[key, value]` 文案与 `test_pyapi_more.tsuc` 的 `VAL=[1, 2]` 已改为 `\[` `\]`，输出文本不变。
- `文档/reference/lexical.md` 与语言参考补齐转义表，并首次写入字符串插值的正式规范（此前只在代码注释与测试中定义）。
- 测试：`tests/test_string_escape.py` 覆盖各转义形态与报错文案；`tests/test_string_interpolation.py` 迁移为方括号，新增嵌套方括号与 `\N{}` 共存用例。

---

## Tanex Script 0.12.0 — 数字字面量改为裸写、单引号改为字符串，新增反引号特殊数字与 `issue` 类型

> **兼容性**：MINOR（0.x 阶段用于破坏性语法调整）。旧代码中的 `'1.8'` 现在按字符串解析，作为数字参与运算会报错；需改为裸数字 `1.8`。`number` 类型、`integer` 类型与原有运算语义不变。

### 字面量写法调整

- `number` 字面量改为裸数字：`3.14`、`-2.5`、`0.0001`、`1_000.5_5`；不带小数点的裸数字仍是 `integer`。小数点前后必须各有至少一位数字，`.5` 与 `5.` 报错。
- 单引号改为字符串字面量：`'hello'`、`'it\'s'`，与双引号字符串等价；单引号内不允许真实换行，换行写 `\n`。新增转义 `\'`。
- 新增反引号特殊数字字面量：`` `0x9178` ``（十六进制）、`` `0b1010` ``（二进制）、`` `0o17` ``（八进制）、`` `0d123` ``（十进制）得到 `integer`；`` `1e8` ``、`` `1.25e-3` ``（科学计数法）按十进制数位展开得到 `number`。支持前置 `+`/`-`；`0a` 无意义，编译期报错。
- 反引号内只接受单个特殊数字文本；需要加减时把运算符写在反引号外，如 `` `1e8` + 5 ``。

### 新增 `issue` 类型

- 类型层级调整为 `projectile → issue → {error, warning}`，`exit` 仍直接继承 `projectile`。
- `issue = type_type{projectile}`，定义 `what` 与 `initialize`，是 `error` 与 `warning` 的公共父类型；`<- issue{...}` 可正常抛出并被 `|` 捕获。
- `error`、`warning` 改为 `type_type{issue}`，只声明继承，不再各自定义 `initialize` 与 `what`；`what` 的默认值、只读保护统一由 `issue` 提供。
- `bootstrap.tsuc` 的 `public` 名单加入 `issue`，只读名单补 `issue.readonly`；重新编译 `bootstrap.tscc`。

### 同步改动

- 词法规范、语言参考、教程、附录与示例中的数字写法统一改为新语法，并补充单引号字符串与反引号特殊数字的说明。
- 错误处理与类型参考文档同步新的 `issue` 层级与成员表。
- 新增 `tests/test_number_literals.py`，覆盖裸小数、单引号字符串、进制前缀与科学计数法及对应报错；`tests/test_projectile_exit.py` 更新继承断言并新增 `issue` 抛出用例。
- 全量测试通过：420 passed。

---

## Tanex Script 0.11.2 — 版本体系改为 0.x Alpha，编译期同名检查严格化

> **兼容性**：PATCH。语言语法未改动，旧程序在新解释器上照常运行。本次把版本体系调整为 `0.x`（Alpha 内测），并统一核心、文档与打包器的版本标识。

### 版本体系调整
- 版本号由 `1.11.1` 调整为 `0.11.2`：`0.x` 表示 Alpha 内测阶段（对应此前的 `Beta-1.2.x` / `Beta-1.11.x` 记法）。核心 `main.py`、文档与打包器（`packager.py` / `installer.py`）的版本标识现已统一。
- 语言语法自 1.5.0 起冻结，0.x 仅为发布阶段的标识，不代表语法回到未冻结状态。

### 编译期改动
- `compile_folder` 的同名检查不再豁免"同名 `.tscc` 是 `.tsuc` 的编译产物"：目录内同基名的 `.tsuc` / `.tscc` 一律报错，与运行时导入的判定标准统一。
- 编译目录只在内存编译、把产物直接打包进 `.tscl`，不会在源码目录写回 `.tscc`，因此可对同一目录反复编译。
- 清理了 `standard_src/` 下 20 个历史 `.tscc` 产物；`library/standard.tscl` 重新打包，内容不变（仍为 21 个块）。

---

## Tanex Script 1.11.0 — 库级配置与可见性分层

> **兼容性**：MINOR。新增可选 `config.tsuc` 与库级 `library_*` 配置，语言语法未改动；未放配置文件的库行为完全不变。

### 库级配置 `config.tsuc`

库可放一个可选配置文件，提供**库级**设置，声明加 `library_` 前缀。可见性分三层：库级 `library_public` 过滤**文件**（哪些文件对外挂载）、文件级 `public` / `__all__` 过滤文件里的**标识符**、类型内 `readonly` 等过滤类型对象的**成员访问权**。

- `library_public = [<文件路径列表>]`：列出的文件对外挂载并提升符号；未列出的文件是库内依赖，只供库内引用，不对外暴露。
- 配置文件自身用 `public = []`，其 `library_*` 标识符不对外公开；`main` 块始终作为库根加载，不受过滤。
- 查找规则与 `main` 一致：同层多候选（`.tsuc`/`.tscc`/`.tscl`/目录）报错，唯一候选是目录则递归到最深层；编译时统一写成产物里的 `/config.tscc` 块。

### standard 库的变化

- `maths` 通过 py-api 引入 `maths_extended` 的 Python 后端，新增 `unary` / `sine` / `cosine` / `tangent` / `logarithm` / `exponential` / `floor` / `ceil` / `round_number` / `hypotenuse` / `maths_constant` 11 个导出。
- `maths_extended` 未列入 `standard` 的 `library_public`，对外隐藏（`std.maths_extended` 不可访问），其能力由 `std.maths` 提供。
- 新增 `tests/test_library_config.py`（9 项）；全量 362 passed。

---

## Tanex Script 1.10.0 — 标准库扩展：系统能力、正则与测试框架

> **兼容性**：MINOR。全部为新增模块与内部原语，语言语法未改动，1.9.x 代码照常运行。

### 新增标准库模块（11 个）

`standard` 包新增下列模块，均可用 `import "standard/<模块>" = *别名;` 引入，也可用 `std.<模块>.<函数>` 访问：

| 模块 | 导出数 | 能力 |
|------|--------|------|
| `file_system` | 23 | 文件读写、目录遍历、复制/移动/删除、路径处理 |
| `time` | 8 | 时间戳、毫秒、睡眠、格式化与解析、UTC |
| `network` | 6 | HTTP 请求、URL/查询串编解码 |
| `security` | 7 | SHA/HMAC、安全随机、常量时间比较、UUID |
| `unicode` | 11 | UTF 编解码、Unicode 大小写/分类/规范化 |
| `regular_expression` | 8 | 正则搜索/匹配/替换/分割/转义 |
| `maths_extended` | 12 | 超越函数、取整、四舍五入、常量 |
| `concurrency` | 4 | CPU 核数、线程信息、并行映射 |
| `text` | 12 | 纯 Tanex 实现的文本工具与数值转换 |
| `serialization` | 5 | CSV / URL 序列化 |
| `test` | 9 | 类 pytest 断言、用例运行与报告 |

命名一律 snake_case 英文全拼：`file_system` / `regular_expression` / `maths_extended` 等。受标识符不能含数字的限制，`uuid4` → `uuid`、`utf8_encode/decode` → `utf_encode/utf_decode`、`i18n` → `unicode`；为避免与 `standard` 顶层名 `match` / `constant` 冲突，正则的 `match` 导出名为 `match_pattern`、扩展数学的 `constant` 导出名为 `maths_constant`。

### 实现结构

- 除 `text` / `serialization` 的 CSV 部分为纯 Tanex Script 外，各模块是薄包装层，统一经新增内部原语 `_system_call` 调用 Python 后端 `runtime/system_api.py`（单一调度表，集中转换与错误边界）。
- `parallel_map` 会保留 callable 参数不转 Python，由后端回调解释器执行。
- 新增 `library/standard/<模块>.tscc` 薄别名入口；别名内部使用 `standard_library_root` 作为库句柄，避免与用户代码的 `std` 冲突。

### 修复

- `number` 跨 Python 边界改用 `Decimal` 计算，避免 2.345 被浮点除误差变成 2.344999…，导致 `round_number` 得 2.34；四舍五入改为 `ROUND_HALF_UP`。
- 明确 `?` 的优先级高于 `||`：`a || b ? {...} : {}` 只判断 `b`，新模块中已改为先算布尔变量再做三元判断。

### 同步

- `library/standard.tscl` 重新打包为 20 个块。
- 新增 `tests/test_standard_expansion.py`（11 项）；全量测试 344 passed。

---

## 1.9.1（版本待评审）— 字符串无效转义改为编译错误

> **⚠ 行为变更**：本项使 `"standard\maths"` 一类写法改为编译错误。按 AGENTS.md 的版本判定规则，正式发布前需经语法解冻评审并确定最终版本号（可能需升为 2.0.0）。此处暂记为 1.9.1 占位。

### 变更

- 字符串字面量中的 `\` 只允许后接 `n` / `t` / `r` / `b` / `f` / `v` / `\` / `"` / `{` / `}`。其它字符（如 `\m`、`\U`、`\1`）现在是 Tanex 编译错误，提示「无效的字符串转义序列 "\m"；若需要字面反斜杠，请写成 "\\m"」。
- 运行时不再用 Python `eval` 求值字符串字面量，改为解释器自行解析转义，彻底消除 Python 的 `SyntaxWarning: invalid escape sequence` 噪声。
- 字面反斜杠写法：`"standard\\maths"` 得到 `standard\maths`；数字字面量 `'...'` 不受影响。
- 修改文件：`compile/tokenizer/tokenizer.py`、`runtime/interpreter.py`、`文档/reference/lexical.md`、`文档/文档_第2部分_语言参考_词法语法优先级类型.md`；新增 `tests/test_string_escape.py`（15 项）。

### 字面反斜杠写法

`"standard\\maths"` 得到 `standard\maths`；`\n` / `\t` / `\"` / `\\` 为合法转义，`\{` / `\}` 仍为字符串插值的字面花括号转义。

---

## Tanex Script 1.9.0 — 补齐标准库承诺的规范化 API

> **兼容性**：MINOR。全部为新增库函数与内部辅助，旧代码（含 `output` / `print_line` / `filter` / `find` / `length_of` / `concatenate`）照常运行；语言语法未改动。

### 新增标准库导出

`standard` 模块新增 31 个 snake_case 英文全拼导出，命名不再依赖缩写或大驼峰别名：

- 字符串：`to_string`、`string_length`、`string_substring`、`string_split`、`string_join`、`string_upper`、`string_lower`、`string_concatenate`。
- 列表：`list_map`、`list_filter`、`list_reduce`、`list_find`、`list_reverse`、`list_slice`、`list_contains`、`list_sort`、`list_length`、`list_concatenate`。
- 输入：`standard_input`、`read_line`、`read_all`。
- 反射：`type_name`、`members_of`、`has_member`、`get_member`。
- 控制流辅助：`times`、`until`、`retry`。
- 函数式工具：`identity`、`constant`、`pipe`。

旧名 `filter` / `find` / `length_of` / `reverse_list` / `concatenate` 全部保留；`list_filter` / `list_find` 等新名采用「列表在前、函数在后」的统一参数顺序，`string_concatenate` / `list_concatenate` 取代文档里带缩写的 `string_concat` / `list_concat`。

### 解释器内部辅助

新增 6 个仅供标准库调用、不进入任何 `public` 列表的内部原语：`_convert_to_string`、`_reflect_type_name`、`_reflect_member_names`、`_reflect_has_member`、`_reflect_get_member`、`_read_standard_input_all`。它们补齐库层无法直接完成的任意值转字符串、成员反射、类型名读取与控制台整段读取；不改变任何语法规则。

### 同步

- `standard_src/main.tsuc` 与 `standard_src/main.tscc` 已更新，`library/standard.tscl` 已重新打包。
- 新增 `tests/test_standard_library_api.py`（8 项）覆盖上述 API，包含 stdin 的 `read_line` / `read_all` 用例。

---

## Tanex Script 1.8.2 — 修复 random 子库状态与访问

> **兼容性**：PATCH。`import "standard/random" = *r;` 的全部公开接口保持可用，`std.random.<成员>` 子库访问由不可用修为可用。

### 修复

- `random` / `set_seed` 改用列表包装内部状态，修复函数内重新绑定名字时右侧读到未初始化局部单元、导致「类型不支持运算: *」的问题；`set_seed` 现在真正生效，同一种子可复现同序列。
- `shuffle` 改用 `list{source}` 与 `index_set`，不再依赖需库根作用域的 `~clone_list` / `~node_set`，独立引入 `standard/random` 时可用。
- `runtime/interpreter.py`：库加载时，与顶层子库同名的声明不再提升到库根覆盖子库句柄，`std.random.random_integer(...)` 等访问恢复正常。
- `standard_src/random.tsuc` 与 `library/standard.tscl` 已同步重编译。
- `tests/test_standard_submodule_import.py` 扩至 12 项，新增种子复现、shuffle、子库访问用例。

---

## Tanex Script 1.8.1 — 修复 `standard/<子模块>` 路径导入

> **兼容性**：PATCH，仅修复无法按路径引入标准库子模块的问题；原有 `import "standard" = *std;` / `-> "standard/container";` 写法照常运行。

### 修复

- `import "standard/maths" = *math;` 与 `-> "standard/maths";` 不再报「无法找到导入目标」。
- 为 `standard.tscl` 中的各子库补齐薄别名入口：`bit` / `container` / `encoding/ascii` / `encoding/base_sixty_four` / `json` / `maths` / `numeral_system` / `random`，统一通过 `standard/<子模块>` 路径引入。
- `standard/container` 别名同步补齐新增的 13 个容器类型。
- `standard/random` 别名直接使用编译块，绕开 `std.random` 与模块内同名函数的遮蔽（该遮蔽为既有问题，本次不改语义）。
- 新增 `tests/test_standard_submodule_import.py`（8 项）覆盖命名导入、展开导入与公开成员。

---

## Tanex Script 1.8.0 — 连续存储 list 与 standard/container

> **兼容性**：旧代码中的 `list{}`、`[a, b]`、`append` / `index` / `size` 等用法照常运行；原链表实现改名 `linked_list` 并迁到标准库 `standard/container` 模块。按语义化版本记为 MINOR。

### `list` 改为连续存储（类 C 数组 + vector 式扩容）

- 内部结构由 `head/tail/list_node` 链表改为 `data`（连续空间首地址）、`size`、`capacity`。
- `list{& N}` 预分配 N 个连续槽位（size 为 0）；省略参数默认预分配 8 个槽位；传入另一个 list 则复制其元素。
- `append` 在容量不足时自动按 2 倍扩容并复制原元素；新增 `reserve` / `pop` / `clear` / `empty` / `front` / `back` 等 vector 风格方法。
- `list[i]` 与 `list.index(i)` 通过 `address.next(i)` 直接定位存储单元，索引由 O(n) 变为 O(1)；`list[i] = v` 同步写回该单元。
- 保留 `size`、`append`、`index`、`index_set`、`delete_end`、`addition`、`multiply`、`string` 等原有成员。

### 链表实现位于 `standard/container`

- `linked_list` / `linked_list_node` 作为 `standard/container` 模块提供。
- 两种访问方式：`-> "standard/container"` 展开，或 `import "standard" = *std;` 后用 `std.container.linked_list`。
- 引导库中不再存在 `list_node`；需要链表语义时请显式引入该模块。

### 实现与产物

- `runtime/interpreter.py`：新增内部 `alloc_space` 辅助、连续建表路径、下标地址槽位读写，`_list_to_py` 同时兼容新 list 与迁出的 linked_list。
- `runtime/bootstrap.tsuc` / `bootstrap.tscc`：重写 list，dictionary 与 public/readonly 名单同步更新。
- `standard_src/container.tsuc`、`library/standard/container.tscc`、`library/standard.tscl`：新增模块与入口。
- 新增 `tests/test_contiguous_list.py`（9 项）；全量测试通过。

---

## Tanex Script 1.7.0 — 引导库类型外部只读与 delete 钩子改名

> **破坏性变更**：`delete` 触发的特殊成员为 `free`。版本号按语义化版本记为 MINOR。

### `delete` 特殊成员改名：`renounce` → `free`

- `delete x` / `delete a.b` / `delete arr[0]` 触发的特殊成员现为 `free`。
- 声明写法：`*** box.free = [**self] => { ... };`，在删除时被调用以执行"删全"逻辑。
- `delete` 解绑标识符时调用 `free` 钩子。

### 引导库类型文件级只读

- 引导库全部内建类型（`list`、`string`、`integer`、`number`、`dictionary` 等）现通过类型自身的 `readonly` 名单声明保护。
- 外部文件不可改写这些类型的方法成员（如 `list.append`、`string.index`），也不可改写 `readonly` 名单本身来绕过保护，报错"成员外部只读"。
- 实例的数据成员（如 `list` 实例的 `head`）仍可正常写入。
- 用户在本文件定义的子类型仍可覆盖从引导类型继承的方法（如 `type_type{exit}` 后重写 `initialize`）。

---

## Tanex Script 1.6.0 — 可投出值层级与静默退出

> **兼容性新增**：不改动 `<-` 语法与"任意值可抛"的既有行为，`error` / `warning` 名称与 `what` 成员保持不变。

### 新增 `projectile` 基类型

- 引导库新增 `projectile = type_type{}`，只定义 `throw()`（等价 `<- self;`），不定义 `what`。
- `error`、`warning` 改为继承 `projectile`，并各自定义自己的 `what`；`throw()` 由父类型继承。

### 新增 `exit` 类型

- `exit` 继承 `projectile`，成员 `exit_code` 为整数退出码，构造默认 `0`（`exit{}`）。
- `<- exit{n};` 与 `exit{n}.throw();` 等价：**不打印错误或警告**、**不可被 `|` 尝试结构捕获**，进程立即以 `n` 退出。
- 脚本模式、内联代码 `-t`、交互式 REPL 均适用；在 REPL 中同时结束循环并把 `exit_code` 作为进程退出码。
- `exit` 的子类型同样按自身 `exit_code` 退出。

### 实现与产物

- `runtime/values.py` 新增 `exit_signal`；`interpreter.py` 的 `<-` 分支识别 `exit` 家族实例并抛出该信号（`|` 只捕获 `throw_signal` / `runtime_error`）。
- `main.py`、`runtime/main.py`、`runtime/repl.py` 静默按退出码收尾。
- 已重新编译 `runtime/bootstrap.tscc`（运行时只加载 `.tscc`）；`public` 名单加入 `projectile`、`exit`。
- 新增测试 `tests/test_projectile_exit.py`；全量测试通过。

## 近期修订（2026-11）— 实现与文档对齐

> 以下为语法冻结后的实现修正与行为明确化，含一处运算符移除，请注意兼容性。

### 移除 `===` 网络运算符

- `===` 原为实验性 TCP 网关 JSON 收发运算符，已从词法、语法、运行时三处移除；对应核心文档《网络运算符 ===.md》已删除。
- **兼容性**：源码中使用 `===` 现在会在编译期报「意外的标记」；请改用标准库或 Python API 实现网络访问。
- 注意：`->` 才是展开运算符，与 `===` 无关。

### 标识符重声明规则

- 标识符一经 `*`/`**`/`***` 显式声明，不得换种类重新声明，必须先 `delete` 解绑再声明。
- `*a` 之后再次 `*a`（取地址）仍然合法，不会改变声明种类。

### 标准库行为明确化

| 函数/类型 | 变更 |
|-----------|------|
| `Number` 除法 | 截断到小数点后 3 位（不四舍五入），替换旧的 10 位实现；已重编译 `bootstrap.tscc` |
| `bit_not` | 明确为最小位宽补码；`n=0` 返回 1 |
| `power_integer` | 改为 O(log exp) 二分快速幂，替换线性递归 |
| `ascii_encode` | 字符码超出 0-255 报错，不再产生非法字节 |
| `base_sixty_four_decode` | 遇非法 Base64 字符报错，不再静默跳过 |

> 修改 `standard_src/*.tsuc` 后须重新编译 `library/standard.tscl`；运行时只加载 `.tscc`/`.tscl`，不加载 `.tsuc`。

---

## Tanex Script 1.5.0 (2025-01-15) — 基线版本

> **语法冻结版本** — 此后不再变更语言语法，仅修复文档、补充示例、性能优化、标准库增量。

### 新增特性

#### 语言核心
- **语法统一化**：所有控制结构（`if`、`for`、`while`、`cycle`、错误处理）均为函数调用形式，无特殊关键字语法
- **代码块一等公民**：`{...}` 产生 `code` 类型值，可赋值、传参、存储、动态构造
- **运算符重载协议**：通过类型特殊成员（`addition`、`greater`、`string`、`index`、`include` 等 28 个槽位）自定义 30+ 运算符行为
- **显式地址与引用语义**：`/` 取地址、`*` 解地址、`**` 引用声明、`***` 常量声明、`&`/`&&`/`&&&` 连续声明
- **精确十进制数值**：`Number` 类型内部 `front/back` 表示，无浮点误差
- **注解系统**：`@ ident # content #;` 编译期收集、运行时 `??` 读取、库隔离空间
- **模块系统**：`import`/`->` 表达式符号，支持静态预编译与动态运行时加载双模式

#### 类型系统
- **三大类型分类**：原类型(`integer`)、基类型(`type_type`)、复合类型(7 种内置 + 用户自定义)
- **元类型机制**：`type_type` 自身继承自身，所有类型为其实例
- **继承与成员复制**：`inherit` 指向父类型，全量复制成员（跳过 `addable`/`external_read_only`/`inherit`）
- **真值判定协议**：`Integer` 非零为真、实例调用 `boolean` 特殊成员、其余默认真
- **比较兜底链**：直接特殊成员 → 组合兜底 → `compare` 三路比较 → 对象同一性兜底

#### 标准库（8 个模块）
| 模块 | 导出数量 | 核心功能 |
|------|----------|----------|
| `standard` | 20+ | 类型构造辅助、基础算术、字符串/列表操作、I/O封装、反射、控制流辅助、函数式工具 |
| `maths` | 25 | 数学函数(gcd/lcm/素数/阶乘/幂/平方根/斐波那契/组合数)、常量(π/e/√2) |
| `numeral_system` | 10 | 2/8/10/16 进制互转 |
| `encoding.ascii` | 14 | ASCII 编解码、字符分类、大小写转换 |
| `encoding.base_sixty_four` | 2 | Base64 编解码 (RFC 4648) |
| `json` | 2 | JSON 序列化/反序列化 (支持 Integer/Number/String/Boolean/None/List/Dictionary) |
| `random` | 7 | LCG 随机数生成器、种子设置、多种分布采样、洗牌 |
| `bit` | 8 | 位运算(AND/OR/XOR/NOT/左移/右移)、二进制↔十进制转换 |

#### 运行时与工具链
- **编译产物**：`.tscc` (JSON AST)、`.tscl` (二进制库打包)
- **引导库**：`bootstrap.tsuc` → `bootstrap.tscc`，启动时最先加载填充核心类型
- **Python API**：解释器嵌入、编译器调用、值模型操作、地址空间/作用域管理、模块加载器、注解系统、错误诊断
- **REPL**：交互模式、内置常量(`path`/`program_path`/`args`)、多行输入支持

---

### 行为变更（对比设计草案）

| 项目 | 变更前 | 变更后 | 影响 |
|------|--------|--------|------|
| `continue` 拼写 | `continue` | `contiune` | 保留历史拼写，避免与保留字冲突 |
| 整除运算符 | `//` | `\` | 避免与注释冲突，`\` 非续行符 |
| 逻辑与/或关键字 | 无 | `and`/`or`/`not`/`is` 别名 | 词法阶段自动转为 `&&`/`||`/`!`/`==` |
| `import` 与 `->` 语义 | 统一 | 分离 | `import` 生成句柄隔离命名空间，`->` 直接展开 |
| 库注解 | 合并到全局 | 隔离空间 | 跨库读取需 `?? lib.member` |

---

### 已知限制与待确认项

| 项 | 状态 | 说明 |
|----|------|------|
| `Number` 除法精度策略 | `已确定：小数点后 3 位` | 当前实现截断到小数点后 3 位精度，已在 bootstrap.tsuc 中实现并文档化 |
| `bootstrap.tscc` 版本字段位置 | `[待确认]` | 编译产物顶层或元数据中 |
| `shuffle` 内部依赖公开性 | `已确定：内部辅助函数，不公开` | `~clone_list`、`~node_set` 为内部辅助，不在 public 列表中 |
| `bit_not` 位宽语义 | `已确定：最小位宽补码` | 明确为最小位宽补码语义，已修正代码与文档 |
| JSON 解析错误格式 | `已确定：标准 error 处理` | 已在 json.tsuc 中实现标准 error 抛出 |
| 标准输入具体实现 | `已确定：sys.stdin.readline()` | 已在 interpreter.py 中实现，读取一行并去除换行符 |

---

## 计划中：Tanex Script 1.1.0 (2026-03-XX)

### 新增标准库模块
- `encoding.utf8` — UTF-8 编解码、Unicode 规范化
- `http` — HTTP 客户端/服务端基础设施
- `file_system` — 文件系统操作(读/写/列目录/监视)
- `time` — 时间戳、格式化、睡眠、定时器

### 改进
- 解释器性能优化（字节码缓存、内联缓存）
- 错误信息格式标准化（错误码+位置+代码片段）
- `random` 算法升级（xoshiro256++ 替代 LCG）
- `bit_not` 修复位宽 Bug (已完成)

### 文档
- 补充所有 `[待确认]` 项
- 新增专题指南：异步模式(基于代码块)、DSL 构建、测试框架

---

## 计划中：Tanex Script 2.0.0 (TBD) — 破坏性变更预警

> 以下为**探讨中**特性，不承诺纳入。

| 领域 | 可能变更 |
|------|----------|
| 静态类型注解 | 可选类型注解语法 `*name: Type` |
| 模块版本锁定 | `import "lib@1.2.3"` 语义版本解析 |
| 并发原语 | `spawn`、`channel`、`select` 基于代码块 |
| 模式匹配 | `match expr { pat => body }` 表达式 |

---

## 版本号规则

遵循语义化版本 `MAJOR.MINOR.PATCH`：

- **MAJOR**：语法/核心语义破坏性变更（需语法解冻评审）
- **MINOR**：向后兼容新增功能（标准库模块、内置函数、性能优化）
- **PATCH**：仅修复 Bug、文档勘误、示例补充

---

> **维护承诺**：1.x 系列保证语法稳定、语义兼容。所有破坏性变更仅在 2.0.0+ 且经核心团队评审通过。