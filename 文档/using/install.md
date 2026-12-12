# 安装说明

> Tanex Script 解释器的获取与验证方式。

---

## 1. Windows 安装包

仓库的 `安装包/` 目录下提供 `TanexScript_Setup.exe`。运行安装程序后，可用安装目录中的 `main.exe` 执行程序：

```cmd
main.exe -v
main.exe hello.tsuc
```

安装程序会关联 `.tsuc` / `.tscc` 文件；具体关联命令以安装包实际写入的注册表项为准。

---

## 2. 从源码运行

### 系统要求

| 组件 | 版本要求 |
|------|----------|
| Python | 3.10+（使用了 `str | None` 等类型语法） |
| pip | 任意可用版本 |

### 步骤

```bash
# 1. 进入仓库核心目录
cd 核心

# 2. 安装依赖（仅 prompt_toolkit）
pip install -r requirements.txt

# 3. 验证
python main.py -h
python main.py -v
```

`requirements.txt` 只包含 `prompt_toolkit>=3.0.53`，用于交互式环境的语法高亮；缺失时 REPL 自动退化为普通 shell。

### 运行测试

```bash
python -m pytest 核心/tests/ -v
```

---

## 3. 验证安装

```bash
# 版本信息（输出形如 Tanex Script 1.5.0，以实际输出为准）
python main.py -v

# 新建 hello.tsuc 后直接运行源码（自动编译）
python main.py hello.tsuc

# 先编译再运行
python main.py -f=hello.tsuc -c
python main.py hello.tscc

# 启动交互式环境
python main.py -s
```

`hello.tsuc` 示例：

```tanex script
@ # Hello World 示例程序 #;
import "standard" = *std;
standard_output << "Hello, Tanex Script!\n";
```

---

## 4. 仓库目录结构

```
Tanex Script/
├── main.exe                  打包后的解释器入口
├── 安装包/                   Windows 安装程序
├── 核心/
│   ├── main.py               命令行入口
│   ├── cli_args.py           参数解析
│   ├── compile/              词法、语法、预处理、编译器
│   ├── runtime/              解释器、值类型、REPL、bootstrap.tscc
│   ├── library/              编译后的标准库产物（standard.tscl 等）
│   ├── standard_src/         标准库源码（main.tsuc、maths.tsuc 等）
│   ├── IDLE/                 图形化集成开发环境
│   └── tests/                测试套件
├── tane/                     包管理器（python -m tane）
├── 文档/                     本文档
└── 打包器/                   打包脚本与资源
```

引导库是 `核心/runtime/bootstrap.tscc`（运行时加载 `.tscc`，不是 `.tsuc`）；标准库产物位于 `核心/library/`。仓库中**没有** `exe`、`run/` 目录，也没有 `核心/examples/` 目录。

---

## 5. 常见问题

| 问题 | 解决方案 |
|------|----------|
| 找不到 `main.py` | 确认当前目录是 `核心/`，或使用 `main.exe` |
| 提示未知选项 | 带值选项必须写成 `-f=path` 形式，且没有 `run` / `compile` 子命令 |
| 文件不是 `.tsuc` / `.tscc` / `.tscl` | 短命令按后缀决定动作，其它后缀会报错 |
| REPL 无高亮 | 安装 `prompt_toolkit`，或检查 stdin 是否为终端 |
| 找不到标准库 | 用 `-L=<path>` 或 `TANEX_LIB_PATH` 追加库搜索目录 |

---

## 相关链接

- [命令行参数](cmdline.md) — 完整 CLI 参考
- [环境变量](envvars.md) — 配置库搜索路径
- [REPL 指南](repl.md) — 交互模式详细用法
- [教程：快速上手](../tutorial/intro.md) — 从零开始
