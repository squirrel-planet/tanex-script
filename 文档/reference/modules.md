# 模块系统

> 对标 [Python Modules](https://docs.python.org/zh-cn/3.16/reference/import.html)
>
> Tanex Script 模块系统基于**文件/文件夹/编译库**三种形式，通过表达式符号 `import` / `->` 引入。模块加载为 `Library` 类型句柄(`import`)或直接展开到当前作用域(`->`)。

---

## 1. 模块概念与文件后缀

| 后缀/形式 | 名称 | 含义 | 典型用途 |
|-----------|------|------|----------|
| `.tsuc` | Tanex Script Uncompiled Code | 源码文件，文本格式 | 开发编写、分发源码 |
| `.tscc` | Tanex Script Compiled Code | 编译产物，JSON AST | 解释器直接加载执行，启动快 |
| `.tscl` | Tanex Script Compiled Library | 编译库，二进制打包多 `.tscc` | 标准库分发、大型库发布 |
| 目录/ | 库文件夹 | 含 `main.tsuc` 等的目录 | 源码库开发、多文件组织 |
| `.py` | Python 模块 | 位于 `library/` 下的 Python 模块/包 | Python 能力桥接、扩展生态 |
| `http(s)://…` | 远程模块 | 从 HTTP(S) 服务下载到工作目录缓存后加载 | 远程模块仓库分发 |

远程模块与本地模块共用同一套加载管线：按 URL 后缀判定为 `.tscc` / `.tscl` / `.tsuc` / `.py`，落盘后按对应类型处理；后缀不对时按 `.tsuc` 源码编译并给出警告。

**编译流向**：
```
.tsuc (源码) --编译器--> .tscc (JSON AST)
.tscc 可直接运行
多个 .tscc --打包器--> .tscl (二进制库)
库文件夹 --编译器--> .tscl
```

---

## 2. `import` 与 `->` 语义对比

| 特性 | `import expr` | `-> expr` |
|------|---------------|-----------|
| **产生句柄** | ✅ `Library` 类型常量 | ❌ 无句柄 |
| **作用域污染** | 无(仅句柄绑定到标识符) | 是(文件所有顶层声明展开到当前作用域) |
| **命名引入** | ✅ `import expr = *name` | ❌ 不支持 |
| **列表批量** | ✅ `import [e1,e2] = [*n1,*n2]` | ✅ `-> [e1,e2]`(不支持命名) |
| **动态路径** | ✅ 运行时求值表达式 | ✅ 运行时求值表达式 |
| **注解隔离** | ✅ 库独立注解空间 | ⚠️ 注解合并到当前顶层 `annotations` |
| **典型场景** | 标准库、大型库、需隔离命名空间 | 小工具库、脚本快速引用、REPL 探索 |

**核心区别**：`import` 保持**命名空间隔离**，`->` 进行**作用域合并**。

---

## 3. 引入形式完备

### 3.1 单条引入

```tanex script
import "standard";                         # 绑定到标识符 standard #;
-> "standard";                             # 展开标准库所有顶层声明 #;
import "lib.tsuc";                         # 路径为字符串字面量 #;
import "lib" + suffix;                     # 路径为动态表达式 #;
import "https://host/lib/standard.tscl";   # 远程模块(需先开启远程导入) #;
import "localhost:8000/standard" = *std;  # 省略 scheme 按 http 处理；无后缀会按 .tsuc 编译并警告 #;
```

### 3.2 命名引入(仅 `import`)

```tanex script
import "maths.tsuc" = *m;        # 库实例地址引用绑定到 m #;
import "lib_" + suffix = *mylib; # 动态路径 + 命名 #;
# -> "lib" = *m;  # ❌ 报错：-> 不支持命名引入
```

- `=` 后**必须**为 `*name` 形式(地址引用绑定)，裸标识符 `name` 报错
- 绑定的标识符为**常量**(`***` 语义)，不可重新赋值

### 3.3 列表批量引入

```tanex script
import ["maths", "random"];           # 分别绑定到 maths、random #;
import ["maths", "random"] = [*m, *r]; # 绑定到 m、r #;
-> ["maths", "random"];               # 依次展开两个文件 #;
# -> ["a", "b"] = [*x, *y];  # ❌ 报错：-> 不支持列表命名
```

- 路径列表每个元素可为任意表达式，运行时逐个求值
- 路径列表与名称列表(若存在)长度**必须一致**，否则报错
- 路径列表不能为空

### 3.4 Python 模块引入

Python 模块与 Tanex Script 库共用同一套 `import` / `->` 路径解析，文件统一放在安装目录的 `library/` 下。

**职责划分**：引入阶段完全复用 library 的候选搜索、编译与歧义规则；引入之后，成员访问形态保持旧 `python_api.xxx` 的样子（区别只是需要先显式引入）。

```tanex script
import "python_api" = *python_api;        # 整个 Python 包作为 library 句柄 #;
import "python_api/web_fetch" = *wf;      # 单个 .py 模块作为 library 句柄 #;
-> "python_api/demo";                     # 把模块公开成员展开到当前作用域 #;
```

- Python 模块**不再全局注入**，使用前必须显式引入；旧的 `python_api.demo.add(...)` 写法需要先写 `import "python_api" = *python_api;`。
- 含 `__init__.py` 的 Python 包以 `__init__.py` 为主入口，子模块/子包按目录结构登记为库成员，首次访问时才真正导入。
- 投影为 `library` 类型，公开成员由 `__all__` 决定；Python 侧运行期的成员改动会被 Tanex Script 侧读到。

---

## 4. 路径解析算法

### 4.1 编译阶段

`import` / `->` 的操作数**一律原样保留为表达式 AST**：编译期不解析路径、不重写绝对路径、不编译依赖文件、不构建依赖图。字符串字面量与非字面量表达式在编译产物中形状一致。编译阶段只负责生成 AST 与收集注解（注解由 parser 记录到 `annotations` / `annotation` 字段）。

### 4.2 运行时阶段(统一入口)

所有 `import` / `->` 都在运行时求值：
1. 求值操作数得到字符串路径（列表形式逐项求值）
2. 调用 `_resolve_import_path` 解析：本地候选搜索、歧义消除、`library/` 搜索；远程地址先下载到缓存
3. `.tsuc` 首次引用时编译为 `.tscc`（产物写在源文件同目录），`.py` 交给 Python 模块桥接
4. 交由 `_load_library_module` / `_include_single` 加载
5. 循环导入由运行时检测，同名标识符覆盖并给出警告

### 4.3 歧义消除规则

| 情况 | 处理 |
|------|------|
| 工作目录下同名多内容(`lib/`、`lib.tsuc`、`lib.tscc`、`lib.tscl`、`lib.py`) | 报错，提示加后缀避免歧义：文件夹加 `/`、文件加后缀名(如 `lib.py`)、或写绝对路径 |
| `.py` 与同名库文件(如 `sth.tscl`)共存 | 报歧义错误，必须写 `sth.py` 或 `sth.tscl` 显式消歧 |
| 同名文件夹与 `.tscl` 同时存在 | 裸名导入 `.tscl`；要导入文件夹需加 `/`(如 `"lib/"`) |
| 同名 `.tsuc` 与 `.tscc` 同时存在 | `.tscc` 视为编译产物，**不触发歧义**，优先 `.tscc` |
| 引入 `"standard"` 但本地也有 `standard` | 报错歧义，提示用绝对路径区分(标准库在安装目录 `run/` 下) |
| 导入后发现同名标识符已存在 | **覆盖**，并给予**警告** |
| 库内部同名内容重复(如 `a.tscc` 与 `a.tsuc` 同在库中) | 报错 |

### 4.4 标准库优先级

- 裸名 `"standard"` **优先解析为安装目录标准库**(`run/standard.tscl` 或 `run/standard/`)
- 本地同名库需用绝对路径或 `./standard` 显式指定

### 4.5 远程导入

**开启方式**：默认关闭。命令行 `--allow-remote-import`，或环境变量 `TANEX_ALLOW_REMOTE_IMPORT=1`。未开启时写远程地址会报「远程导入默认关闭」。

**地址形式**：`http://`、`https://`；省略 scheme 的 `localhost:8000/standard`、`localhost/standard` 按 `http://` 处理。其余裸路径仍按本地路径解析，Windows 盘符不受影响。

**后缀判定**：只看 URL 路径的后缀（大小写不敏感，忽略 query），不检查内容。

| 后缀 | 处理方式 |
|------|----------|
| `.tsuc` | 落盘后编译为 `.tscc` 再加载 |
| `.tscc` | 直接按编译产物加载 |
| `.tscl` | 直接按编译库加载 |
| `.py` | 交给 Python 模块桥接 |

其它后缀（含 `.txt`）或无后缀：一律按 `.tsuc` 源码编译后运行，并**抛出警告**「后缀名不是 .tsuc / .tscc / .tscl / .py；已按 .tsuc 源码编译后运行」。若服务端返回的不是 Tanex Script 源码，请在 URL 上使用正确的后缀名。

**缓存**：内容落在当前工作目录的 `.tanex_remote/`，以 URL 的 SHA-256 前 24 位命名并附判定出的后缀，旁附 `.meta.json`。默认强缓存（命中不再请求），`TANEX_REMOTE_REFRESH=1` 强制重新下载；删除该目录即可清空缓存。

**限制**：

- 只支持 http/https，地址不允许携带凭据；请求超时 10 秒，单模块上限 8 MiB
- 只允许同源重定向，不允许跨主机跳转
- 远程库内部的相对 `import` 一律拒绝，必须使用完整远程地址
- 远程代码在当前地址空间与全局作用域执行，等价于执行任意代码，仅对可信源开启

---

## 5. 库初始化顺序

1. **依赖加载**：编译阶段不收集依赖；运行时按语句顺序解析并加载 `import` 目标，`.tsuc` 首次引用时编译为 `.tscc`
2. **循环依赖检测**：运行时检测，形成环时报错；同一路径同一名称的重复导入会去重
3. **库加载执行**：
   - 打开 `.tscc`/`.tscl`，解析 AST 语句列表
   - 在**当前地址空间和全局作用域**中逐条执行库语句(与用户代码共享环境)
   - 库顶层 `$`/`return`：返回整数作为库加载结果(通常忽略)，非整数报错
4. **main 入口逻辑**(库文件夹/`.tscl`)：
   - 若库含 `main.tsuc`/`.tscc`：执行该文件作为库初始化
   - 嵌套 `main/` 目录：取**最深层** `main/main/.../main.tsuc`
   - 无 main 文件：不报错，但需用户手动引入库内内容
5. **嵌套库展开**：库中包含其他 `.tscl` 时，**不直接写入**编译产物，而是将内部文件**重新写入**外层 `.tscl`(扁平化)

---

## 6. 可见性控制：`public`

### 6.1 语法

```tanex script
*** public = ["func1", "Type1", "CONST1"];
```

- 仅在**文件级**(模块文件顶层)有效
- 值为 `List`，元素为允许外部访问的标识符字符串

### 6.2 行为

| `public` 声明 | 效果 |
|---------------|------|
| 未声明 | 默认**所有**顶层标识符公开(可被 `import` 访问) |
| 声明空列表 `[]` | **无内容公开**(完全私有) |
| 声明列表 | **仅列出标识符**可被外部 `import` 访问，其余不可见 |

- `->` 引入**不受 `public` 限制**(直接展开所有顶层声明)
- 库文件夹 `main.tsuc` 中的 `public` 控制整个库的导出面

### 6.3 示例

```tanex script
# lib.tsuc #;
*** internal_helper = [*x] => { $ x + 1; };
*** public_api = [*x] => { $ x * 2; };
*** public = ["public_api"];  # 仅导出 public_api #;
```

```tanex script
# 用户代码 #;
import "lib" = *lib;
lib.public_api(5);   # => 10 ✅ #;
# lib.internal_helper(5);  # ❌ 报错：成员不存在
```

### 6.4 库级配置：`config.tsuc` 与 `library_*`

较大库可放一个可选的 `config.tsuc`，提供**库级**设置。库级声明一律加 `library_` 前缀，与文件级声明区分，形成三层可见性：

| 层级 | 声明 | 过滤对象 |
|------|------|----------|
| 库级 | `config.tsuc` 中的 `library_public` | 库文件夹里的**文件**（哪些文件对外挂载） |
| 文件级 | 各文件的 `public`；Python API 的 `__all__` | 文件里的**标识符** |
| 类型级 | 类型内的 `readonly` 等特殊成员 | 该类型对象的**成员访问权** |

`library_public` 是字符串列表，元素为相对库根的文件路径（无 `.tscc` 后缀）：

```tanex script
# config.tsuc #;
*** library_public = ["main", "maths", "encoding/ascii"];
*** public = [];  # 配置文件自身内部标识符不对外公开 #;
```

- 列出的文件对外挂载为子库并提升符号；**未列出的文件是库内依赖**，只供库内引用，不对外挂载、不提升符号、不进入库公开面
- `main` 块始终加载为库根，不受 `library_public` 限制；配置文件自身也始终加载，但其内部标识符（如 `library_public`）因 `public = []` 不暴露
- 未放 `config.tsuc` 时行为与以前一致：所有文件默认对外可见

**查找规则**（与查找 `main` 一致）：
- 同一目录出现多个候选（`config.tsuc` / `config.tscc` / `config.tscl` / `config/`）→ 报错
- 唯一候选是 `config/` 目录时递归到**最深层**
- 编译时把配置统一编译为库产物中的 `/config.tscc` 块，与源文件所在层级无关

**示例**：`standard` 库的 `maths_extended.tscc` 是 `maths` 引入的 Python 后端依赖，未列入 `library_public`，因此外部不能访问 `std.maths_extended`；相应能力由 `std.maths` 的包装函数（`std.maths.sine`、`std.maths.floor` 等）提供。

### 6.5 子模块薄入口的写法约定（库开发者必读）

`.tscl` 库把各模块编译成 `/maths.tscc` 这类**内部块**，而 `import "standard/maths"` 走的是物理文件解析。要让子模块路径可用，需在库目录下放一个**薄入口文件**（如 `library/standard/maths.tscc`），内容只有「引入上级库 + 白名单」两件事。

**推荐写法**：

```tanex script
# library/standard/bit.tscc #;
-> "../standard";             # 展开库根，不建立任何句柄 #;
*** public = ["bit_and", "bit_or", "bit_xor", "bit_not",
              "bit_left_shift", "bit_right_shift", "to_binary", "to_decimal"];
```

三条约定：

| 约定 | 原因 |
|------|------|
| 用 `->` 而不是 `import ... = *名字` | `import` 会建立库句柄；旧写法固定用 `std` 作句柄，用户自己写了 `import "standard" = *std;` 之后再导入子模块，就会撞上「常量不可修改: 常量地址」的内部错误 |
| 路径写 `"../standard"`（指向**上级**目录的库产物） | 入口文件位于 `library/standard/` 内，上级目录才是 `library/standard.tscl`；写成 `"./standard"` 会解析到入口自己所在目录，形成自我递归 |
| 必须声明 `*** public` 白名单 | 展开会把库根的全部顶层符号带进本文件作用域，没有白名单时入口会把整个 `standard` 的导出面暴露成自己的导出面 |

**例外：不能纯展开的两个模块**

| 模块 | 现象 | 对策 |
|------|------|------|
| `random` | 块内函数 `random` 与块名同名，提升到库根时被跳过，展开后拿到的 `random` 是**子库句柄**而不是函数 | 改用显式转发：`import "../standard" = *standard_library_root;` + `*** random = standard_library_root.random.random;` |
| `encoding/ascii` | `upper` / `lower` / `is_digit` / `is_alpha` / `is_space` 与 `unicode` 块同名，按块顺序后者覆盖前者，展开后会拿到 Unicode 版本 | 同上，显式转发 `standard_library_root.encoding.ascii.*`，保证拿到的确实是 ASCII 版本 |

显式转发时句柄名**不要用 `std`**（会与用户句柄冲突），`standard_library_root` 是 `standard` 库内部的约定名。

> **不要**在同目录同时放同名 `.tsuc` 与 `.tscc`：运行期路径解析会把二者视为两个内容并报「存在多个可引用内容」的歧义错误。薄入口只保留 `.tscc`。

---

## 7. 库注解隔离机制

- `import "lib" = *h;` 时，`lib` 的编译产物 `annotations` 字段写入**独立注解空间**(以库句柄为键的子表)
- 顶层 `?? name` **不**包含库内部注解
- 跨库读取：`?? lib.member` 访问库独立空间中的 `member` 注解
- 文件级注解：`?? lib` 读取库的 `annotation` 字段

```tanex script
# lib.tsuc #;
@ my_func # 库内函数文档 #;
*** my_func = [] => { $ 1; };

# 用户代码 #;
import "lib" = *lib;
?? my_func;        # => none (顶层无此注解) #;
?? lib.my_func;    # => "库内函数文档" ✅ #;
?? lib;            # 文件级注解 #;
```

- `-> "lib";` 引入时：库注解**合并**到当前顶层 `annotations`(键冲突覆盖警告)

---

## 8. REPL 内置常量

REPL 会话与脚本运行同理注入以下常量：

| 常量 | 脚本运行值 | REPL 值 | 说明 |
|------|------------|---------|------|
| `path` | 当前脚本绝对路径 | `none` | REPL 无脚本文件 |
| `program_path` | 解释器安装目录 | 同左 | 如 `C:/Program Files/TanexScript` |
| `args` | 命令行参数列表 | `[]` | REPL 通常为空 |

**用途**：`import program_path + "/lib/extra.tsuc"` 在 REPL 与脚本中均可工作。

---

## 相关链接

- [教程：函数与模块](../tutorial/functions_modules.md) — 高阶函数、模块组织、public 控制
- [语言参考：语句](statements.md) — 导入语句语法
- [标准库参考](../library/) — 8 个标准库模块
- [专题指南：模块组织](../howto/module_organization.md) — 目录结构、main.tsuc、内部模块