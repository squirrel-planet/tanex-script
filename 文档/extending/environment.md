# 地址空间与作用域 API

<!-- 实现对照说明 -->
> **实现对照（请先看这里）**：仓库中**没有 `tanex` 包**，也没有
> `TanexInterpreter`、`TSValue`、`make_integer`、`AddressSpace`、
> `TSError` 之类的类或工厂函数。真实模块名是 `compile.main`、
> `runtime.interpreter`、`runtime.values`、`runtime.environment`、
> `runtime.main`、`errors`、`cli_args`，类名一律小写
> （`interpreter`、`type_object`、`instance`、`code_value`、
> `address_space`、`scope`、`storage_cell`、`tanex_script_error`）。
>
> `interpreter` 没有 `run_source()` / `run_ast()` / `repl()` 方法；
> REPL 入口是 `runtime.repl.repl_entry()`，由 `python main.py -s` 调用。
> `interpreter` 也没有 `run_compiled_entry`（该函数在 `runtime.main`）。
> `make_integer` / `make_string` / `make_number` / `make_boolean` / `make_list`
> 等工厂函数同样不存在：整数、字符串、布尔、列表直接用 Python 原生值，
> 精确十进制没有 Python 侧工厂。文中残留的 `run_source(...)`、
> `make_number(front, back, scale)` 等是历史伪代码，**请勿直接运行**；
> 正确做法是先 `compile_source(...)` 再 `run_compiled_entry(...)`。
> 使用前需把 `核心/` 加入 `sys.path`。完整签名见
> [Python API 参考](文档_第4部分_Python_API参考.md)。

> 运行时值存储（地址空间）与名字查找（作用域）的 Python 侧实现。

---

## 1. 地址空间 `address_space`

```python
class address_space:
    def __init__(self):
        self._cells: Dict[int, storage_cell] = {}
        self._next_addr: int = 0
    
    def allocate(self) -> int:
        """分配新地址，创建存储单元（初值 none），返回地址"""
        addr = self._next_addr
        self._next_addr += 1
        self._cells[addr] = storage_cell(none.INSTANCE)
        return addr
    
    def read(self, addr: int) -> instance:
        """读取地址值，地址不存在抛 runtime_error"""
        if addr not in self._cells:
            raise runtime_error(f"Address {addr} not allocated")
        return self._cells[addr].value
    
    def write(self, addr: int, value: instance) -> None:
        """写入地址，常量单元抛 runtime_error"""
        if addr not in self._cells:
            raise runtime_error(f"Address {addr} not allocated")
        if self._cells[addr].is_const:
            raise runtime_error(f"Address {addr} is constant")
        self._cells[addr].value = value
    
    def mark_const(self, addr: int) -> None:
        """标记地址为只读"""
        if addr in self._cells:
            self._cells[addr].is_const = True
    
    def exists(self, addr: int) -> bool:
        return addr in self._cells
    
    def get_cell(self, addr: int) -> 'storage_cell':
        """获取存储单元（内部用）"""
        return self._cells.get(addr)
```

### 存储单元

```python
class storage_cell:
    def __init__(self, value: instance):
        self.value = value
        self.is_const = False
```

---

## 2. 作用域 `scope`

```python
class scope:
    def __init__(self, parent: 'scope' = None):
        self._bindings: Dict[str, int] = {}  # name -> address
        self._parent = parent
    
    def declare(self, name: str, addr: int) -> None:
        """在当前层声明/覆盖名字绑定"""
        self._bindings[name] = addr
    
    def resolve(self, name: str) -> Optional[int]:
        """查找名字，返回地址或 None（不报错）"""
        if name in self._bindings:
            return self._bindings[name]
        if self._parent:
            return self._parent.resolve(name)
        return None
    
    def resolve(self, name: str) -> int:
        """查找名字，未找到抛 tanex_script_error"""
        addr = self.resolve(name)
        if addr is None:
            raise tanex_script_error(f"Variable '{name}' not defined")
        return addr
    
    def local_has(self, name: str) -> bool:
        """仅查当前层，用于 *name 声明判断新建/复用"""
        return name in self._bindings
    
    def parent(self) -> Optional['scope']:
        return self._parent
    
    def set_parent(self, parent: 'scope') -> None:
        self._parent = parent
    
    def get_all_bindings(self) -> Dict[str, int]:
        """获取当前层所有绑定（不含父层）"""
        return self._bindings.copy()
```

---

## 3. 赋值目标解析

```python
def resolve_assignment_target(ast_node: dict, scope: scope, addr_space: address_space) -> int:
    """
    根据左侧 AST 节点解析出写入地址。
    节点类型：name、member、subscript、unary(*/**/***)
    """
    node_type = list(ast_node.keys())[0]
    
    if node_type == "name":
        # 标识符：查找/分配地址
        name = ast_node["name"]["value"]
        if scope.local_has(name):
            return scope.resolve(name)
        else:
            # 隐式声明
            addr = addr_space.allocate()
            scope.declare(name, addr)
            return addr
    
    elif node_type == "member":
        # 成员访问：obj.field
        obj_addr = eval_ast(ast_node["member"]["left"], scope, addr_space)
        obj_val = addr_space.get(obj_addr)
        if isinstance(obj_val, instance):
            field_name = ast_node["member"]["right"]["name"]["value"]
            if field_name in obj_val.members:
                return obj_val.members[field_name]
            elif obj_val.type.addable:
                # 新建成员
                new_addr = addr_space.allocate()
                obj_val.members[field_name] = new_addr
                return new_addr
            else:
                raise runtime_error(f"Type {obj_val.type} is not addable")
        elif isinstance(obj_val, type_object):
            # 类型对象成员
            field_name = ast_node["member"]["right"]["name"]["value"]
            if field_name in obj_val.members:
                return obj_val.members[field_name]
            elif obj_val.addable:
                new_addr = addr_space.allocate()
                obj_val.members[field_name] = new_addr
                return new_addr
            else:
                raise runtime_error(f"Type {obj_val} is not addable")
        else:
            raise runtime_error(f"Type {obj_val.type} does not support member access")
    
    elif node_type == "subscript":
        # 下标访问：obj[key] - 取地址场景
        obj_val = eval_ast(ast_node["subscript"]["left"], scope, addr_space)
        key_val = eval_ast(ast_node["subscript"]["right"], scope, addr_space)
        
        if isinstance(obj_val, instance):
            type_obj = obj_val.type
            index_fn = type_obj.members.get("index")
            if index_fn:
                result = call_special(index_fn, obj_val, key_val)
                if isinstance(result, address):
                    return result.addr
                elif isinstance(result, instance) and "value" in result.members:
                    return result.members["value"]
                else:
                    return addr_space.allocate()  # 回退
            elif type_obj.initialize:
                # 无 index 但有构造器
                result = call_special(type_obj.initialize, obj_val, key_val)
                return result
        raise runtime_error(f"Type {obj_val.type} does not support subscript assignment")
    
    elif node_type == "unary":
        op = ast_node["unary"]["operator"]
        if op in ("*", "**", "***"):
            # 声明符：*name、**name、***name
            operand = ast_node["unary"]["operand"]
            if operand.get("type") == "name":
                name = operand["name"]["value"]
                addr = addr_space.allocate()
                if op == "***":
                    addr_space.mark_const(addr)
                scope.declare(name, addr)
                return addr
            elif op == "***" and operand.get("type") == "member":
                # *** Type.member
                type_name = operand["member"]["left"]["name"]["value"]
                member_name = operand["member"]["right"]["name"]["value"]
                type_obj = resolve_type(type_name, scope)
                if member_name in type_obj.members:
                    if addr_space.get_cell(type_obj.members[member_name]).is_const:
                        raise runtime_error("Constant member already exists")
                new_addr = addr_space.allocate()
                addr_space.mark_const(new_addr)
                type_obj.members[member_name] = new_addr
                return new_addr
    
    raise runtime_error(f"Invalid assignment target: {ast_node}")
```

---

## 4. 上级访问 `~`

```python
def eval_parent_scope_access(operand_ast: dict, scope: scope, addr_space: address_space) -> instance:
    """~expr: 在父作用域中求值操作数"""
    if scope.parent() is None:
        raise runtime_error("No parent scope for ~ operator")
    
    # 临时切换到父作用域
    parent_scope = scope.parent()
    return eval_ast(operand_ast, parent_scope, addr_space)
```

---

## 5. 闭包捕获机制

```python
def build_closure(code_ast: dict, defining_scope: scope) -> code_value:
    """创建闭包：捕获定义时作用域"""
    return code_value(
        statements=code_ast["code"]["statements"],
        scope=defining_scope,  # 捕获定义时作用域
        params=code_ast["code"].get("params", [])
    )

def call_function(fn_val: instance, arg_addrs: List[int], 
                  scope: scope, addr_space: address_space) -> instance:
    """函数调用：建立子作用域，绑定参数"""
    if isinstance(fn_val, code_value):
        closure_scope = fn_val.closure_scope
        code = fn_val.code
    elif isinstance(fn_val, code_value):
        closure_scope = fn_val.scope
        code = fn_val
    elif isinstance(fn_val, type_object):
        # 类型构造
        return construct_type(fn_val, arg_addrs, scope, addr_space)
    else:
        raise runtime_error(f"{fn_val.type} is not callable")
    
    # 建立子作用域（父作用域为闭包捕获的作用域）
    call_scope = scope(parent=closure_scope)
    
    # 绑定参数
    param_infos = code.params
    for i, param_info in enumerate(param_infos):
        if i < len(arg_addrs):
            call_scope.declare(param_info.name, arg_addrs[i])
        elif param_info.default_ast is not None:
            # 求值默认值
            default_val = eval_ast(param_info.default_ast, scope, addr_space)
            default_addr = addr_space.allocate()
            addr_space.write(default_addr, default_val)
            call_scope.declare(param_info.name, default_addr)
        else:
            # 补 none
            none_addr = addr_space.allocate()
            call_scope.declare(param_info.name, none_addr)
    
    # 执行函数体
    return eval_code_block(code, call_scope, addr_space)
```

---

## 5. 常用操作封装

```python
# 便捷函数
def get_variable(scope: scope, addr_space: address_space, name: str) -> instance:
    addr = scope.resolve(name)
    return addr_space.get(addr)

def set_variable(scope: scope, addr_space: address_space, name: str, value: instance) -> None:
    addr = scope.resolve(name)
    addr_space.write(addr, value)

def declare_variable(scope: scope, addr_space: address_space, name: str, 
                     value: instance = None, const: bool = False) -> int:
    addr = addr_space.allocate()
    if value is not None:
        addr_space.write(addr, value)
    if const:
        addr_space.mark_const(addr)
    scope.declare(name, addr)
    return addr

def declare_reference(scope: scope, addr_space: address_space, name: str, target_name: str) -> int:
    """** name = target_name"""
    target_addr = scope.resolve(target_name)
    scope.declare(name, target_addr)  # 共享地址
    return target_addr

def declare_constant(scope: scope, addr_space: address_space, name: str, value: instance) -> int:
    """*** name = value"""
    addr = addr_space.allocate()
    addr_space.write(addr, value)
    addr_space.mark_const(addr)
    scope.declare(name, addr)
    return addr
```

---

## 相关链接

- [运行时值模型](values.md) — 值的存储与操作
- [核心执行器](interpreter.md) — 作用域在执行中的使用
- [模块加载器](loader.md) — 模块作用域隔离
- [语言参考：作用域](../reference/lexical.md#作用域与闭包) — 语言层面作用域规则
- [语言参考：声明语句](../reference/statements.md#4-声明语句) — 声明语法语义