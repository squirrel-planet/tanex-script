# Tanex Script AST 节点基类
# 每个节点类型声明自己的字段与字段种类，字段声明本身即 TSAB 的 schema，
# 编解码按声明顺序读写，文件里不再保存字段名与类型标记

field_node = 'node'
field_nodes = 'nodes'
field_text = 'text'
field_flag = 'flag'
field_pairs = 'pairs'
field_map = 'map'
field_value = 'value'


class ast_node:

    kind = ''
    fields = ()
    optional = ()

    field_names = frozenset()

    def __init__(self, pos = None, **values):
        self.pos = list(pos) if pos is not None else None
        for name, _ in self.fields:
            if name in values:
                setattr(self, name, values.pop(name))
            else:
                setattr(self, name, None)
        if values:
            unknown = ', '.join(sorted(values))
            raise TypeError(f'{self.kind} 节点没有这些字段: {unknown}')

    # 兼容既有解释器与测试的写法：node['类型'] 返回自身，node['字段'] 返回字段值
    def __getitem__(self, key):
        if key == self.kind:
            return self
        if key == 'pos':
            return self.pos
        if key in self.field_names:
            return getattr(self, key)
        raise KeyError(key)

    def get(self, key, default = None):
        try:
            return self[key]
        except KeyError:
            return default

    def __contains__(self, key):
        return key == self.kind or key == 'pos' or key in self.field_names

    # 只产出自身类型名，保证 next(iter(node)) 与 dict 时代的语义一致
    def __iter__(self):
        return iter((self.kind,))

    def __len__(self):
        return 1

    def keys(self):
        return (self.kind,)

    def values(self):
        return (self,)

    def items(self):
        return ((self.kind, self),)

    def __eq__(self, other):
        if not isinstance(other, ast_node):
            return NotImplemented
        if self.kind != other.kind:
            return False
        if self.pos != other.pos:
            return False
        for name, _ in self.fields:
            if getattr(self, name) != getattr(other, name):
                return False
        return True

    __hash__ = None

    def __repr__(self):
        parts = []
        if self.pos is not None:
            parts.append(f'pos = {self.pos!r}')
        for name, _ in self.fields:
            value = getattr(self, name)
            if value is not None:
                parts.append(f'{name} = {value!r}')
        return f'{self.kind}({", ".join(parts)})'

    def walk(self):
        yield self
        for name, kind in self.fields:
            value = getattr(self, name)
            if kind == field_node:
                if isinstance(value, ast_node):
                    yield from value.walk()
            elif kind == 'nodes':
                for item in value or ():
                    if isinstance(item, ast_node):
                        yield from item.walk()
            elif kind == field_pairs:
                for pair in value or ():
                    for item in pair:
                        if isinstance(item, ast_node):
                            yield from item.walk()
            elif kind == field_value:
                yield from _walk_value(value)

    def to_dict(self):
        body = {}
        for name, kind in self.fields:
            body[name] = _value_to_dict(getattr(self, name), kind)
        if self.pos is not None:
            body['pos'] = list(self.pos)
        return {self.kind: body}


# 遍历通用值（import 的 name/by_ref 可能是字符串、布尔或它们的列表）
def _walk_value(value):
    if isinstance(value, ast_node):
        yield from value.walk()
    elif isinstance(value, list):
        for item in value:
            yield from _walk_value(item)


def _value_to_dict(value, kind):
    if kind == field_node or kind == field_value:
        if isinstance(value, ast_node):
            return value.to_dict()
        if isinstance(value, list):
            return [_value_to_dict(item, field_value) for item in value]
        return value
    if kind == 'nodes':
        return [item.to_dict() if isinstance(item, ast_node) else item for item in value or ()]
    if kind == field_pairs:
        return [[item.to_dict() if isinstance(item, ast_node) else item for item in pair] for pair in value or ()]
    if kind in (field_text, field_flag, field_map):
        return value
    return value


# 把 TSAB 解出的通用值转成节点（旧产物或通用字段里可能出现嵌套结构）
def as_node(value):
    if isinstance(value, ast_node):
        return value
    if isinstance(value, dict):
        return node_from_dict(value)
    return value


def node_from_dict(value):
    if not isinstance(value, dict) or len(value) != 1:
        raise TypeError('不是合法 AST 节点: ' + repr(value)[:80])
    kind, body = next(iter(value.items()))
    cls = node_types.get(kind)
    if cls is None:
        raise TypeError('未知的 AST 节点类型: ' + str(kind))
    if not isinstance(body, dict):
        raise TypeError('AST 节点内容必须是字典: ' + str(kind))
    values = {}
    for name, fkind in cls.fields:
        if name in body:
            values[name] = _value_from_dict(body[name], fkind)
    pos = body.get('pos')
    return cls(pos = pos, **values)


def _value_from_dict(value, kind):
    if kind == field_node or kind == field_value:
        if isinstance(value, dict):
            return node_from_dict(value)
        if isinstance(value, list):
            return [_value_from_dict(item, field_value) for item in value]
        return value
    if kind == 'nodes':
        return [node_from_dict(item) if isinstance(item, dict) else item for item in value or ()]
    if kind == field_pairs:
        return [[node_from_dict(item) if isinstance(item, dict) else item for item in pair] for pair in value or ()]
    return value


class assignment_node(ast_node):
    kind = 'assignment'
    fields = (('operator', field_text), ('left', field_node), ('right', field_node))


class binary_node(ast_node):
    kind = 'binary'
    fields = (('operator', field_text), ('left', field_node), ('right', field_node))


class brackets_node(ast_node):
    kind = 'brackets'
    fields = (('expr', field_node),)


class break_node(ast_node):
    kind = 'break'
    fields = ()


class contiune_node(ast_node):
    kind = 'contiune'
    fields = ()


class code_node(ast_node):
    kind = 'code'
    fields = (('statements', 'nodes'),)


class dictionary_literal_node(ast_node):
    kind = 'dictionary_literal'
    fields = (('items', field_pairs),)


class function_node(ast_node):
    kind = 'function'
    fields = (('name', field_node), ('arg', 'nodes'))


class import_node(ast_node):
    kind = 'import'
    fields = (('path', field_node), ('name', field_value), ('by_ref', field_value))


class include_node(ast_node):
    kind = 'include'
    fields = (('path', field_node),)


class integer_node(ast_node):
    kind = 'integer'
    fields = (('value', field_text),)


class list_node(ast_node):
    kind = 'list'
    fields = (('items', 'nodes'),)


class matcher_node(ast_node):
    kind = 'matcher'
    fields = (('target', field_node), ('args', 'nodes'))


class member_node(ast_node):
    kind = 'member'
    fields = (('left', field_node), ('right', field_node))


class name_node(ast_node):
    kind = 'name'
    fields = (('value', field_text),)


class new_node(ast_node):
    kind = 'new'
    fields = (('type', field_node), ('include', 'nodes'))


class number_node(ast_node):
    kind = 'number'
    fields = (('value', field_text),)


class special_number_node(ast_node):
    kind = 'special_number'
    fields = (('value', field_text),)


class string_node(ast_node):
    kind = 'string'
    fields = (('value', field_text),)


class subscript_node(ast_node):
    kind = 'subscript'
    fields = (('left', field_node), ('right', field_node))


class ternary_node(ast_node):
    kind = 'ternary'
    fields = (('operator', field_text), ('condition', field_node), ('true_branch', field_node), ('false_branch', field_node))


class try_node(ast_node):
    kind = 'try'
    fields = (('left', field_node), ('error_arg', field_node), ('catch_block', field_node), ('else_block', field_node))
    optional = ('else_block',)


class typed_declaration_node(ast_node):
    kind = 'typed_declaration'
    fields = (('declarator', field_text), ('name', field_text), ('type', field_node), ('value', field_node))
    optional = ('value',)


class typed_space_node(ast_node):
    kind = 'typed_space'
    fields = (('operator', field_text), ('count', field_node), ('type', field_node))


class unary_node(ast_node):
    kind = 'unary'
    fields = (('operator', field_text), ('operand', field_node))


node_classes = (
    assignment_node,
    binary_node,
    brackets_node,
    break_node,
    contiune_node,
    code_node,
    dictionary_literal_node,
    function_node,
    import_node,
    include_node,
    integer_node,
    list_node,
    matcher_node,
    member_node,
    name_node,
    new_node,
    number_node,
    special_number_node,
    string_node,
    subscript_node,
    ternary_node,
    try_node,
    typed_declaration_node,
    typed_space_node,
    unary_node
)

node_types = {cls.kind: cls for cls in node_classes}

for _cls in node_classes:
    _cls.field_names = frozenset(name for name, _ in _cls.fields)
