# 标准库参考

<!-- 实现对照说明 -->
> **实现对照（1.10.0 更新）**：新增 11 个扩展模块（fs / time / network / security / unicode / re / maths_ext / concurrency / text / serialization / test），详见 [扩展模块参考](expansion.md)。此前 fs / time / http / unicode 等「未实现」的说明已作废。
>
> **实现对照（1.9.0 更新）**：历史 API 名已按真实实现与「snake_case + 英语全拼」规范落地。
>
> - 新增并公开：`to_string`、`string_length`、`string_substring`、`string_split`、`string_join`、`string_upper`、`string_lower`、`list_map`、`list_filter`、`list_reduce`、`list_find`、`list_reverse`、`list_slice`、`list_contains`、`list_sort`、`list_length`、`string_concatenate`、`list_concatenate`、`standard_input`、`read_line`、`read_all`、`type_name`、`members_of`、`has_member`、`get_member`、`times`、`until`、`retry`、`identity`、`constant`、`pipe`（共 31 个）。
> - 改名而非新增：`std.println` → `std.print_line`、`std.print` → `std.output`、`std.standard_output` → 全局 `standard_output`；旧名 `length_of` / `filter` / `find` / `reverse_list` / `concatenate` 全部保留兼容。
> - 仍未实现：`string_trim`、`string_replace`、`with_*`、`process` 等（见 `可能的更新TODO.md` 第四节）。`to_number` 已由 `std.text.to_number` 提供；`file_system` / `time` / `network` / `unicode` 已由 1.10.0 新增模块提供。
> - 数学函数在 `maths` 模块；字符分类仍在 `encoding.ascii` 模块，`string_upper` / `string_lower` 只做 ASCII 字母转换。
> - 真实导出清单见 `核心/standard_src/main.tsuc` 的 `*** public` 声明。

> 对标 [Python Library Reference](https://docs.python.org/zh-cn/3.16/library/)
>
> Tanex Script 标准库包含 9 个核心模块（纯 Tanex Script 实现）与 11 个扩展模块（Tanex Script 包装层 + Python 后端），随解释器分发。用户通过 `import "模块名" = *别名;` 引入。

---

## 模块总览

| 模块名 | 导入名 | 核心功能 | 导出数量 |
|--------|--------|----------|----------|
| [`standard`](standard.md) | `standard` | 核心扩展：字符串/列表操作、I/O封装、反射、控制流辅助、函数式工具 | 55 |
| [`maths`](maths.md) | `maths` | 数学函数与常量：gcd/lcm/素数/阶乘/幂/平方根/斐波那契/组合数、π/e/√2，以及 1.11.0 起的超越函数 | 33 |
| [`numeral_system`](numeral_system.md) | `numeral_system` | 2/8/10/16 进制互转 | 10 |
| [`encoding.ascii`](encoding_ascii.md) | `encoding.ascii` | ASCII 编解码、字符分类、大小写转换 | 13 |
| [`encoding.base_sixty_four`](encoding_base64.md) | `encoding.base_sixty_four` | Base64 编解码 (RFC 4648) | 2 |
| [`json`](json.md) | `json` | JSON 序列化/反序列化 | 2 |
| [`random`](random.md) | `random` | LCG 随机数生成器、多种分布采样、洗牌 | 7 |
| [`bit`](bit.md) | `bit` | 位运算、二进制↔十进制转换 | 8 |
| [`standard/container`](container.md) | `standard.container` | 13 个容器：链表、栈、队列、双端队列、二叉堆、优先队列、集合、二叉搜索树、并查集、前缀树、布隆过滤器 | 13 |

### 1.10.0 新增扩展模块

详见 [扩展模块参考](expansion.md)：

| 模块名 | 导入名 | 核心功能 | 导出数量 |
|--------|--------|----------|----------|
| [`file_system`](expansion.md) | `standard.file_system` / `file_system` | 文件与目录操作、路径处理 | 23 |
| [`time`](expansion.md) | `standard.time` / `time` | 时间戳、格式化、睡眠、UTC | 8 |
| [`network`](expansion.md) | `standard.network` / `network` | HTTP 请求与 URL 编解码 | 6 |
| [`security`](expansion.md) | `standard.security` / `security` | 哈希、HMAC、安全随机、UUID | 7 |
| [`unicode`](expansion.md) | `standard.unicode` / `unicode` | UTF 编解码、Unicode 大小写与规范化 | 11 |
| [`regular_expression`](expansion.md) | `standard.regular_expression` / `regular_expression` | 正则表达式搜索、匹配、替换、分割 | 8 |
| ~~`maths_extended`~~（库内依赖，1.11.0 起对外隐藏） | — | 由 `maths` 通过 py-api 引入，能力见 `maths` | — |
| [`concurrency`](expansion.md) | `standard.concurrency` / `concurrency` | 线程信息与并行映射 | 4 |
| [`text`](expansion.md) | `standard.text` / `text` | 纯 Tanex 文本工具、数值转换 | 12 |
| [`serialization`](expansion.md) | `standard.serialization` / `serialization` | CSV、URL、查询串序列化 | 5 |
| [`test`](expansion.md) | `standard.test` / `test` | 类 pytest 断言与用例运行 | 9 |

### 0.19.0 新增模块

| 模块名 | 导入名 | 核心功能 | 导出数量 |
|--------|--------|----------|----------|
| [`cli`](cli.md) | `standard.cli` / `standard/cli` | 命令行解析：子命令、带值选项、开关、位置参数、帮助与错误提示（对标 argparse） | 4 |
| [`debug`](debug.md) | `standard.debug` / `standard/debug` | 开关式调试输出、计时/基准、断言辅助 | 19 |
| [`xml`](xml.md) | `standard.xml` / `standard/xml` | XML 序列化与反序列化（映射规则对齐 xmltodict） | 4 |

`standard/container` 可直接展开：`-> "standard/container";`，随后使用 `linked_list`、`stack`、`trie` 等 13 个容器；也可 `import "standard" = *std;` 后用 `std.container.linked_list`。容器细节见[容器库](container.md)。

> **库级配置（1.11.0）**：库可用可选 `config.tsuc` 声明 `library_public`，只把列入的文件对外挂载，依赖文件隐藏。`standard` 用此机制隐藏 `maths_extended`。详见[模块系统：库级配置](../reference/modules.md#64-库级配置configtsuc-与-library_)。

其它子模块同样支持 `standard/<子模块>` 路径：`standard/bit`、`standard/maths`、`standard/numeral_system`、`standard/json`、`standard/random`、`standard/encoding/ascii`、`standard/encoding/base_sixty_four`，以及 1.10.0 新增的 `standard/file_system`、`standard/time`、`standard/network`、`standard/security`、`standard/unicode`、`standard/regular_expression`、`standard/concurrency`、`standard/text`、`standard/serialization`、`standard/test`，0.19.0 新增的 `standard/cli`、`standard/debug`、`standard/xml`。`standard/maths_extended` 自 1.11.0 起为库内依赖，不再对外公开。

---

## 通用引入方式

```tanex script
# 推荐：显式命名引入，避免命名冲突 #;
import "standard" = *std;
import "standard/maths" = *math;
import "standard/encoding/ascii" = *ascii;
import "standard/json" = *json;

# 然后通过句柄访问 #;
standard_output << "hello\n";
math.abs(-10);
ascii.upper("hello");
json.stringify(42);
```

> **注意**：所有模块均使用 `import` 引入（生成 `Library` 句柄），不推荐使用 `->` 直接展开，避免命名空间污染。

> **给库维护者**：`standard/xxx` 这类子模块路径能解析，靠的是 `核心/library/standard/` 下的**薄入口文件**（`-> "../standard";` + `*** public` 白名单）。入口里不要用 `import ... = *std`，否则用户自己写了 `import "standard" = *std;` 之后再导入子模块会报「常量不可修改」。细节见[模块系统 6.5](../reference/modules.md#65-子模块薄入口的写法约定库开发者必读)。

---

## 模块条目规范

每个模块文档遵循统一结构：

1. **模块概述** — 功能定位、依赖关系、设计意图
2. **导出列表** — `public` 声明的所有公开标识符
3. **逐条目规范** — 每导出函数/常量/类型按统一模板：
   - **签名** — 完整声明
   - **参数表** — 名称、类型、必填、默认值、说明
   - **返回值** — 类型 + 语义
   - **异常/错误** — 触发条件、错误类型、说明
   - **示例** — 可运行代码 + 预期输出
   - **复杂度** — 时间/空间复杂度
   - **注意事项** — 易错点、平台差异、未定义行为
   - **版本** — 引入/变更版本
4. **内部辅助** — 以下划线 `_` 前缀标识，仅供维护者参考
5. **版本历史** — 模块级变更记录

---

## 快速查找表

### 数学与数值
| 需求 | 模块.函数 |
|------|-----------|
| 绝对值/符号/最值/区间限制 | `math.abs` / `math.sign` / `math.min` / `math.max` / `math.clamp` |
| 最大公约数/最小公倍数 | `math.gcd` / `math.lcm` |
| 奇偶/素数判断 | `math.is_even` / `math.is_odd` / `math.is_prime` |
| 阶乘/整数幂 | `math.factorial` / `math.power_integer` |
| 整数平方根/N次方根 | `math.square_root_integer` / `math.nth_root_integer` |
| 通用平方根 | `math.square_root` |
| 斐波那契/完全平方/组合数/排列数 | `math.fibonacci` / `math.is_perfect_square` / `math.combinations` / `math.permutations` |
| 数学常量 | `math.pi` / `math.e` / `math.square_root_two` |
| 进制转换(2/8/10/16) | `numeral_system.*` |
| 位运算 | `bit.bit_and` / `bit.bit_or` / `bit.bit_xor` / `bit.bit_not` / `bit.bit_left_shift` / `bit.bit_right_shift` |

### 字符串与编码
| 需求 | 模块.函数 |
|------|-----------|
| ASCII 编解码 | `ascii.ascii_decode` / `ascii.ascii_encode` |
| 字符分类(数字/字母/空白/可打印) | `ascii.is_digit` / `ascii.is_alpha` / `ascii.is_space` / `ascii.is_printable` |
| 大小写转换 | `ascii.to_upper` / `ascii.to_lower` / `ascii.upper` / `ascii.lower` |
| Base64 编解码 | `base64.base_sixty_four_encode` / `base64.base_sixty_four_decode` |

### 数据序列化
| 需求 | 模块.函数 |
|------|-----------|
| JSON 序列化/解析 | `json.stringify` / `json.parse` |
| XML 序列化/解析 | `xml.stringify` / `xml.to_text` / `xml.parse` / `xml.parse_element` |
| CSV 编码/解码 | `serialization.csv_encode` / `serialization.csv_decode` |
| URL 与查询串编解码 | `serialization.url_encode` / `serialization.url_decode` / `serialization.query_encode` |

### 命令行与调试
| 需求 | 模块.函数 |
|------|-----------|
| 建命令行解析器 | `cli.make_app` |
| 注册子命令/带值选项/开关/位置参数 | `cli_app.command` / `cli_app.option` / `cli_app.flag` / `cli_app.positional` |
| 解析参数并取值 | `cli_app.parse` / `cli_result.option` / `cli_result.flag` / `cli_result.argument` / `cli_result.has` |
| 生成帮助文本 | `cli_app.help_text` / `cli_app.print_help` / `cli_app.command_help_text` |
| 开关式调试输出 | `debug.enable` / `debug.disable` / `debug.log` / `debug.log_value` / `debug.todo` / `debug.mark` |
| 计时与基准 | `debug.time_test` / `debug.time_test_seconds` / `debug.bench` |
| 断言辅助 | `debug.assert_true` / `debug.assert_equal` / `debug.assert_raises` |

### 系统能力
| 需求 | 模块.函数 |
|------|-----------|
| 文件读写 / 目录操作 | `file_system.read_text` / `file_system.write_text` / `file_system.append_text` / `file_system.list_dir` / `file_system.make_dirs` / `file_system.remove` |
| 路径处理 | `file_system.absolute_path` / `file_system.join_path` / `file_system.base_name` / `file_system.dir_name` / `file_system.extension` / `file_system.home_dir` |
| 时间与睡眠 | `time.timestamp` / `time.millis` / `time.format_time` / `time.parse_time` / `time.sleep` / `time.utc_now` |
| HTTP 请求 | `network.request` / `network.fetch` / `network.post` |
| 哈希 / HMAC / UUID | `security.hash` / `security.hmac` / `security.uuid` |
| 安全随机 | `security.random_integer` / `security.random_bytes` / `security.compare_digest` |

### 文本、正则与测试
| 需求 | 模块.函数 |
|------|-----------|
| 文本裁剪/查找/替换/填充 | `text.trim` / `text.index_of` / `text.replace` / `text.repeat` / `text.pad_left` / `text.pad_right` |
| 字符串转数值 | `text.to_integer` / `text.to_number` |
| Unicode / UTF-8 | `unicode.upper` / `unicode.lower` / `unicode.utf_encode` / `unicode.utf_decode` / `unicode.normalize` |
| 正则表达式 | `regular_expression.search` / `regular_expression.match_pattern` / `regular_expression.full_match` / `regular_expression.find_all` / `regular_expression.sub` / `regular_expression.split` / `regular_expression.is_match` / `regular_expression.escape` |
| 扩展数学（1.11.0 起并入 `maths`） | `maths.unary` / `maths.sine` / `maths.floor` / `maths.ceil` / `maths.round_number` / `maths.maths_constant` |
| 并行映射 | `concurrency.parallel_map` / `concurrency.cpu_count` |
| 断言与测试 | `test.assert_true` / `test.assert_equal` / `test.assert_raises` / `test.run` / `test.report` |

### 随机数
| 需求 | 模块.函数 |
|------|-----------|
| 设置种子 | `random.set_seed` |
| [0, 2^31-1] 随机整数 | `random.random` |
| [0, max) 随机整数 | `random.random_integer` |
| [min, max) 随机整数 | `random.random_range` |
| 列表随机选元素 | `random.random_choice` |
| 洗牌(返回新列表) | `random.shuffle` |
| 随机布尔值 | `random.random_boolean` |

### 核心扩展
| 需求 | 模块.函数 |
|------|-----------|
| 通用字符串转换 | `std.to_string` |
| 字符串长度/拼接/子串/分割/连接/大小写 | `std.string_length` / `std.string_concatenate` / `std.string_substring` / `std.string_split` / `std.string_join` / `std.string_upper` / `std.string_lower` |
| 列表映射/过滤/归约/查找/排序/反转/切片/包含 | `std.list_map` / `std.list_filter` / `std.list_reduce` / `std.list_find` / `std.list_sort` / `std.list_reverse` / `std.list_slice` / `std.list_contains` |
| 便捷 I/O | `std.output` / `std.print_line` / `std.read_line` / `std.read_all` |
| 反射/内省 | `std.type_name` / `std.members_of` / `std.has_member` / `std.get_member` |
| 控制流辅助 | `std.times` / `std.until` / `std.retry` / `std.try` |
| 函数式工具 | `std.identity` / `std.constant` / `std.pipe` / `std.for_each` |

---

## 相关链接

- [常见问题：标准库](../faq/stdlib.md) — 模块导入与常用函数实战示例
- [语言参考：模块系统](../reference/modules.md) — import/->、路径解析、public、注解隔离
- [内置对象：核心类型](../builtins/) — 标准库构建基础
- [专题指南：性能优化](../howto/performance.md) — 标准库函数性能特征