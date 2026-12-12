# Tanex Script 编译产物文档层
# 一个 document 对应一个 .tscc；ast_library 对应 .tscl 的多文件库容器

from compile.ast.node import ast_node
from compile.ast.node import node_from_dict


class document:

    def __init__(self, statements = None, annotations = None, annotation = None, source_file = None, has_pos = True, extras = None):
        self.statements = list(statements or ())
        self.annotations = dict(annotations or {})
        self.annotation = annotation
        self.source_file = source_file
        self.has_pos = has_pos
        self.extras = dict(extras or {})

    # 'Tanex Script' 是产物里的历史键名，保留为 statements 的别名，兼容既有读取方
    def __getitem__(self, key):
        if key == 'Tanex Script':
            return self.statements
        if key == 'annotations':
            return self.annotations
        if key == 'annotation':
            return self.annotation
        if key == 'source_file':
            return self.source_file
        if key in self.extras:
            return self.extras[key]
        raise KeyError(key)

    def get(self, key, default = None):
        try:
            return self[key]
        except KeyError:
            return default

    def __contains__(self, key):
        return key in ('Tanex Script', 'annotations', 'annotation', 'source_file') or key in self.extras

    def keys(self):
        names = ['Tanex Script', 'annotations']
        if self.annotation is not None:
            names.append('annotation')
        if self.source_file is not None:
            names.append('source_file')
        names.extend(sorted(self.extras))
        return tuple(names)

    def items(self):
        return tuple((name, self[name]) for name in self.keys())

    def __eq__(self, other):
        if not isinstance(other, document):
            return NotImplemented
        return (
            self.statements == other.statements
            and self.annotations == other.annotations
            and self.annotation == other.annotation
            and self.source_file == other.source_file
            and self.extras == other.extras
        )

    __hash__ = None

    def __repr__(self):
        return f'document(statements = {len(self.statements)}, annotations = {len(self.annotations)})'

    def walk(self):
        for stmt in self.statements:
            yield from stmt.walk()

    def strip_pos(self):
        self.has_pos = False
        for node in self.walk():
            node.pos = None
        return self


class ast_library:

    def __init__(self, entries = None):
        self.entries = []
        self.index = {}
        for name, item in entries or ():
            self.add(name, item)

    # 同名条目覆盖式写入，便于分目录收集后合并
    def add(self, name, item):
        position = self.index.get(name)
        if position is None:
            self.index[name] = len(self.entries)
            self.entries.append((name, item))
        else:
            self.entries[position] = (name, item)

    def __getitem__(self, name):
        return self.entries[self.index[name]][1]

    def get(self, name, default = None):
        position = self.index.get(name)
        if position is None:
            return default
        return self.entries[position][1]

    def __contains__(self, name):
        return name in self.index

    def keys(self):
        return [name for name, _ in self.entries]

    def items(self):
        return list(self.entries)

    def values(self):
        return [item for _, item in self.entries]

    def __iter__(self):
        return iter(self.keys())

    def __len__(self):
        return len(self.entries)

    def __eq__(self, other):
        if not isinstance(other, ast_library):
            return NotImplemented
        return self.entries == other.entries

    __hash__ = None

    def __repr__(self):
        return f'ast_library(entries = {len(self.entries)})'

    def strip_pos(self):
        for item in self.values():
            item.strip_pos()
        return self

    def has_pos(self):
        return any(item.has_pos for item in self.values())


# 旧产物（BSON/JSON 字典）转成类型化节点，供迁移期读取
def document_from_dict(data):
    if not isinstance(data, dict):
        raise TypeError('编译产物顶层必须是字典')
    statements = [node_from_dict(item) for item in data.get('Tanex Script') or ()]
    extras = {}
    for key, value in data.items():
        if key not in ('Tanex Script', 'annotations', 'annotation', 'source_file'):
            extras[key] = value
    return document(
        statements = statements,
        annotations = data.get('annotations') or {},
        annotation = data.get('annotation'),
        source_file = data.get('source_file'),
        extras = extras
    )


def library_from_dict(data):
    if not isinstance(data, dict):
        raise TypeError('库产物顶层必须是字典')
    library = ast_library()
    for name, item in data.items():
        if not isinstance(item, dict):
            raise TypeError(f'库成员必须是文档: {name}')
        library.add(name, document_from_dict(item))
    return library


def is_document(value):
    return isinstance(value, document)


def is_node(value):
    return isinstance(value, ast_node)
