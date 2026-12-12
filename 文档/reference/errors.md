# 错误处理

> 对标 [Python Exceptions](https://docs.python.org/zh-cn/3.16/reference/compound_stmts.html#try-statements)
>
> Tanex Script 错误处理基于**表达式级尝试结构** `left | *err : catch : else`，配合一元 `<-` 抛出。无 `try/catch` 语句块语法。

---

## 1. 可投出值类型层级

引导库以 `projectile` 作为可投出值的基类型；`issue` 继承 `projectile` 并定义 `what`，`error` 与 `warning` 继承 `issue`（不再各自定义 `what`），`exit` 直接继承 `projectile`。`error` 之下再细分出十三个错误子类型，供运行时错误按类别标注。`<-` **不限制操作数类型**，任意值（含字符串、整数）仍可投出并被 `|` 捕获。

```
type_type
  └─ projectile              可投出值基类型，定义 throw()
       ├─ issue              问题基类型，含 what（error / warning 的公共父类型）
       │    ├─ error         错误，含 what（继承自 issue）
       │    │    ├─ type_error           类型不匹配或类型不支持某操作
       │    │    ├─ name_error           变量、符号、类型名不存在，标识符重复声明
       │    │    ├─ attribute_error      成员不存在、不可读写或外部只读
       │    │    ├─ import_error         import / -> 导入失败
       │    │    ├─ index_error          下标不支持、越界或结果不可写
       │    │    ├─ key_error            字典中不存在所访问的键
       │    │    ├─ arg_error            实参数量不符或参数声明不合法
       │    │    ├─ value_error          值本身不合法
       │    │    ├─ arith_error          算术定义域不成立（如负指数）
       │    │    ├─ zero_division_error  整数除法或取余的除数为 0
       │    │    ├─ control_error        递归超限、跳出层数不足
       │    │    ├─ io_error             文件读写失败、编译产物解析失败
       │    │    └─ keyboard_interrupt   Ctrl+C 键盘中断，可被 | 捕获
       │    └─ warning       警告，含 what（继承自 issue）
       └─ exit               含 exit_code
```

| 类型 / 来源 | 触发方式 | 特征 | 处理方式 |
|------|------|------|----------|
| **可投出值基类** | `<- projectile{...}` | `Projectile` 实例，含 `throw()` | `|` 捕获，`catch` 块处理 |
| **问题基类** | `<- issue{...}` | `Issue` 实例，含 `what`、`throw()` | `|` 捕获，`catch` 块处理 |
| **用户抛出错误** | `<- error{...}` | `Error` 实例，含 `what`、`throw()` | `|` 捕获，`catch` 块处理 |
| **错误子类型** | `<- type_error{...}` 等 | `Error` 的实例，含 `what`、`throw()` | `|` 捕获，可用 `type_of(e)` 区分 |
| **用户抛出警告** | `<- warning{...}` | `Warning` 实例，含 `what`、`throw()` | `|` 捕获，`catch` 块处理 |
| **退出信号** | `<- exit{...}` | `Exit` 实例，含 `exit_code` | **不可被 `|` 捕获**，不报错，直接静默退出 |
| **运行时内部错误** | 变量未定义、成员不存在、类型不支持运算、除零(整除/取余)、跳出层数不足等 | 运行时按类别构造对应子类型错误实例 | `|` 捕获(错误值为 `Error` 子类型实例或信息字符串) |
| **编译期错误** | 语法错误、类型错误(静态) | 编译器报错，不产生 `.tscc` | 无法用 `|` 捕获(编译阶段失败) |

> 导入路径解析（含歧义、找不到目标、远程下载失败）均发生在**运行时**，属于运行时错误。

### 1.1 错误子类型

运行时错误抛出后转成对应子类型实例，`catch` 块可用 `type_of(e)` 判断类别。`type_of` 返回**精确类型**，但类型对象的 `==` 按继承表匹配，因此 `type_of(e) == error` 对子类型实例同样为真；需要区分具体子类型时直接与该子类型比较。

| 类型 | 含义 | 典型消息 |
|------|------|----------|
| `type_error` | 类型不匹配，或该类型不支持某操作 | `类型不支持运算: -`、`不可调用的值` |
| `name_error` | 变量、符号、类型名或注解不存在，标识符重复声明 | `变量未定义: x`、`类型未定义: y` |
| `attribute_error` | 成员不存在、不可读取、不可写入或外部只读 | `成员不存在: x`、`成员外部只读: y` |
| `import_error` | `import` / `->` 路径解析失败、库文件找不到、python_api 模块加载失败 | `找不到库文件: a.tscl` |
| `index_error` | 下标操作不被支持、越界，或下标结果不提供可写地址 | `list: 下标越界` |
| `key_error` | 字典中不存在所访问的键（引导库 `dictionary.index` 对缺键仍返回 `none`，该类型供库与用户代码显式抛出） | `key_error{"缺键: a"}` |
| `arg_error` | 实参数量不符，或参数声明写法不合法 | `缺少参数: x`、`参数过多: 期望 1 个参数` |
| `value_error` | 值本身不合法 | `无效的地址`、`无效的字符码: 1114112` |
| `arith_error` | 算术定义域不成立 | `不支持负指数` |
| `zero_division_error` | 整数除法或取余的除数为 0 | `除数不能为 0`、`模运算除数不能为 0` |
| `control_error` | 控制流错误 | `递归超限`、`$ 跳出深度超出调用层级: 3` |
| `io_error` | 输入输出失败 | `无法打开输出文件: x.txt` |
| `keyboard_interrupt` | Ctrl+C 键盘中断（被 `|` 捕获时构造，见 7 节） | `键盘中断（Ctrl+C）` |

```tanex script
{ * x = [1, 2][5]; } | *e : {
    type_of(e) == index_error ? { standard_output << "越界"; } : { e.throw(); };
};
```

> 引导库自身抛错同样使用这些子类型（如 `list.slot` 越界抛 `index_error`）。顶层未被 `|` 捕获的抛出值会转成运行时错误，错误提示中显示其类型。

### 1.2 成员

| 类型 | 成员 | 类型 | 说明 |
|------|------|------|------|
| `projectile` | `throw()` | 方法 | 重新抛出，等价 `<- self;`；`issue`、`exit` 通过继承获得 |
| `issue` | `what` | `String` | 说明文字，由 `issue.initialize` 定义，构造默认 `''` |
| `error` | `what` | `String` | 错误信息文本，继承自 `issue`，不自行定义 |
| `warning` | `what` | `String` | 警告信息文本，继承自 `issue`，不自行定义 |
| `exit` | `exit_code` | `Integer` | 进程退出码，由 `exit.initialize` 定义，构造默认 `0` |

> `projectile` 只定义 `throw()`，**不定义** `what`；`issue` 定义 `what` 与 `initialize`，`error` 与 `warning` 只声明继承 `issue`，不再各自定义 `what` 或 `initialize`。`exit` 不定义 `what`。十三个错误子类型同样只声明继承 `error`，不额外定义成员。

---

## 2. 构造与抛出

### 2.1 `issue{...}` / `error{...}` / `warning{...}` / `exit{...}`

- **语法**：`issue{"message"}`、`error{"message"}`、`warning{"message"}`、`exit{0}`、`exit{}`（类似类型构造，实为引导库提供的构造函数）
- 返回对应类型实例；`issue`/`error`/`warning` 的构造参数为 `what` 文本，省略时默认空字符串；`exit` 的构造参数为整数退出码，省略时默认 `0`
- `error` 与 `warning` 的构造器来自 `issue`，自身不定义构造器

### 2.2 `<-` 抛出

- **签名**：`<- expression`
- 求值 `expression` 得值 `v`，抛出内部 `throw_signal(v)`
- **例外**：`v` 为 `exit` 或其子类型实例时，抛出内部 `ExitSignal(exit_code)`，**立即静默终止程序**：不打印任何错误、不被 `|` 捕获
- 传播规则：`throw_signal` 向上穿透函数调用、代码块执行、控制流函数，直到遇到 `|` 尝试结构或顶层入口；`ExitSignal` 直接穿透到顶层入口

```tanex script
<- error{"invalid argument"};           # 抛出 Error #;
<- warning{"deprecated: use v2"};       # 抛出 Warning #;
<- "raw string error";                  # 抛出任意值(字符串)，仍然合法 #;
<- exit{0};                             # 静默退出，退出码 0 #;
<- exit{2};                             # 静默退出，退出码 2 #;
```

> `exit{n}.throw()` 与 `<- exit{n};` 等价，因为 `throw()` 由 `projectile` 继承，内部仍是 `<- self;`。

---

## 3. 尝试结构详解

> **签名**：`left | *err : catch_block : else_block`
> 详见 [表达式：尝试结构](expressions.md#尝试结构-lefterr--catch--else)

### 3.1 执行语义步骤

1. 执行 `left`(任意表达式)
2. **成功**：
   - 若有 `else_block`：执行 `else_block`，返回其值
   - 无 `else_block`：返回 `left` 的值
3. **报错**：
   - 捕获错误值 `err_val`(`<-` 抛出的值、运行时错误信息等)
   - 在**当前作用域**声明/覆盖 `*err` 绑定 `err_val`
   - 执行 `catch_block`，返回其值
4. `catch_block`/`else_block` 内部异常可被外层 `|` 捕获(嵌套捕获)

> `ExitSignal` 不属于"报错"，不进入第 3 步，`catch_block` 不会执行，也没有任何错误信息输出。

### 3.2 错误绑定作用域

- `*err` 在**尝试结构所在作用域**声明/覆盖
- `catch_block` 可直接访问 `err`
- `catch_block` 执行完毕后，`err` 变量保留在作用域中(可后续访问)

```tanex script
{ <- error{"oops"}; } | *e : { $ e.what; } : { $ "ok"; };
e.what;  # => "oops" (catch 结束后仍可访问) #;
```

### 3.3 成功分支可选

```tanex script
# 无 else 分支 #;
{ $ "success"; } | *e : { $ "caught: " + e.what; };  # => "success" #;

{ <- error{"fail"}; } | *e : { $ "caught: " + e.what; };  # => "caught: fail" #;
```

---

## 4. 标准库错误分类与错误码约定

> Tanex Script **无统一整数错误码体系**。错误以**值**形式携带信息，主要通过 `Error.what` 文本区分。标准库约定以下错误消息前缀：

| 前缀 | 含义 | 示例 |
|------|------|------|
| `arg_error:` | 参数类型/数量/值不合法 | `arg_error: expected integer, got string` |
| `index_error:` | 下标越界 | `index_error: index 5 out of range [0, 3)` |
| `type_error:` | 类型不支持运算/操作 | `type_error: Type has no addition special member` |
| `import_error:` | 模块导入失败 | `import_error: ambiguous path 'lib'` |
| `const_error:` | 常量修改尝试 | `const_error: cannot assign to constant` |
| `arith_error:` | 算术域错误(整除/取余除零) | `arith_error: division by zero in integer divide` |
| `control_error:` | 控制流错误(跳出层数不足等) | `control_error: multi-level return depth exceeded` |

**建议**：用户代码抛出错误时遵循前缀约定，便于 `catch` 块按前缀分类处理。运行时内部错误的类别不再靠前缀判断，改用错误子类型配合 `type_of(e)`。

---

## 5. 顶层未捕获处理与退出

- 程序执行过程中抛出错误且**无 `|` 捕获**到达顶层入口：
  1. 打印错误信息到终端，首行为 `运行时错误（类型名）`，类型名取错误子类型（如 `index_error`）；未分类的运行时错误只显示 `运行时错误`
  2. 后续依次输出调用链回溯、错误消息、文件与行列位置、源码片段
  3. 进程**非零退出**(退出码 1)
- **顶层未捕获的 `<-` 抛出值**同样按上面的格式输出：`what` 作为错误消息，类型名取该值所属的错误子类型（`error`、`type_error` 等）；抛出非错误值（如字符串）时不显示类型名，直接显示该值内容
- **`<- exit{n};`（含 `exit{n}.throw()`）**：
  1. 不打印任何错误或警告
  2. 进程以 `n` 为退出码立即退出；脚本模式、内联代码 `-t`、交互式 REPL 均适用
  3. 在 REPL 中同时结束 REPL 循环，并把 `exit_code` 作为进程退出码返回
  4. 不受 `|` 尝试结构拦截，也不受函数、代码块边界影响
- 顶层显式 `$ n` / `return n`：
  - `n` 为 `Integer`：以 `n` 为退出码正常退出
  - `n` 非 `Integer`：报错"顶层返回值必须为整数"，退出码 1
- 正常结束(无顶层返回、无错误)：退出码 0

---

## 6. 错误处理最佳实践

```tanex script
# 1. 细粒度捕获，避免吞掉无关错误 #;
{ risky_operation(); } | *e : {
    e.what.startswith("arg_error:") ? { handle_arg_error(e); } : {
        e.what.startswith("import_error:") ? { handle_import_error(e); } : {
            e.throw();  # 重新抛出未知错误 #;
        }
    };
};

# 2. 资源清理用 else 分支(成功时执行) #;
{ acquire(); risky(); release(); } | *e : { release(); e.throw(); } : { release(); };

# 3. 警告不中断流程 #;
{ <- warning{"slow path"}; } | *w : { standard_output << "WARN: " + w.what; } : { $ "ok"; };

# 4. 用 exit 结束脚本或 REPL，并指定退出码 #;
check_failed ? { <- exit{2}; } : {};
```

---

## 7. 控制流信号 vs 错误

以下**不是错误**，不被 `|` 捕获，由解释器内部信号处理：

| 信号 | 触发语法 | 处理位置 |
|------|----------|----------|
| `break_signal` | `break;` | `$$` 循环 |
| `contiune_signal` | `contiune;` | `$$` 循环 |
| `return_signal` | `$ expr` / `return expr` | 函数调用、代码块 |
| `throw_signal` | `<- expr` | `|` 尝试结构 |
| `ExitSignal` | `<- exit{...}` / `exit{...}.throw()` | 顶层入口 / REPL 循环，静默退出 |

### 7.1 键盘中断

Ctrl+C 产生的 `KeyboardInterrupt` 在进入 `|` 尝试结构时被转成 `keyboard_interrupt` 实例，因此 catch 块可以接住它做清理、记录或决定是否继续：

```tanex script
{ long_running(); } | *e : {
    type_of(e) == keyboard_interrupt ? {
        standard_output << "已中断，正在清理";
        cleanup();
    } : { e.throw(); };
};
```

- catch 块正常返回后程序继续执行；`e.throw()` 会重新抛出，未再被捕获时按运行时错误报告（类型 `keyboard_interrupt`）。
- 外层没有 `|` 时按原有行为处理：由顶层入口打印「已中断，正在退出」并结束，不产生错误回溯。
- 循环体内部抛出的中断同样会被最内层 `|` 接住；catch 块不返回而再次进入循环由用户代码决定。

---

## 相关链接

- [表达式：尝试结构](expressions.md#尝试结构-lefterr--catch--else) — 语法与语义
- [语句：零元运算符](statements.md#零元运算符语句) — `break`/`contiune`
- [语言参考：运行时内部](runtime_internals.md) — 控制流信号机制
- [REPL 交互模式](../using/repl.md) — `exit` 退出 REPL
- [标准库：random](../library/random.md) — 错误示例
- [教程：错误处理](../tutorial/controlflow.md#6-错误处理控制流) — 入门示例
