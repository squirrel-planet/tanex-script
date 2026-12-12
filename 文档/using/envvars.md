# 环境变量

> Tanex Script 解释器与 `tane` 包管理器支持的环境变量。

---

## 总览

| 环境变量 | 使用方 | 说明 |
|----------|--------|------|
| `TANEX_LIB_PATH` | 解释器 | 库搜索根目录，使用平台路径分隔符（Windows `;` / Unix `:`） |
| `TANEX_ALLOW_REMOTE_IMPORT` | 解释器 | 允许 `import` 从 http/https 下载模块，默认关闭 |
| `TANEX_REMOTE_REFRESH` | 解释器 | 强制重新下载远程模块，忽略缓存 |
| `TANEX_SCRIPT_HOME` | `tane` | 指向含 `main.py` 的解释器目录 |
| `TANE_CACHE_DIR` | `tane` | 覆盖包缓存目录 |

开关型变量取 1、`true`、`yes`、`on`（忽略大小写）视为开启，其它值均视为关闭。

---

## 详细说明

### `TANEX_LIB_PATH`

追加库搜索根目录，用于解析 `import` / `->` 的相对路径。

- 与命令行 `-L=<path>` / `--library-path=<path>` / `--lib-path=<path>` 合并使用，命令行选项可重复指定。
- 多个路径用平台分隔符分隔；Windows 用 `;`，Unix-like 用 `:`。
- 搜索顺序：当前文件所在目录 → 追加的库搜索根目录 → 标准库目录。

```bash
# Windows
set TANEX_LIB_PATH=C:\my_libs;D:\shared\libs

# Unix-like
export TANEX_LIB_PATH="/home/user/tanex_libs:/opt/tanex_libs"

# 命令行追加（只接受 = 形式）
python main.py -f=app.tsuc -c -r -L=./my_libs
```

### `TANEX_ALLOW_REMOTE_IMPORT` / `TANEX_REMOTE_REFRESH`

远程导入默认关闭。开启方式为设置环境变量，或使用命令行选项 `--allow-remote-import`：

```bash
export TANEX_ALLOW_REMOTE_IMPORT=1
export TANEX_REMOTE_REFRESH=1
python main.py -f=app.tsuc -c -r
```

`TANEX_REMOTE_REFRESH=1` 会忽略已有缓存重新下载。远程缓存目录位于当前工作目录下，且远程库内的相对导入被禁止。

### `TANEX_SCRIPT_HOME` / `TANE_CACHE_DIR`

这两个变量由 `tane` 包管理器读取：`TANEX_SCRIPT_HOME` 指向包含 `main.py` 的解释器目录（找不到时 `tane` 会报错并提示设置），`TANE_CACHE_DIR` 覆盖默认的包缓存位置。

---

## 不存在的环境变量

以下变量在实现中**没有任何读取点**，属于旧文档遗留的虚构配置，不要使用：

| 变量 | 实际情况 |
|------|----------|
| `TANEX_BOOTSTRAP_PATH` | 引导库路径在 `runtime/bootstrap.tscc` 中按固定候选位置查找，不可通过环境变量覆盖 |
| `TANEX_RECURSION_LIMIT` | 无对应配置；递归上限按 Tanex Script 函数调用层数固定为 1000 层，不可通过环境变量调整 |
| `TANEX_STACK_SIZE` | 无对应配置 |
| `TANEX_VERBOSE` | 无详细输出模式，只有 `-q` / `--quiet` 静默选项 |
| `TANEX_QUIET` | 静默只能通过 `-q` / `--quiet` 开启 |

同样地，`--bootstrap-path`、`--recursion-limit`、`--stack-size`、`--verbose` 也不是合法命令行选项。

---

## 相关链接

- [命令行参数](cmdline.md) — 完整 CLI 参考
- [安装说明](install.md) — 获取解释器
- [REPL 指南](repl.md) — 交互模式
