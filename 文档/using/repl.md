# REPL 交互模式详细指南

> 交互式环境由 `核心/runtime/repl.py` 实现，通过解释器的 `-s` / `--shell` 选项启动。

---

## 启动

```bash
# 源码运行（在 核心/ 目录下）
python main.py -s

# 打包版本
main.exe -s

# IDLE 的 Shell 窗口内部使用的等价命令
python -u main.py -s
```

没有 `repl` 子命令，也没有 `--verbose` 之类的 REPL 启动选项。启动后输出：

```
Tanex Script 交互式环境
每条语句以 ; 结尾后立即执行
Ctrl+D 打开菜单，Ctrl+C 清除当前输入
>>>
```

非交互输入（stdin 不是终端）时自动退化为普通 shell，功能相同但无语法高亮。

---

## 基本操作

- **提示符**：`>>> ` 等待新语句，`... ` 表示上一条语句尚未完整。
- **执行时机**：语句以分号 `;` 结尾后立即编译执行；换行本身只是空白，不终结语句。
- **Ctrl+C**：清除当前未完成的输入，不退出环境。
- **Ctrl+D**：打开菜单，而不是直接退出。

```tanex script
>>> 1 + 2;
3
>>> "abc";
<string: 64621, data = abc>
>>> list{};
<list: 64643, _space_size = 0, data = 64662, capacity = 8, size = 0>
>>> * x = 10;
>>> import "standard" = *std;
>>> std.if(true, {
...     $ "yes";
... }, {
...     $ "no";
... });
<none_type: 520>
```

### 结果输出格式

shell 不直接使用 `string` 特殊成员的文本，而是把返回值按解释器**兜底的结构化转储**输出，这样程序用 `output` 打印的文本与语句的返回值在回显里一眼可分：

| 返回值 | 回显 |
|------|------|
| 整数等解释器标量 | 直接输出数值，如 `3` |
| 数据实例（`string` / `list` / `number` / 自定义类型） | `<类型: 地址, 成员 = 值>`，如 `<string: 64621, data = abc>` |
| 类型对象 | `<type 名称: 地址>`，如 `<type list: 10>`，不展开成员 |
| `none` | `<none_type: 地址>` |

- 冒号后是对象在地址空间中的编号，每次运行都不同。
- 类型对象（`type_type` 的实例）不走成员转储，仍按 `<type …>` 显示，避免把类当成数据展开。
- 赋值、`import` 以及带 `*` / `**` / `***` 前缀的声明语句不打印结果。
- 该格式只用于 shell 回显，不影响程序内 `output` 的输出。

### Ctrl+D 菜单

普通 shell 下的菜单：

| 选择 | 动作 |
|------|------|
| 1 | 退出交互式环境 |
| 2 | 进入帮助模式 shell |
| 3 | 提示当前不在帮助模式，回到菜单 |

帮助模式 shell 的提示符为 `help> `，其菜单为 `1. 退出`、`2. 退出帮助 shell`。

### 帮助模式

| 输入 | 动作 |
|------|------|
| `+` | 列出所有已定义类型的 `addition` 注解与 `integer` 注解 |
| 名称，如 `standard.output()` | 查询对应注解，没有内容时输出「无帮助内容」 |

帮助模式同样用 Ctrl+D 打开菜单退出。

---

## 用 `exit` 退出 REPL

在 REPL 中投出 `exit` 值会**立即结束 REPL 循环**，并把 `exit_code` 作为进程退出码返回，不打印任何错误或警告：

```tanex script
>>> <- exit{0};
```

```tanex script
>>> <- exit{3};
# 进程以退出码 3 结束，无错误输出 #;
```

- `exit{}` 默认退出码 `0`；`exit{n}` 指定整数退出码。
- `exit` 继承 `projectile`，但**不可被 `|` 尝试结构捕获**，所以不能用它做"可拦截的退出"。
- `exit{n}.throw();` 与 `<- exit{n};` 等价。
- IDLE 等以子进程方式运行官方 REPL 的工具，子进程会随 `exit` 一起结束。
- 详见 [错误处理：顶层未捕获处理与退出](../reference/errors.md#5-顶层未捕获处理与退出)。

---

## 用 `exit` 退出 REPL

在 REPL 中投出 `exit` 值会**立即结束 REPL 循环**，并把 `exit_code` 作为进程退出码返回，不打印任何错误或警告：

```tanex script
>>> <- exit{0};
```

```tanex script
>>> <- exit{3};
# 进程以退出码 3 结束，无错误输出 #;
```

- `exit{}` 默认退出码 `0`；`exit{n}` 指定整数退出码。
- `exit` 继承 `projectile`，但**不可被 `|` 尝试结构捕获**，所以不能用它做"可拦截的退出"。
- `exit{n}.throw();` 与 `<- exit{n};` 等价。
- IDLE 等以子进程方式运行官方 REPL 的工具，子进程会随 `exit` 一起结束。
- 详见 [错误处理：顶层未捕获处理与退出](../reference/errors.md#5-顶层未捕获处理与退出)。

## 没有的功能

以下写法来自早期文档，**当前实现不支持**：

- `:q`、`:h`、`:ast`、`:tokens`、`:vars`、`:clear`、`:history`、`:load`、`:save`、`:edit` 等冒号命令一律不存在。
- 没有持久化的历史文件（会话历史保存在内存中），没有自动补全与反向搜索，也没有外部编辑器集成。
- 没有版本横幅，启动时只显示上面三行提示。

历史记录使用 prompt_toolkit 的 `InMemoryHistory`，仅在当前会话内可用上下键浏览。

---

## 其它输入方式

| 方式 | 命令 | 说明 |
|------|------|------|
| 交互式环境 | `python main.py -s` | 每条完整语句立即执行 |
| 控制台批量输入 | `python main.py -i -f=out.tscc` | 从控制台读入整段源码，Ctrl+D 结束，编译到 `-f=` 指定路径 |
| 内联代码 | `python main.py -t='<code>'` | 直接编译并运行内联代码，不生成文件 |

---

## 示例会话

```bash
$ python main.py -s
Tanex Script 交互式环境
每条语句以 ; 结尾后立即执行
Ctrl+D 打开菜单，Ctrl+C 清除当前输入
>>> import "standard" = *std;
>>> standard_output << "Hello REPL!\n";
Hello REPL!
>>> * square = [*x] => { $ x * x; };
>>> square(5);
25
>>> ^D
Ctrl+D 菜单
1. 退出
2. 帮助模式 shell
3. 退出帮助 shell
请选择: 1
```

---

## 相关链接

- [命令行参数](cmdline.md) — `-s` / `-i` / `-t=` 选项
- [环境变量](envvars.md) — 运行时配置
- [教程：快速上手](../tutorial/intro.md) — 入门示例

---

## 用  退出 REPL

详见 [错误处理](../reference/errors.md#5-顶层未捕获处理与退出)。 不报错、不被  捕获，直接结束 REPL 并以 n 为进程退出码。
