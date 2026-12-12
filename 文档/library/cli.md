# `cli` 命令行解析库

> **导入**：`import "standard/cli" = *cli;`
> **来源**：`核心/standard_src/cli.tsuc`，纯 Tanex Script 实现
> **版本**：0.19.0 引入

---

## 模块概述

对标 Python 的 `argparse`：给 Tanex Script 写的程序加一层命令行接口，支持**子命令 + 带值选项 + 开关选项 + 位置参数**，自动生成帮助文本与错误提示。

设计取向是"注册式"：先 `make_app` 建顶层解析器，再往子命令上挂选项与位置参数，最后 `parse()` 一次性拿到结果对象。解析结果里只保存**用户真正传了的**选项，没传的按注册时的默认值回退。

**依赖**：`standard` 库（字符串/列表/字典操作）。

---

## 最小示例

```tanex script
import "standard" = *std;
import "standard/cli" = *cli;

* app = cli.make_app("demo", "示例工具");
app.command("build", "构建项目");
app.option("build", "-o", "--output", "输出目录", "dist");
app.flag("build", "-v", "--verbose", "输出详细日志");
app.positional("build", "target", "构建目标", true);

* r = app.parse();
r.option("output");      # 没传 -o 时回退默认值 "dist" #;
r.flag("verbose");       # 开关，没传为 false #;
r.argument("target");    # 位置参数 #;
```

`parse()` 不传列表时读取运行时注入的 `args`（即 `main.py ... -r` 之后的参数，程序名会被去掉）；测试里可以直接给列表：`app.parse(["build", "-v", "main.tsuc"])`。

---

## 导出列表 (`public`)

```tanex script
*** public = ["make_app", "cli_app", "cli_command", "cli_result"];
```

---

## `cli_app` — 顶层解析器

### `make_app` — 创建解析器

> **签名**：`*** make_app = [[*name, string, ""], [*description, string, ""]] => { ... }`
> **参数**：
>
> | 名称 | 类型 | 默认 | 说明 |
> |------|------|------|------|
> | `name` | `String` | `""` | 程序名，出现在帮助文本的"用法"里 |
> | `description` | `String` | `""` | 程序说明 |
>
> **返回值**：`cli_app` 实例

### `cli_app.command` — 注册子命令

> **签名**：`*** cli_app.command = [**self, *name, [*description, string, ""]] => { ... }`
> **返回值**：子命令名（`String`）

### `cli_app.option` — 注册带值选项

> **签名**：`*** cli_app.option = [**self, *target, *short, *long, [*help_text, string, ""], [*default, [string, integer, number, boolean, list, dictionary, none_type], none]] => { ... }`
> **参数**：
>
> | 名称 | 说明 |
> |------|------|
> | `target` | 子命令名；空串 `""` 表示挂在顶层（全局选项） |
> | `short` | 短名，如 `"-o"`；可传 `""` 表示没有短名 |
> | `long` | 长名，如 `"--output"`；可传 `""` |
> | `help_text` | 帮助里的说明 |
> | `default` | 默认值，未传时为 `none` |
>
> **值的来源名（dest）**：长名优先，去掉前缀后把连字符转下划线（`--output-dir` → `output_dir`）；没有长名时用短名去掉前缀。
> **支持三种写法**：`-o out`、`--output out`、`--output=out`。

### `cli_app.flag` — 注册开关选项

> **签名**：`*** cli_app.flag = [**self, *target, *short, *long, [*help_text, string, ""]] => { ... }`
> **说明**：开关没有值，出现即 `true`，不出现 `false`。

### `cli_app.positional` — 注册位置参数

> **签名**：`*** cli_app.positional = [**self, *target, *name, [*help_text, string, ""], [*required, boolean, false]] => { ... }`
> **说明**：按注册顺序依次吃非选项 token；超出注册数量的 token 进入 `result.extra`。

### `cli_app.parse` — 解析参数

> **签名**：`*** cli_app.parse = [*self, [*argv, [list], none]] => { ... }`
> **参数**：`argv` (`List`，可选) — 参数列表；不传时用运行时 `args`（自动去掉程序名）
> **返回值**：`cli_result`
> **异常**（均为 `error{...}` 运行时错误）：
>
> | 情况 | 错误信息 |
> |------|----------|
> | 子命令不存在 | `cli: 未知子命令 <name>` |
> | 选项未注册 | `cli: 未知选项 <name>` |
> | 带值选项后面没有值 | `cli: 选项 <name> 缺少值` |
> | 必填位置参数缺失 | `cli: 缺少必填位置参数 <name>` |
> | 没有参数可用 | `cli: 没有可解析的参数，请调用 parse(参数列表) 或使用 -r 传入程序参数` |
>
> **其它行为**：
> - `-h` / `--help` 出现时打印对应帮助并把 `help_requested` 置 `true`，**不再校验必填位置参数**
> - 参数列表为空时打印顶层帮助
> - 形如 `-1`、`-.5` 的负数不算选项，会被当位置参数

### `cli_app.help_text` / `print_help` / `command_help_text` — 帮助

> **签名**：
> ```tanex script
> *** cli_app.help_text = [*self] => { ... };            # 返回顶层帮助文本 #
> *** cli_app.print_help = [*self] => { ... };           # 直接打印顶层帮助 #
> *** cli_app.command_help_text = [*self, *name] => { ... };  # 返回指定子命令的帮助 #
> ```
> **返回值**：`String`（`print_help` 无返回值）
> **示例输出**：
> ```
> 用法: demo build [选项] <target>
>
> 构建项目
>
> 选项:
>   -o, --output <值>        输出目录（默认 dist）
>   -v, --verbose           输出详细日志
>   -h, --help              显示帮助信息
>
> 位置参数:
>   target        构建目标（必填）
> ```

---

## `cli_result` — 解析结果

| 成员 | 类型 | 含义 |
|------|------|------|
| `command_name` | `String` | 命中的子命令名；没有命中为空串 |
| `spec` | `cli_command` | 命中的子命令定义（无子命令时是顶层定义） |
| `values` | `Dictionary` | 用户实际给出的选项值（dest → 值） |
| `arguments` | `Dictionary` | 位置参数名 → 值 |
| `argument_order` | `List` | 位置参数出现顺序 |
| `extra` | `List` | 多余的位置 token |
| `help_requested` | `Boolean` | 本次解析是否打印了帮助 |

### 取值方法

> ```tanex script
> *** cli_result.option = [*self, *name] => { ... };      # 取选项值，缺省回退注册时的默认值 #
> *** cli_result.flag = [*self, *name] => { ... };        # 取开关，缺省 false #
> *** cli_result.argument = [*self, *name] => { ... };    # 按名字取位置参数 #
> *** cli_result.argument_at = [*self, *index] => { ... }; # 按出现顺序取位置参数 #
> *** cli_result.has = [*self, *name] => { ... };         # 该选项/位置参数是否被提供 #
> ```
> **注意**：`has` 只看用户是否提供，默认值不算"提供"。所以要区分"用户显式传了默认值"和"没传"时用 `has`。

---

## `cli_command` — 子命令定义（高级用法）

顶层解析器和子命令共用同一种类型。需要直接操作时可用：

| 成员 / 方法 | 说明 |
|-------------|------|
| `name` / `description` | 名字与说明 |
| `options` / `option_order` | 选项定义与注册顺序（帮助文本按此顺序输出） |
| `aliases` | 别名 → dest 映射 |
| `positionals` | 位置参数定义列表 |
| `add_value_option` / `add_flag` / `add_positional` | 与 `cli_app.option` / `flag` / `positional` 同义 |

---

## 使用注意

- **顶层选项也能被解析**：子命令里查不到的选项会回退到顶层定义，因此 `app.flag("", "-q", "--quiet", "静默")` 注册的全局开关在 `demo -q build` 与 `demo build -q` 两种写法下都生效。
- **默认值不预填**：解析结果里只放用户真正给的选项，默认值在 `result.option()` 读取时回退。这样 `result.has()` 才能区分"没传"。
- **同一个选项重复出现**：只保留第一次的值。
- **没有短名/长名**：传空串即可，帮助文本会自动跳过。

---

## 版本历史

| 版本 | 变更 |
|------|------|
| 0.19.0 | 新增模块：`make_app`、`cli_app`、`cli_command`、`cli_result` |
