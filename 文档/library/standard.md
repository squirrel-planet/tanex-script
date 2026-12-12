# `standard` 核心扩展模块

<!-- 实现对照说明 -->
> **实现对照（1.11.1 校正）**：本页逐条目规范已按 `核心/standard_src/main.tsuc` 的真实实现重写，`public` 清单与正文一一对应。
>
> - 导出共 55 个，`*** public` 声明即唯一事实来源。
> - 历史改名：`print` → `output`、`println` → `print_line`、`string_concat` → `string_concatenate`、`list_concat` → `list_concatenate`；`length_of` / `filter` / `find` / `reverse_list` / `concatenate` 保留。
> - 不存在大驼峰类型构造器：`Integer` / `Number` 等请直接用语言自带的 `integer` / `number` / `string` / `boolean` / `list` / `code` / `dictionary`。
> - `poly_function` 是引导库类型，不属于本模块导出（此前误列在 `public` 中，已移除）。
> - 未实现：`with_*` / `process`（见 `可能的更新TODO.md` 第四节）。`string_trim` / `string_replace` 由 `std.text.trim` / `std.text.replace` 提供，`to_number` 由 `std.text.to_number` 提供。
> - 数学函数（`abs` / `sign` / `min` / `max` / `clamp`）在 `maths` 模块，`standard` 不导出。
> - 1.10.0 新增 11 个扩展模块，详见 [扩展模块参考](expansion.md)。


> **导入**：`import "standard" = *std;`
> **来源**：引导库扩展，提供开箱即用的基础设施

---

## 模块概述

`standard` 是语言内置的基础功能集合，在引导库 `bootstrap.tsuc` 之上进一步封装的常用工具函数、类型构造辅助、I/O 封装、反射/内省接口。设计意图：减少用户重复造轮子，提供统一的基础 API。

**依赖**：仅依赖引导库核心类型（无外部依赖）。

---

## 导出列表 (`public`)

```tanex script
*** public = [
    # 输出与控制流 #;
    "output", "print_line", "for", "while", "if", "cycle", "try",
    # 字符串与列表基础 #;
    "length_of", "reverse_string", "reverse_list", "clone_list", "concatenate",
    # 列表遍历与函数式基础 #;
    "range", "for_each", "filter", "any", "all", "find", "node_set",
    # 类型谓词与分派 #;
    "is_nan", "is_infinity", "is_none", "is_zero", "match",
    # 字符串规范化 API #;
    "to_string", "string_length", "string_substring", "string_split", "string_join",
    "string_upper", "string_lower", "string_concatenate",
    # 列表规范化 API #;
    "list_map", "list_filter", "list_reduce", "list_find", "list_reverse",
    "list_slice", "list_contains", "list_sort", "list_length", "list_concatenate",
    # 输入 #;
    "standard_input", "read_line", "read_all",
    # 反射/内省 #;
    "type_name", "members_of", "has_member", "get_member",
    # 控制流辅助与函数式工具 #;
    "times", "until", "retry", "identity", "constant", "pipe"
];
```

共 55 个导出。`poly_function` 是引导库类型（全局可用），不在本模块导出，见下文「关于 `poly_function`」。

---

## 逐条目规范

> 本节的 `std` 指 `import "standard" = *std;` 得到的库句柄。控制流函数（`for`/`while`/`if`/`cycle`/`try`）同时可用 `-> "standard";` 展开后直接调用。

### 输出

#### `output` — 输出一个值

> **签名**：`*** output = [*value, [*integer_is_unicode, boolean, true]] => { ... }`
> **参数**：`value`(任意可转字符串的值)；`integer_is_unicode`(`Boolean`，默认 `true`)
> **行为**：`integer_is_unicode` 为 `true` 时整数按 Unicode 码点输出（`65` 输出 `A`），为 `false` 时按十进制逐位输出（`65` 输出 `65`）
> **返回值**：`none`
> **示例**：
```tanex script
std.output(65);            # => A #;
std.output(65, false);     # => 65 #;
```

---

#### `print_line` — 输出并换行

> **签名**：`*** print_line = [*value, [*integer_is_unicode, boolean, true]] => { ... }`
> **说明**：`output` 之后再写一个换行码点 `10`
> **示例**：
```tanex script
std.print_line("hello");
std.print_line(65, false);   # => 65 #;
```

---

#### `standard_input` / `read_line` / `read_all` — 标准输入

> **`standard_input`**：`io{"console", none, "r"}`，可直接用 `>>` 读入一行
> **`read_line()`**：读一行（返回 `String`，不含换行）
> **`read_all()`**：读到 EOF（返回 `String`）
> **示例**：
```tanex script
* line = std.read_line();
* whole = std.read_all();
```

---

### 控制流

> 控制流是普通函数调用，**不是** C 风格语句：`if(条件, { ... }, { ... })`、`for(*x, 列表, { ... })` 这类写法才合法，`if (条件) { }` 一律编译错误。

#### `for` — 遍历可遍历值

> **签名**：`*** for = [[*var, address], [*for_list, list], [*for_code, code]] => { ... }`
> **参数**：`*var`（循环变量，用 `*名字` 传入地址）、`for_list`(`List`)、`for_code`(`Code`)
> **返回值**：`none`
> **示例**：
```tanex script
std.for(*item, [1, 2, 3], {
    std.print_line(item, false);
});
```

---

#### `while` — 条件循环

> **签名**：`*** while = [[*conditions, [code, function_type, boolean]], [*while_code, [code, function_type], {}]] => { ... }`
> **参数**：`conditions`（代码块或返回布尔值的函数）、`while_code`（循环体）
> **说明**：等价于 `conditions $$ while_code`；条件在每次迭代前求值
> **示例**：
```tanex script
* index = 0;
std.while({ return index < 3; }, {
    std.print_line(index, false);
    index += 1;
});
```

---

#### `if` — 分支

> **签名**：`*** if = [[*conditions, [code, function_type, boolean]], [*if_code, [code, function_type]], [*else_code, [code, function_type]]] => { ... }`
> **参数**：`conditions`（代码块或布尔值）、`if_code`、`else_code`
> **注意**：分支内的 `return` 只从该代码块返回；需要向外返回时用三目表达式 `cond ? a : b`
> **示例**：
```tanex script
std.if(1 > 0, { std.print_line("yes"); }, { std.print_line("no"); });
```

---

#### `cycle` — 重复执行固定次数

> **签名**：`*** cycle = [[*cycle_number, [number, integer]], [*cycle_code, [code, function_type]]] => { ... }`
> **参数**：`cycle_number`(`Integer`)、`cycle_code`
> **示例**：
```tanex script
std.cycle(2, { std.print_line("tick"); });
```

---

#### `try` — 捕获错误的执行

> **签名**：`*** try = [[*try_code, [code, function_type]], [*err_addr, address], [*err_code, [code, function_type]], [*else_code, [code, function_type]]] => { ... }`
> **参数**：`try_code`、`*err`（错误变量，用 `*名字` 传入地址）、`err_code`（出错时执行）、`else_code`（成功时执行）
> **等价写法**：`try_code() | err : { err_code(); } : { else_code(); }`
> **示例**：
```tanex script
std.try(
    { <- error{"boom"}; },
    *caught,
    { std.print_line("出错了"); },
    { std.print_line("正常"); }
);
```

---

#### `match` — 按条件分派单个值

> **签名**：`*** match = [[*value], [*match_dict, dictionary], [*else, [code, function_type], { return none; }]] => { ... }`
> **参数**：`value`；`match_dict`（键为条件函数/代码块，值为命中后的动作）；`else`（兜底，可省略，缺省返回 `none`）
> **返回值**：命中分支的返回值
> **注意**：字典遍历顺序与哈希桶序一致，多个条件同时为真时命中顺序不确定，条件应互斥
> **示例**：
```tanex script
std.match(1, {
    [*x] => { return x > 5; }: { return "big"; }
}, { return "small"; });     # => small #;
```

---

### 字符串与列表基础

| 函数 | 签名 | 说明 |
|------|------|------|
| `length_of(value)` | `[*value]` | 字符串按码点计数、列表按元素计数 |
| `reverse_string(text)` | `[*text]` | 返回反转后的新字符串 |
| `reverse_list(source)` | `[*source]` | 返回反转后的新列表 |
| `clone_list(source)` | `[*source]` | 浅拷贝一个新列表 |
| `concatenate(first, second)` | `[*first, *second]` | 等价 `first + second`（字符串或列表） |
| `range(start, end, step)` | `[*start, [*end, integer, -1], [*step, integer, 1]]` | 整数序列；`range(3)` 即 `0..2`；`start > end` 时按 `step` 递减；`step <= 0` 报错 |
| `for_each(function, source)` | `[*function, *source]` | 对每个元素调用一次 |
| `filter(function, source)` | `[*function, *source]` | 收集判定为真的元素 |
| `any(function, source)` | `[*function, *source]` | 任一为真即 `true`（短路） |
| `all(function, source)` | `[*function, *source]` | 全部为真才 `true`（短路） |
| `find(function, source)` | `[*function, *source]` | 第一个命中的元素，无则 `none` |
| `node_set(source, index, value)` | `[*source, *index, *value]` | 原地改写下标处的值 |

> **示例**：
```tanex script
std.range(3).size;                          # => 3 #;
std.range(5, 1, 2).size;                    # => 2（5、3）#;
std.filter([*v] => { return v > 1; }, [1, 2, 3]).size;   # => 2 #;
std.any([*v] => { return v > 2; }, [1, 2, 3]);           # => true #;
```

---

### 类型谓词

| 函数 | 说明 |
|------|------|
| `is_nan(value)` | `Number` 是否为 NaN |
| `is_infinity(value)` | `Number` 是否为无穷大 |
| `is_none(value)` | 是否为 `none` |
| `is_zero(value)` | 整数或小数是否为零（整数看本身，小数看 `front` 与 `back`） |

> **示例**：
```tanex script
std.is_none(none);    # => true #;
std.is_zero(0);       # => true #;
```

---

### 字符串规范化 API

| 函数 | 签名 | 说明 |
|------|------|------|
| `to_string(value)` | `[*value]` | 任意值转字符串（等价 `string{value}` 的语义） |
| `string_length(text)` | `[*text]` | 码点个数 |
| `string_concatenate(first, second)` | `[*first, *second]` | 拼接两个字符串 |
| `string_substring(text, start, end)` | `[*text, *start, *end]` | 取 `[start, end)` 区间 |
| `string_split(text, separator)` | `[*text, *separator]` | 按分隔符切分，保留空片段 |
| `string_join(source, separator)` | `[*source, *separator]` | 用分隔符连接字符串列表 |
| `string_upper(text)` | `[*text]` | 只转 ASCII 小写字母，非 ASCII 原样保留 |
| `string_lower(text)` | `[*text]` | 只转 ASCII 大写字母 |

> **示例**：
```tanex script
std.string_substring("abcdef", 1, 3);   # => bc #;
std.string_split("a-b-c", "-").size;     # => 3 #;
std.string_join(["a", "b"], "-");        # => a-b #;
std.string_upper("ab");                  # => AB #;
```

---

### 列表规范化 API

| 函数 | 签名 | 说明 |
|------|------|------|
| `list_length(source)` | `[*source]` | 元素个数 |
| `list_concatenate(first, second)` | `[*first, *second]` | 拼接两个列表 |
| `list_map(source, function)` | `[*source, *function]` | 映射为新列表 |
| `list_filter(source, function)` | `[*source, *function]` | 过滤为新列表（注意与 `filter` 的参数顺序相反） |
| `list_reduce(source, function, initial)` | `[*source, *function, *initial]` | 归约，`function(acc, item)` |
| `list_find(source, function)` | `[*source, *function]` | 第一个命中元素，无则 `none` |
| `list_reverse(source)` | `[*source]` | 反转（返回新列表） |
| `list_slice(source, start, end)` | `[*source, *start, [*end, integer, -1]]` | 切片，`end` 缺省表示到末尾 |
| `list_contains(source, value)` | `[*source, *value]` | 是否包含，返回 `Boolean` |
| `list_sort(source, compare_function)` | `[*source, [*compare_function, [code, function_type, none_type], none]]` | 冒泡排序返回新列表；`compare` 缺省按 `>` 比较 |

> **示例**：
```tanex script
std.list_map([1, 2], [*v] => { return v * 2; }).size;   # => 2 #;
std.list_reduce([1, 2, 3], [*acc, *x] => { return acc + x; }, 0);   # => 6 #;
std.list_slice([1, 2, 3, 4], 1).size;                   # => 3 #;
std.list_contains([1, 2], 2);                           # => true #;
```

---

### 反射 / 内省

| 函数 | 说明 |
|------|------|
| `type_name(value)` | 类型名字符串，如 `integer` / `string` / `list` / `function_type` |
| `members_of(value)` | 成员名列表 |
| `has_member(value, name)` | 是否含有该成员，返回 `Boolean` |
| `get_member(value, name)` | 取成员值（不存在时报错） |

> **示例**：
```tanex script
std.type_name(42);                  # => integer #;
std.has_member([1, 2], "size");      # => true #;
std.get_member([1, 2], "size");      # => 2 #;
```

---

### 控制流辅助与函数式工具

| 函数 | 说明 |
|------|------|
| `times(count, function)` | 重复执行 `count` 次（内部走 `cycle`） |
| `until(condition, function)` | 反复执行直到 `condition()` 返回真 |
| `retry(attempt_count, function)` | 最多尝试 `attempt_count` 次，全部失败返回 `false`；每次失败捕获错误后重试 |
| `identity(value)` | 原样返回 |
| `constant(value)` | 返回一个总是产出 `value` 的函数 |
| `pipe(functions)` | 把函数列表组合成一个「依次应用」的函数 |

> **示例**：
```tanex script
* inc = [*v] => { return v + 1; };
* twice = std.pipe([inc, inc]);
twice(1);                        # => 3 #;
std.retry(2, { <- error{"x"}; });  # => false #;
```

---

### 关于 `poly_function`

`poly_function` 是**引导库类型**（`核心/runtime/bootstrap.tsuc`），全局可用，不属于 `standard` 的导出，因此 `std.poly_function` 会报「未公开符号」。按参数类型分派多份函数体：

```tanex script
* dispatch = poly_function{
    [
        ([[*x, string]] => { std.print_line("收到字符串"); }),
        ([[*x, integer]] => { std.print_line("收到整数"); })
    ]
};
dispatch("hi");
dispatch(7);
```

---

## 内部辅助(以下划线 `_` 前缀)

以下函数为内部实现细节，**不在 `public` 列表中**，仅供维护者参考：

| 函数 | 用途 |
|------|------|
| `_output_integer_digits` | `output` 十进制逐位输出整数 |
| `_node_at` | 下标定位（新 `list` 的 `source[index]`） |
| `_is_none` | `is_none` 的底层实现（`type_of == none_type`） |

---

## 版本历史

| 版本 | 变更 |
|------|------|
| 1.0.0 | 基线导出：20+ 函数/常量 |
| 1.1.0 | 新增 `retry`/`until`、完善 `list_sort` 可选比较函数 |
| 1.9.0 | 落地 31 个 snake_case 全拼 API（`to_string` / `list_map` / `type_name` / `pipe` 等），导出 25 → 56 |
| 1.11.1 | 移除并不存在的 `poly_function` 导出（它是引导库类型），导出 56 → 55；正文按真实实现重写 |