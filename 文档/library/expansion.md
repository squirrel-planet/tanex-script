# 扩展模块参考（1.10.0）

> 本页覆盖 1.10.0 新增的 11 个标准库模块。核心模块请见 [标准库参考](index.md)。
>
> 除 `text`（纯 Tanex Script）和 `serialization` 的 CSV 部分外，这些模块是薄包装层，统一经内部原语 `_system_call` 调用 Python 后端 `runtime/system_api.py`。语言语法未改动。

---

## 通用引入方式

```tanex script
import "standard" = *std;

# 方式一：通过 standard 句柄访问子模块 #;
std.print_line(std.time.timestamp() > 0);
std.file_system.write_text("hello.txt", "hello");

# 方式二：按路径单独引入 #;
import "standard/regular_expression" = *regular_expression;
import "standard/test" = *test;
```

两种方式的导出清单一致。子模块名受标识符规则限制：`uuid4` 写作 `uuid`，`utf8_encode/decode` 写作 `utf_encode/utf_decode`，`i18n` 模块命名为 `unicode`；为避免与 `standard` 顶层名冲突，正则的 `match` 导出名为 `match_pattern`、扩展数学的 `constant` 导出名为 `maths_constant`。

> **路径引入的另一种写法**：`-> "standard/regular_expression";` 会把内容直接铺平到当前作用域（不受 `public` 限制），一般只在脚本里图省事时使用。

---

## file_system — 文件系统（23 个导出）

| 函数 | 说明 |
|------|------|
| `exists(path)` | 路径是否存在 |
| `is_file(path)` / `is_dir(path)` | 是否为文件 / 目录 |
| `list_dir(path)` | 目录条目列表（已排序） |
| `make_dir(path)` / `make_dirs(path)` | 创建单层 / 多层目录 |
| `remove(path)` / `remove_dir(path)` | 删除文件 / 删除目录树 |
| `rename(source, target)` / `copy(source, target)` | 重命名 / 复制（目录递归） |
| `read_text(path)` / `write_text(path, text)` / `append_text(path, text)` | 文本读写，固定 UTF-8；**没有 `encoding` 参数** |
| `read_bytes(path)` / `write_bytes(path, data)` | 字节列表读写 |
| `size(path)` | 文件字节数 |
| `absolute_path(path)` / `join_path(parts)` | 绝对化 / 拼接路径（`parts` 是字符串**列表**，如 `join_path(["/a", "b"])`，分隔符随平台） |
| `current_dir()` / `home_dir()` | 当前目录 / 用户主目录 |
| `base_name(path)` / `dir_name(path)` / `extension(path)` | 文件名 / 所在目录 / 扩展名 |

**注意**：`remove_dir` 递归删除目录树，调用前务必确认路径；路径分隔符使用 `/` 可跨平台。

---

## time — 时间（8 个导出）

| 函数 | 说明 |
|------|------|
| `now()` | 当前 Unix 时间戳（带小数） |
| `timestamp()` | 当前 Unix 时间戳（整数秒） |
| `millis()` | 当前 Unix 时间戳（毫秒） |
| `clock()` | 单调高精度计时器 |
| `sleep(seconds)` | 睡眠指定秒数 |
| `format_time(stamp, format)` | 按 `strftime` 格式化，如 `%Y` |
| `parse_time(text, format)` | 按格式解析为时间戳 |
| `utc_now()` | UTC 时间 ISO 字符串 |

---

## network — 网络（6 个导出）

| 函数 | 说明 |
|------|------|
| `request(url, method, body, timeout)` | HTTP 请求，支持 GET/POST 等，返回响应文本；`method` 默认 `GET`、`body` 默认 `none`、`timeout` 默认 `10` 秒。**不支持自定义请求头** |
| `fetch(url, timeout)` / `post(url, body, timeout)` | GET / POST 快捷方式 |
| `url_encode(text)` / `url_decode(text)` | URL 百分号编解码 |
| `query_encode(parameters)` | 字典编码为查询串 |

**注意**：仅支持 http/https；非 2xx 响应抛出运行时错误并附带响应正文。

---

## security — 安全（7 个导出）

| 函数 | 说明 |
|------|------|
| `hash(text, algorithm)` | 十六进制摘要，`algorithm` 默认 `sha256` |
| `hash_bytes(data, algorithm)` | 字节列表摘要 |
| `hmac(text, key, algorithm)` | HMAC 十六进制摘要 |
| `random_integer(lower, upper)` | `[lower, upper)` 区间安全随机整数 |
| `random_bytes(count)` | 安全随机字节列表 |
| `compare_digest(first, second)` | 常量时间比较 |
| `uuid()` | UUID v4 字符串 |

---

## unicode — 国际化（11 个导出）

| 函数 | 说明 |
|------|------|
| `utf_encode(text)` / `utf_decode(data)` | UTF-8 字节列表编解码 |
| `upper(text)` / `lower(text)` / `title(text)` | Unicode 大小写转换 |
| `is_alpha(text)` / `is_digit(text)` / `is_space(text)` | 字符分类 |
| `character(code_point)` / `code_point(text)` | 码点与字符互转 |
| `normalize(text, form)` | Unicode 规范化，form 为 NFC/NFD/NFKC/NFKD |

---

## regular_expression — 正则表达式（8 个导出）

| 函数 | 说明 |
|------|------|
| `search(pattern, text, flags)` | 搜索，返回含 `text` / `start` / `end` / `groups` 的**字典**（用 `m["start"]` 取值），未命中返回 `none` |
| `match_pattern(pattern, text, flags)` / `full_match(...)` | 从头匹配 / 全匹配 |
| `find_all(pattern, text, flags)` | 全部命中列表 |
| `sub(pattern, replacement, text, flags, count)` | 替换；第 4 参是 `flags`、第 5 参才是 `count`（`0` 表示全部替换） |
| `split(pattern, text, flags, limit)` | 按正则分割；第 4 参是 `limit`，默认 `0`（不限制） |
| `is_match(pattern, text, flags)` | 是否命中 |
| `escape(text)` | 转义正则元字符 |

`flags` 为可选字符串，支持 `i`（忽略大小写）、`m`（多行）、`s`（点号匹配换行）、`x`（详细模式）、`a`（ASCII）。

---

## maths — 扩展数学的对外入口（1.11.0 起）

1.11.0 起，`maths` 通过 py-api 引入 `maths_extended` 的 Python 后端，对外暴露下列超越函数。`maths_extended` 本身是库内依赖，未列入 `standard` 的 `library_public`，**不可直接访问**（`std.maths_extended` 报「未公开符号」）。

| 函数 | 说明 |
|------|------|
| `unary(name, value)` | 单参数数学函数：`sqrt` / `sin` / `cos` / `tan` / `asin` / `acos` / `atan` / `log` / `log2` / `log10` / `exp` / `floor` / `ceil` / `trunc` / `fabs` / `degrees` / `radians` |
| `sine` / `cosine` / `tangent` / `logarithm` / `exponential` | `unary` 的语义化封装 |
| `floor(value)` / `ceil(value)` | 向下 / 向上取整，返回整数 |
| `round_number(value, digits)` | 四舍五入到指定小数位（`ROUND_HALF_UP`） |
| `hypotenuse(first, second)` | 直角三角形斜边（`maths_extended` 里的同名函数叫 `hypot`） |
| `maths_constant(name)` | `pi` / `e` / `tau` / `inf` / `nan`（`maths_extended` 内部导出名曾为 `math_constant`） |

`maths` 原有的整数论函数（`gcd` / `factorial` / `fibonacci` / `square_root` 等）保持不变。小数用 `number{整数部分, 小数部分}` 构造，例如 2.345 写作 `number{2, 345}`（不能写 `2.345`，会被解析为成员访问）。

---

## concurrency — 并发（4 个导出）

| 函数 | 说明 |
|------|------|
| `cpu_count()` | CPU 核数 |
| `thread_id()` / `active_count()` | 当前线程 ID / 活跃线程数 |
| `parallel_map(function, source, workers)` | 线程池并行映射，返回结果列表，顺序与输入一致 |

```tanex script
import "standard" = *std;
* doubled = std.concurrency.parallel_map([*x] => { $ x * 2; }, [1, 2, 3], 2);
# => [2, 4, 6] #;
```

---

## text — 文本工具（12 个导出，纯 Tanex Script）

| 函数 | 说明 |
|------|------|
| `trim(text)` | 去掉首尾空白 |
| `starts_with(text, prefix)` / `ends_with(text, suffix)` | 前缀 / 后缀判断 |
| `index_of(text, needle)` | 子串首次位置，未找到返回 -1 |
| `replace(text, old, new)` | 全部替换 |
| `repeat(text, count)` | 重复字符串 |
| `pad_left(text, width, padding)` / `pad_right(...)` | 左右填充，`padding` 默认空格 |
| `count_of(text, needle)` | 不重叠计数 |
| `split_lines(text)` | 按换行切分，保留空行 |
| `to_integer(text)` | 字符串转整数，支持负号 |
| `to_number(text)` | 字符串转定点数，如 `"3.14"` → `number{3, 14}` |

---

## serialization — 序列化（5 个导出）

| 函数 | 说明 |
|------|------|
| `csv_encode(rows)` | 二维列表编码为 CSV 文本，含引号转义与结尾换行 |
| `csv_decode(text)` | CSV 文本解码为二维字符串列表 |
| `url_encode(text)` / `url_decode(text)` | URL 百分号编解码 |
| `query_encode(parameters)` | 字典编码为查询串 |

---

## test — 测试框架（9 个导出）

| 函数 | 说明 |
|------|------|
| `assert_true(value, message)` / `assert_false(value, message)` | 布尔断言 |
| `assert_equal(actual, expected, message)` / `assert_not_equal(...)` | 相等性断言 |
| `assert_raises(function, message)` | 断言函数抛错 |
| `run_case(name, function)` | 运行单个用例，返回统计字典 |
| `run(cases)` | 运行 `[[名称, 函数], ...]` 列表，返回含 `passed` / `failed` / `total` 的字典 |
| `describe(name, cases)` | 为一组用例附名称后运行，等价 `run(cases)`（名称目前只作标注） |
| `report()` | 无参，返回当前累计统计字典 `passed` / `failed` / `total` / `messages` |

> **注意**：`report()` 不带参数，取的是至今累计的计数；`run` / `describe` 内部会先重置再执行该批用例，返回值即该批统计。

```tanex script
import "standard" = *std;
* cases = [
    ["pass", [] => { std.test.assert_true(true); }],
    ["fail", [] => { std.test.assert_equal(1, 2); }]
];
* result = std.test.run(cases);
std.print_line(result["passed"], false);  # => 1 #;
std.print_line(result["failed"], false);  # => 1 #;
```

---

## 实现与性能说明

- 薄包装层经单一内部原语 `_system_call` 调度到 Python 后端，模块名与操作名一一对应，未知操作抛运行时错误。
- `parallel_map` 不会把 callable 转成 Python 值，而是回调解释器执行，闭包与 Tanex 函数均可正常使用。
- 纯 Tanex 实现（`text`、CSV）无原生加速，与手写循环同构；跨边界的系统调用（文件、网络、正则）开销主要在下层 Python。

## 版本历史

| 版本 | 变更 |
|------|------|
| 1.10.0 | 首次引入 11 个扩展模块 |
