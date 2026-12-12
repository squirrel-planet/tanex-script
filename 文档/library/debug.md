# `debug` 调试与测试辅助库

> **导入**：`import "standard/debug" = *dbg;`
> **来源**：`核心/standard_src/debug.tsuc`，纯 Tanex Script 实现
> **版本**：0.19.0 引入

---

## 模块概述

提供"带开关的调试输出"与一批测试辅助：所有带调试语义的函数在**调试模式关闭时静默**（不输出、不改返回值），打开后按统一格式往标准输出写字。适合在生产代码里留下 `dbg.log` / `dbg.time_test` 探针，默认零噪音。

**依赖**：`standard` 库（`standard_output`、`_system_call` 的 `time` 操作）。

---

## 开关：两层，任一为真即进入调试模式

| 开关 | 写法 | 适用场景 |
|------|------|----------|
| 硬开关（布尔量 `debug`） | `standard.debug.debug = true;` | 已经 `import "standard" = *std;`，直接改库里的布尔量 |
| 软开关（`enable()` / `disable()`） | `dbg.enable();` | 走 `standard/debug` 子模块路径，或需要成对开关时 |

```tanex script
# 写法一：子模块路径 + 软开关（推荐） #;
import "standard/debug" = *dbg;
dbg.enable();
dbg.log("开始处理");

# 写法二：库根路径直接写布尔量 #;
import "standard" = *std;
std.debug.debug = true;
std.debug.log("开始处理");
```

> **为什么子模块路径下不能写 `dbg.debug = true`**：子模块薄入口里的 `debug` 只是白名单转发出来的副本，赋值不会回到库内那个布尔量，写了也是静默无效。所以子模块路径请用 `enable()` / `disable()` / `set_enabled(value)`。

---

## 导出列表 (`public`)

```tanex script
*** public = [
    "debug", "is_enabled", "enable", "disable", "set_enabled",
    "log", "log_value", "dump", "checkpoint", "todo",
    "time_test", "time_test_seconds", "bench",
    "assert_true", "assert_false", "assert_equal", "assert_not_equal",
    "assert_raises", "mark"
];
```

---

## 逐条目规范

### `is_enabled` — 查询当前是否处于调试模式

> **签名**：`*** is_enabled = [] => { ... }`
> **返回值**：`Boolean`
> **示例**：`dbg.enable(); dbg.is_enabled();  # => true #;`

---

### `enable` / `disable` / `set_enabled` — 软开关

> **签名**：
> ```tanex script
> *** enable = [] => { ... };
> *** disable = [] => { ... };
> *** set_enabled = [*value] => { ... };
> ```
> **`set_enabled` 返回值**：设置后的调试状态（`Boolean`）
> **示例**：
> ```tanex script
> dbg.set_enabled(true);   # => true #;
> dbg.set_enabled(false);  # => false #;
> ```
> **注意**：软开关只能关掉自己打开的那一层；硬开关 `debug` 为 `true` 时 `disable()` 不会让输出停止。

---

### `log` — 输出一行文本

> **签名**：`*** log = [*text] => { ... }`
> **参数**：`text`（任意，内部 `_convert_to_string` 转文本）
> **输出**：`text` + 换行；关闭时无输出

---

### `log_value` — 输出「标签=值」

> **签名**：`*** log_value = [*label, *value] => { ... }`
> **输出**：`label=value` + 换行
> **示例**：`dbg.log_value("answer", 42);  # 输出 answer=42 #;`

---

### `dump` — 按值的文本形式输出

> **签名**：`*** dump = [*value] => { ... }`

---

### `checkpoint` — 进度标记

> **签名**：`*** checkpoint = [*label] => { ... }`
> **输出**：`·· label` + 换行

---

### `todo` — 待办提示

> **签名**：`*** todo = [*message] => { ... }`
> **输出**：`TODO: message` + 换行

---

### `time_test` — 给代码块计时（毫秒）

> **签名**：`*** time_test = [*label, *block] => { ... }`
> **参数**：
>
> | 名称 | 类型 | 说明 |
> |------|------|------|
> | `label` | 任意 | 输出时的标签 |
> | `block` | `Code` | 被计时的代码块，无参数 |
>
> **返回值**：`Integer`（耗时毫秒；关闭时照常返回，不打印）
> **输出**：`label 用时 N ms`
> **示例**：
> ```tanex script
> dbg.enable();
> * cost = dbg.time_test("排序", [] => { * i = 0; { return i < 1000; } $$ { i = i + 1; }; });
> # 输出：排序 用时 39 ms #;
> ```

---

### `time_test_seconds` — 同上，返回秒

> **签名**：`*** time_test_seconds = [*label, *block] => { ... }`
> **返回值**：`Number`（秒）

---

### `bench` — 重复执行并报告平均耗时

> **签名**：`*** bench = [*label, *repeat, *block] => { ... }`
> **参数**：`label` 任意、`repeat` (`Integer`) 执行次数、`block` (`Code`)
> **返回值**：`Integer`（总耗时毫秒）
> **输出**：`label 共 N ms，平均 M ms`（`repeat <= 0` 时平均值取总耗时）

---

### `mark` — 带时间戳的标记

> **签名**：`*** mark = [*label] => { ... }`
> **输出**：`[HH:MM:SS] label` + 换行

---

### `assert_true` / `assert_false` — 布尔断言

> **签名**：
> ```tanex script
> *** assert_true = [*condition, [*message, string, "assert_true 失败"]] => { ... };
> *** assert_false = [*condition, [*message, string, "assert_false 失败"]] => { ... };
> ```
> **异常**：条件不满足时抛出 `error{message}`
> **注意**：无论开关是否打开都会校验，断言不会被调试模式旁路

---

### `assert_equal` / `assert_not_equal` — 相等断言

> **签名**：
> ```tanex script
> *** assert_equal = [*actual, *expected, [*message, string, "assert_equal 失败"]] => { ... };
> *** assert_not_equal = [*actual, *expected, [*message, string, "assert_not_equal 失败"]] => { ... };
> ```
> **异常**：不满足时抛出 `error{message}`；判等走解释器的 `test.equal`

---

### `assert_raises` — 断言代码块会抛错

> **签名**：`*** assert_raises = [*block, [*message, string, "assert_raises 失败"]] => { ... }`
> **返回值**：`String`（捕获到的错误信息 `error.what`）
> **异常**：代码块没抛错时抛出 `error{message}`
> **示例**：
> ```tanex script
> * report = dbg.assert_raises([] => { <- error{"boom"}; });
> # report => "boom" #;
> ```

---

## 内部辅助（以下划线 `_` 前缀）

| 函数 | 用途 |
|------|------|
| `_is_on` | 合并硬开关与软开关，得到最终状态 |
| `_forced` | 软开关的载体（单元素列表，按地址在函数间共享） |
| `_write_line` | 写文本 + 换行 |
| `_millis` / `_seconds` | 取当前毫秒 / 秒 |

---

## 版本历史

| 版本 | 变更 |
|------|------|
| 0.19.0 | 新增模块：开关、日志、计时、断言共 19 个导出 |
