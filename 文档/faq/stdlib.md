# 标准库常见问题

<!-- 实现对照说明 -->
> **实现对照（1.11.0 更新）**：`maths` 通过 py-api 引入 `maths_extended` 的 Python 后端并对外提供超越函数；`maths_extended` 由 `standard` 的 `library_public` 隐藏，不再可直接 `std.maths_extended.*` 访问，改用 `std.maths.*`（详见 [扩展模块参考](../library/expansion.md)）。库级 `config.tsuc` / `library_public` 机制见[模块系统](../reference/modules.md#64-库级配置configtsuc-与-library_)。
>
> **实现对照（1.10.0 更新）**：新增 11 个扩展模块 `file_system` / `time` / `network` / `security` / `unicode` / `regular_expression` / `maths_extended` / `concurrency` / `text` / `serialization` / `test`，详见 [扩展模块参考](../library/expansion.md)。此前「`file_system` / `to_number` 未实现」的说明已作废。
>
> **实现对照（1.9.0 更新）**：`list_map` / `list_reduce` / `list_sort` / `list_slice` / `list_contains`、
> `string_split` / `string_join` / `string_upper` / `string_lower` / `string_substring`、
> `read_line` / `read_all` / `to_string`、`type_name` / `members_of` / `has_member` / `get_member`、
> `identity` / `constant` / `pipe` / `until` / `times` / `retry` 已全部实现，
> 命名统一为 snake_case 英文全拼；`string_concatenate` / `list_concatenate` 取代缩写式 `string_concat` / `list_concat`。
> 仍改名而非新增：`std.println` → `std.print_line`、`std.print` → `std.output`、`std.standard_output` → 全局 `standard_output`；旧名 `length_of` / `filter` / `find` / `reverse_list` / `concatenate` 保留兼容。
> 仍未实现：`with_*` / `process` 等（见 `可能的更新TODO.md` 第四节）。`to_number` 由 `std.text.to_number` 提供，`file_system` 由 1.10.0 新增的 `standard.fs` 提供。
> 字符分类在 `encoding.ascii` 模块，数学函数在 `maths` 模块。
> 真实导出清单见 `核心/standard_src/main.tsuc` 的 `*** public` 声明。

> Tanex Script 标准库模块导入、常用函数、性能等问题。

---

## 模块导入

### Q: 如何导入标准库？
**A**: 推荐显式命名引入，避免命名冲突：

```tanexscript
import "standard" = *std;
import "maths" = *math;
import "encoding.ascii" = *ascii;
import "json" = *json;
import "random" = *rand;
import "bit" = *bit;
import "numeral_system" = *ns;
```

### Q: `import "standard"` 和 `-> "standard"` 有什么区别？
**A**: 
- `import "standard" = *std`：生成 `Library` 句柄，访问 `std.print_line()`，命名空间隔离
- `-> "standard"`：直接展开所有顶层声明到当前作用域，直接用 `println()`

### Q: 为什么推荐 `import` 不推荐 `->`？
**A**: `import` 保持**命名空间隔离**，避免污染全局作用域，便于大型项目维护。`->` 适合小脚本快速测试。

---

## 常用功能

### Q: 如何输出/打印？
**A**: 
```tanexscript
import "standard" = *std;
std.output("hello");       # 无换行 #;
std.print_line("world");     # 自动换行 #;
standard_output << "直接用输出运算符\n";
```

### Q: 如何读取输入？
**A**: 
```tanexscript
* line = std.output();      # 读取一行 #;
* all = std.output();        # 读取全部直到 EOF #;
```

### Q: 字符串常用操作？
**A**: 
```tanexscript
std.length_of("hello");    # => 5 #;
std.concatenate("a", "b");   # => "ab" #;
std.clone_list("hello", 1, 4);  # => "ell" #;
std.concatenate("a,b,c", ","); # => ["a", "b", "c"] #;
std.concatenate(["a","b"], "-"); # => "a-b" #;
ascii.upper("Hi");        # => "HI" #;
ascii.lower("HI");        # => "hi" #;
```

### Q: 列表常用操作？
**A**: 
```tanexscript
std.for_each([1,2], [*x] => { $ x * 2; });      # => [2,4] #;
std.filter([1,2,3], [*x] => { $ x % 2 == 0; });  # => [2] #;
std.for_each([1,2,3], [*acc,*x] => { $ acc + x; }, 0); # => 6 #;
std.find([1,2,3], [*x] => { $ x > 2; });  # => 3 #;
std.reverse_list([3,1,2]);  # => [1,2,3] #;
std.reverse_list([1,2]);   # => [2,1] #;
std.clone_list([1,2,3], 1, 3); # => [2,3] #;
std.find([1,2], 2);       # => true #;
```

### Q: 数学函数有哪些？
**A**: 
```tanexscript
import "maths" = *math;
math.abs(-10);           # => 10 #;
math.gcd(48, 18);      # => 6 #;
math.factorial(5);       # => 120 #;
math.sqrt(16);           # => 4.0 #;
math.pi;                  # => 3.1416 #;
math.fibonacci(10);      # => 55 #;
```

### Q: 进制转换怎么用？
**A**: 
```tanexscript
import "numeral_system" = *ns;
ns.binary_to_hexadecimal("1010");   # => "A" #;
ns.hexadecimal_to_binary("FF");     # => "11111111" #;
ns.integer_to_binary(10);          # => "1010" #;
ns.binary_to_integer("1010");       # => 10 #;
```

### Q: Base64 编解码？
**A**: 
```tanexscript
import "encoding.base_sixty_four" = *b64;
b64.base_sixty_four_encode([72,101,108,108,111]); # => "SGVsbG8=" #;
b64.base_sixty_four_decode("SGVsbG8=");                      # => [72,101,108,108,111] #;
```

### Q: JSON 序列化/解析？
**A**: 
```tanexscript
import "json" = *json;
json.stringify(42);              # => "42" #;
json.stringify(["a", 1]);       # => "[\"a\",1]" #;
json.parse("42");                 # => 42 #;
json.parse("[1,2,3]");            # => [1,2,3] #;
```

### Q: 随机数怎么生成？
**A**: 
```tanexscript
import "random" = *rand;
rand.set_seed(12345);
rand.random();               # => 0 到 2^31-1 #;
rand.random_integer(10);    # => 0-9 #;
rand.random_range(5, 15); # => 5-14 #;
rand.random_choice(["a","b"]); # => "a" 或 "b" #;
rand.shuffle([1,2,3]); # => 打乱顺序 #;
rand.random_boolean();       # => true/false #;
```

### Q: 位运算函数？
**A**: 
```tanexscript
import "bit" = *bit;
bit.bit_and(5, 3);    # => 1 #;
bit.bit_or(5, 3);     # => 7 #;
bit.bit_xor(5, 3);    # => 6 #;
bit.bit_not(5);         # => 2 #;
bit.bit_left_shift(3, 2);  # => 12 #;
bit.bit_right_shift(12, 2); # => 3 #;
```

---

## 性能与最佳实践

### Q: 标准库函数比手写循环快吗？
**A**: 不一定。`list_map` / `list_filter` / `list_reduce` 等是纯 Tanex Script 实现，循环体与手写 `$$` 循环同构，没有原生加速；每次元素回调还会多一次函数调用开销。追求极致性能时可以直接手写循环，通常用库函数主要是为了可读性。

### Q: 大量字符串拼接怎么写？
**A**: 标准库没有 `String.push_str`。用码点列表累积，最后赋给 `string.data`，再用 `std.string_join` 连接字符串列表；避免在循环里反复 `s = s + ...`。

```tanex script
-> "standard";
* parts = list{};
for(* item, source, { parts.append(std.to_string(item)); });
* joined = std.string_join(parts, "");
```

### Q: 如何避免递归栈溢出？
**A**: 
- 改写为 `$$` 循环或 `cycle`
- 调大 `TANEX_RECURSION_LIMIT` 环境变量
- 使用尾递归优化模式（手动实现迭代）

### Q: 标准库有哪些模块？
**A**: 9 个核心模块 + 11 个扩展模块（1.10.0 新增）：

| 模块 | 导入名 | 核心功能 |
|------|--------|----------|
| `standard` | `standard` | 核心扩展：类型构造、I/O、反射、控制流辅助 |
| `maths` | `maths` | 数学函数与常量 |
| `numeral_system` | `numeral_system` | 2/8/10/16 进制互转 |
| `encoding.ascii` | `encoding.ascii` | ASCII 编解码、字符分类 |
| `encoding.base_sixty_four` | `encoding.base_sixty_four` | Base64 编解码 |
| `json` | `json` | JSON 序列化/解析 |
| `random` | `random` | LCG 随机数生成器 |
| `bit` | `bit` | 位运算、二进制转换 |
| `standard/container` | `standard.container` | 链式容器 |

扩展模块：`standard.fs`、`standard.time`、`standard.network`、`standard.security`、`standard.unicode`、`standard.re`、`standard.maths_ext`、`standard.concurrency`、`standard.text`、`standard.serialization`、`standard.test`。详见 [扩展模块参考](../library/expansion.md)。

---

## 常见错误

### Q: `import "maths"` 报错 "Module not found"？
**A**: 确保：
1. 标准库文件在安装目录 `run/` 下
2. `TANEX_SCRIPT_LIBRARY_PATH` 包含标准库路径
3. 拼写正确（区分大小写）

### Q: `std.for_each` 报错 "Type does not support operator"？
**A**: 确保回调函数返回值类型正确，且列表元素类型兼容。

### Q: `json.stringify` 报错 "nan/infinite 不是合法的 JSON 值"？
**A**: JSON 标准不支持 `nan`/`infinite`，序列化前过滤或转换。

---

## 相关链接

- [标准库参考](../library/) — 核心模块与 11 个扩展模块逐条目规范
- [扩展模块参考](../library/expansion.md) — fs/time/network/security/unicode/re 等 1.10.0 新增模块
- [教程：快速上手](../tutorial/intro.md) — 入门示例
- [专题指南：性能优化](../howto/performance.md) — 标准库性能指南
- [语言参考：模块系统](../reference/modules.md) — import/-> 语义