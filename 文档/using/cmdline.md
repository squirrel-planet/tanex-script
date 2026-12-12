# 命令行参数完整参考

> 解释器入口是 `核心/main.py`（源码运行）或仓库根目录的 `main.exe`（打包版本）。
> 下文示例均在 `核心/` 目录下执行；使用 exe 时把 `python main.py` 换成 `main.exe`。

---

## 总览

```bash
python main.py <path> [参数...]
python main.py [选项]
```

**没有子命令**：解释器不提供 `run`、`compile`、`repl`、`ast`、`tokenize`、`version`、`help` 之类的子命令，也不存在 `python -m tanex` 模块入口。所有动作都由位置参数或选项决定。

### 短命令

第一个参数不是选项、且是已存在的文件时，按后缀决定动作：

| 输入后缀 | 动作 |
|----------|------|
| `.tsuc` | 先编译成同名 `.tscc`，再运行 |
| `.tscc` | 直接运行 |
| `.tscl` | 直接运行（库文件，会给出警告） |

`path` 之后的全部参数原样透传给被运行的程序，程序内用内置 `args` 读取。

```bash
python main.py hello.tsuc
python main.py build/main.tscc arg1 arg2 "arg 3"
```

---

## 选项

带值选项**只接受 `=` 形式**（如 `-f=src/main.tsuc`），写成 `-f src/main.tsuc` 会报错。

| 选项 | 说明 |
|------|------|
| `-c`, `--compile` | 编译 `.tsuc` 为同名 `.tscc`；`-f=` 指向目录时把整个目录编译为同名 `.tscl` |
| `-r`, `--run` | 运行 `.tscc` / `.tscl`。它是参数边界，之后的全部 argv 原样透传；与 `-c` 组合且位于其后时表示先编译后运行 |
| `-q`, `--quiet` | 抑制普通信息，仅保留错误和警告 |
| `-f=<path>`, `--file=<path>` | 指定输入文件（或编译目录）路径 |
| `-t=<code>`, `--temp=<code>` | 直接编译并运行内联代码，不生成文件；与 `-c` / `-r` / `-i` / `-s` / `-f` / `-o` / `--omitted` 冲突 |
| `-o=<path>`, `--output=<path>` | 指定编译产物路径（只接受 `=` 形式）；单文件默认为输入同名 `.tscc`，目录默认为目录旁同名 `.tscl`。仅编译模式生效，与 `-c` / `-r` 组合时运行的是实际产物路径 |
| `--omitted=<bool>` | 编译产物是否去掉 `pos` 与注解（沿用原 min 行为）：真值 `true` / `1` / `t` / `T`，假值 `false` / `0` / `f` / `F`，默认假；仅编译模式生效 |
| `-i`, `--input` | 从控制台读入源码，Ctrl+D 结束；产物路径用 `-o=` 指定，兼容旧的 `-f=` 写法 |
| `-s`, `--shell` | 进入交互式环境（REPL） |
| `-d=<n>`, `--debug=<n>` | 断点调试，可重复指定多个行号 |
| `-a=<path>`, `--args=<path>` | 从 JSON 数组文件读取参数列表，展开插入当前命令行 |
| `-L=<path>`, `--library-path=<path>`, `--lib-path=<path>` | 追加库搜索目录，可重复 |
| `-h`, `--help` | 显示帮助并退出，须单独使用 |
| `-v`, `--version` | 显示版本并退出，须单独使用 |
| `-A`, `--allow-remote-import` | 允许 `import` 从 http/https 下载模块，默认关闭 |

### 常用组合

```bash
# 编译 hello.tsuc，产物固定为同目录的 hello.tscc
python main.py -f=hello.tsuc -c

# 编译并立即运行（产物仍会写入磁盘）
python main.py -f=src/main.tsuc -c -r

# 先编译后运行，并给程序传参
python main.py -f=src/main.tsuc -c -r arg1 arg2 "arg 3"

# 指定编译产物路径
python main.py -f=src/main.tsuc -c -o=build/main.tscc

# 产物去掉 pos 与注解（体积更小）
python main.py -f=src/main.tsuc -c --omitted=true

# 把库源码目录编译成 lib.tscl
python main.py -f=lib/ -c

# 直接运行内联代码
python main.py -t='standard_output << "hi\n";'

# 交互式环境与帮助、版本
python main.py -s
python main.py -h
python main.py -v
```

### 冲突与报错

- `-h` / `-v` 与任何其它选项冲突，必须单独使用。
- `-t=` 与 `-c` / `-r` / `-i` / `-s` / `-f=` / `-o=` / `--omitted=` 互斥。
- 重复指定输入文件、产物路径、`--omitted` 或简单标志会报错。
- 长命令模式下出现位置参数会报错，输入文件请用 `-f=<path>`。
- 未提供输入文件时报错；`-i` 输入模式是例外，源码来自控制台。
- 未知选项、空值、非法布尔值一律显式报错；`-m=` / `--mode=` 已移除，出现即按未知选项报错。

### 编译器没有的能力

编译产物统一为 TSAB 二进制（见[编译产物格式](../reference/compiled_format.md)），
不再提供格式选择。解释器**不提供**单独的 AST JSON 输出、Token 列表输出、`--bootstrap-path`、`--recursion-limit`、`--stack-size`、`--verbose` 等选项。编译产物路径可用 `-o=` 自定义；未指定时由输入路径决定（同名 `.tscc` 或目录同名 `.tscl`）。

---

## 环境变量

| 环境变量 | 作用 |
|----------|------|
| `TANEX_LIB_PATH` | 库搜索根目录，平台路径分隔符分隔，与 `-L=` 合并 |
| `TANEX_ALLOW_REMOTE_IMPORT` | 设为 1 / `true` / `yes` / `on` 时允许远程导入 |
| `TANEX_REMOTE_REFRESH` | 设为上述值之一时强制重新下载远程模块，忽略缓存 |

详见 [环境变量](envvars.md)。

---

## 与包管理器的区别

仓库根目录下的 `tane/` 是独立的**包管理器**，入口为 `python -m tane`，提供 `init`、`pack`、`add`、`install`、`remove`、`list`、`run`、`check` 子命令，用于管理 `.seed` 依赖包。它与解释器入口 `main.py` / `main.exe` 不是同一个命令，不要混用。

---

## 相关链接

- [安装说明](install.md) — 获取解释器
- [环境变量](envvars.md) — 运行时配置
- [REPL 指南](repl.md) — 交互模式
- [编译流程](compilation.md) — 编译器内部流程
- [教程：快速上手](../tutorial/intro.md) — 从零开始
