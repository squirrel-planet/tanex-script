import sys

sys.path.append('..')

from errors import tanex_script_error
from compile.tokenizer.tokenizer import tokenizer
from compile.ast import document
from compile.ast.node import ast_node
from compile.ast.node import assignment_node
from compile.ast.node import binary_node
from compile.ast.node import brackets_node
from compile.ast.node import break_node
from compile.ast.node import code_node
from compile.ast.node import contiune_node
from compile.ast.node import dictionary_literal_node
from compile.ast.node import function_node
from compile.ast.node import import_node
from compile.ast.node import include_node
from compile.ast.node import integer_node
from compile.ast.node import list_node
from compile.ast.node import matcher_node
from compile.ast.node import member_node
from compile.ast.node import name_node
from compile.ast.node import new_node
from compile.ast.node import number_node
from compile.ast.node import special_number_node
from compile.ast.node import string_node
from compile.ast.node import subscript_node
from compile.ast.node import ternary_node
from compile.ast.node import try_node
from compile.ast.node import typed_declaration_node
from compile.ast.node import typed_space_node
from compile.ast.node import unary_node

# 优先级常量定义，数值越大优先级越高
prec_postfix = 120

# ~ 为上级作用域一元运算符，绑定力高于后缀（调用/索引/成员）
prec_prefix_scope = 130
prec_unary = 110

# 管道 |>：首参注入，优先级低于函数调用（prec_postfix=120），与一元同层
prec_pipe = 110
prec_unary_sign = 100
prec_unary_addr = 90
prec_factor = 80
prec_term = 70
prec_compare = 60
prec_equal = 50
prec_and = 40
prec_or = 30
prec_arrow = 20
prec_assign = 10
prec_min = 0

# $ 二元跳出：语句级最低中缀，仅高于 prec_min（0 会被 Pratt 主循环跳过）
prec_break = 1

# 中缀运算符的优先绑定能力
_infix_lbp: dict[str, int] = {
    '[': prec_postfix,
    '(': prec_postfix,
    '{': prec_postfix,
    '.': prec_postfix,
    '*': prec_factor,
    '/': prec_factor,
    '\\': prec_factor,
    '%': prec_factor,
    '^': prec_factor,
    '<<': prec_factor,
    '>>': prec_factor,
    '$$': prec_factor,
    '+': prec_term,
    '-': prec_term,
    '<': prec_compare,
    '<=': prec_compare,
    '>': prec_compare,
    '>=': prec_compare,
    'in': prec_compare,
    '==': prec_equal,
    '!=': prec_equal,
    '?': prec_equal,
    '|': prec_equal,
    '&&': prec_and,
    'and': prec_and,
    '||': prec_or,
    '|>': prec_pipe,
    '=>': prec_arrow,
    '=': prec_assign,
    '$': prec_break,
    '+=': prec_assign,
    '-=': prec_assign,
    '*=': prec_assign,
    '/=': prec_assign,
    '\\=': prec_assign,
    '%=': prec_assign,
    '^=': prec_assign,
    '&=': prec_assign,
    '|=': prec_assign
}

# 前缀运算符的优先绑定能力
_prefix_rbp: dict[str, int] = {
    '$': prec_min,
    '!': prec_unary,
    '~': prec_prefix_scope,
    '**': prec_unary,
    '***': prec_unary,
    '&&': prec_unary,
    '&&&': prec_unary,
    '<-': prec_unary,
    '??': prec_unary,
    '&': prec_unary,
    'return': prec_min,
    'delete': prec_min,
    'type_of': prec_unary,
    '+': prec_unary_sign,
    '-': prec_unary_sign,
    '*': prec_unary_addr,
    '/': prec_unary_addr
}

# 不能充当定类声明名字的 token：与词法层的非值关键字一致，
# 避免把 `return : ...`、`import : ...` 之类误判为声明
_reserved_identifiers = frozenset(
    {
        'return',
        'break',
        'contiune',
        'in',
        'type_of',
        'import',
        'and',
        'delete'
    }
)

# 右结合运算符集合
_right_assoc = frozenset(
    {
        '=',
        '=>',
        '+=',
        '-=',
        '*=',
        '/=',
        '\\=',
        '%=',
        '^=',
        '&=',
        '|=',
        '?',
        '|'
    }
)

# Pratt 解析器，将 token 序列解析为 AST
class parser(object):

    def __init__(self, tokens: list[tuple[str, int, int, str]]):
        self._tokens = tokens
        self._pos = 0
        self._filename = tokens[0][3] if tokens else '<unknown>'
        self._annotations: dict[str, str] = {}
        self._file_annotation = ''

    # 解析入口，返回 {Tanex Script: [语句列表], annotations: {标识符: 注解内容}}
    # 存在文件级注解（@ # 内容 #;）时，额外返回 annotation 字段
    # recover=True 时启用错误恢复：语句解析失败被记录后跳过该语句继续解析，
    # 最终抛出聚合异常（message 为首条错误，errors 属性为全部错误列表）；
    # 默认 False 保持原行为（首个错误立即抛出），编译流程不受影响。
    def parse(self, recover: bool = False) -> dict:
        # 逐语句解析。注释语句在语句级处理并忽略；注解语句在语句级处理并记录；
        # 表达式语句交由 _parse_statement。
        stmts = []
        recovered: list[dict] = []
        while self._pos < len(self._tokens):
            if self._pos >= len(self._tokens):
                break
            try:
                if self._peek_is(';'):
                    self._advance()
                    continue

                # 注释语句：仅语句级，解析后丢弃
                tok = self._peek()
                if tok and tok[0].startswith('#') and tok[0].endswith('#'):
                    self._advance()
                    self._expect(';')
                    continue

                # 注解语句：仅语句级，解析后记录到注解表
                if tok and tok[0].startswith('@') and tok[0].endswith('#;'):
                    self._parse_annotation()
                    continue

                # import / -> 是表达式符号（前缀运算符），由 _parse_expression
                # 经 _nud 解析（import 库命名引入、-> 引入所有内容），
                # 这里走普通表达式语句
                stmts.append(self._parse_statement())
            except tanex_script_error as e:
                if not recover:
                    raise
                recovered.append(
                    {
                        'line': e.line,
                        'col': e.col,
                        'message': e.message
                    }
                )

                # 错误恢复可能导致连锁误报，收集上限 50 条后终止
                if len(recovered) >= 50:
                    break

                # 先定位到报错 token 再跳过：_nud 等路径抛错时可能已消费
                # 报错 token，直接 _recover_statement 会连下一条语句一起吞掉
                if e.line and e.col:
                    self._recover_at(e.line, e.col)
                self._recover_statement()
        if recovered:
            first = recovered[0]
            err = tanex_script_error(
                message = first['message'],
                file = self._filename,
                line = first['line'],
                col = first['col'],
                code = 'parser'
            )
            err.errors = recovered
            raise err
        return document(
            statements = stmts,
            annotations = self._annotations,
            annotation = self._file_annotation
        )

    # EOF 报错时定位到最后一个 token 的位置，避免诊断指向文件开头
    # （旧行为报 (0,0)，VSCode 中会显示在第 1 行第 1 列）。
    # tokens 为空（空文件）时回退到 (0, 0, None)。
    def _eof_pos(self) -> tuple[int, int, str | None]:
        if self._tokens:
            last = self._tokens[-1]
            return last[1], last[2], last[3]
        return 0, 0, None

    # 定位解析位置到异常报错 token（token 与异常行列均为 1-based）。
    # 报错路径（如 _nud）可能已消费报错 token，导致 self._pos 在其之后，
    # 故从头向后找第一个 (line, col) 不小于报错位置的 token。
    def _recover_at(self, line: int, col: int) -> None:
        for i in range(len(self._tokens)):
            t = self._tokens[i]
            if t[1] > line or (t[1] == line and t[2] >= col):
                self._pos = i
                return

    # 错误恢复：跳过当前语句的 token，直到语句分隔符 ';' 或 EOF；
    # 跳过时感知 () [] {} 嵌套深度，避免块内分号提前终止。
    def _recover_statement(self) -> None:
        depth = 0
        while self._pos < len(self._tokens):
            val = self._tokens[self._pos][0]
            if val in ('{', '[', '('):
                depth += 1
            elif val in ('}', ']', ')'):
                if depth == 0:
                    break
                depth -= 1
            elif val == ';' and depth == 0:
                self._advance()
                return
            self._pos += 1

    # 解析单条表达式语句（分号结尾）；定类声明走专用分支
    def _parse_statement(self) -> dict:
        declaration = self._parse_typed_declaration()
        if declaration is not None:
            self._expect(';')
            return declaration
        expr = self._parse_expression(prec_min)
        self._expect(';')
        return expr

    # 判断 token 能否作为定类声明的名字（标识符且不是非值关键字）
    @staticmethod
    def _is_name_token(val: str) -> bool:
        if not val:
            return False
        if not (val[0].isalpha() or val[0] == '_' or ord(val[0]) > 127):
            return False
        return val not in _reserved_identifiers

    # 从 start 起找下一个非注释 token 的下标
    def _next_significant(self, start: int) -> int:
        i = start
        while i < len(self._tokens) and self._tokens[i][0].startswith('#'):
            i += 1
        return i

    # 预判 start 处是否为定类声明：
    #   [*|**|***] 标识符 : 类型名|'[' 类型名, ... ']' 后跟声明的结束标记
    # 语句位置结束标记为 '=' / ';'；表达式位置（括号、参数列表）还可为
    # ')' / ']' / ','。need_semicolon=True 时要求块内出现顶层分号，用于
    # 区分定类声明开头的代码块与字典字面量。
    def _looks_like_typed_declaration(self, start: int, need_semicolon: bool = False, terminators: tuple[str, ...] = ('=', ';')) -> bool:
        i = self._next_significant(start)
        if i >= len(self._tokens):
            return False
        if self._tokens[i][0] in ('*', '**', '***'):
            i = self._next_significant(i + 1)
            if i >= len(self._tokens):
                return False
        if not self._is_name_token(self._tokens[i][0]):
            return False
        i = self._next_significant(i + 1)
        if i >= len(self._tokens) or self._tokens[i][0] != ':':
            return False
        i = self._next_significant(i + 1)
        if i >= len(self._tokens):
            return False
        end = self._scan_type_annotation_end(i, terminators)
        if end is None:
            return False
        if need_semicolon:
            return self._has_top_level_semicolon(end)
        return True

    # 从 start 起扫描类型标注，返回标注后紧跟的结束标记下标；
    # 标注形态不合法或结束标记不在 terminators 中时返回 None。
    def _scan_type_annotation_end(self, start: int, terminators: tuple[str, ...]) -> int | None:
        i = self._next_significant(start)
        if i >= len(self._tokens):
            return None
        if self._tokens[i][0] == '[':
            depth = 0
            while i < len(self._tokens):
                cur = self._tokens[i][0]
                if cur == '[':
                    depth += 1
                elif cur == ']':
                    depth -= 1
                    if depth == 0:
                        i += 1
                        break
                i += 1
            else:
                return None
        elif self._is_name_token(self._tokens[i][0]):
            i += 1
            jump = self._next_significant(i)
            if jump < len(self._tokens) and self._tokens[jump][0] == '(':
                depth = 0
                i = jump
                while i < len(self._tokens):
                    cur = self._tokens[i][0]
                    if cur == '(':
                        depth += 1
                    elif cur == ')':
                        depth -= 1
                        if depth == 0:
                            i += 1
                            break
                    i += 1
                else:
                    return None
        else:
            return None
        i = self._next_significant(i)
        if i >= len(self._tokens) or self._tokens[i][0] not in terminators:
            return None
        return i

    # 预判 start 处是否为带类型的连续/数量声明：&N:类型、*N:类型 等
    def _looks_like_typed_space(self, start: int, terminators: tuple[str, ...]) -> bool:
        i = self._next_significant(start)
        if i >= len(self._tokens) or not self._tokens[i][0][0].isdigit():
            return False
        i = self._next_significant(i + 1)
        if i >= len(self._tokens) or self._tokens[i][0] != ':':
            return False
        return self._scan_type_annotation_end(i + 1, terminators) is not None

    # 从 start 起扫描，判断匹配的 '}' 之前是否出现顶层分号（考虑括号嵌套）
    def _has_top_level_semicolon(self, start: int) -> bool:
        depth = 0
        i = start
        while i < len(self._tokens):
            cur = self._tokens[i][0]
            if cur in ('(', '[', '{'):
                depth += 1
            elif cur in (')', ']', '}'):
                if depth == 0:
                    return False
                depth -= 1
            elif cur == ';' and depth == 0:
                return True
            i += 1
        return False

    # 解析定类声明：[声明符] 名字 : 类型 [= 表达式]
    # 声明符为 '' / '*' / '**' / '***'，省略等价 '*'；
    # 类型为类型名、类型名列表或匹配器 类型名(参数...)。
    # prefix_tok 由前缀表达式入口传入，表示声明符已被消费。
    # AST：{"typed_declaration": {"declarator": str, "name": str,
    #                             "type": <类型标注 AST>, "value": <表达式 AST|null>,
    #                             "pos": [l, c]}}
    def _parse_typed_declaration(self, prefix_tok: tuple | None = None) -> dict | None:
        if prefix_tok is None:
            if not self._looks_like_typed_declaration(self._pos):
                return None
            self._skip_comments()
            tok = self._peek()
            pos = [tok[1], tok[2]]
            declarator = ''
            if tok[0] in ('*', '**', '***'):
                declarator = self._advance()[0]
                self._skip_comments()
        else:
            pos = [prefix_tok[1], prefix_tok[2]]
            declarator = prefix_tok[0]
            self._skip_comments()
        name_tok = self._advance()
        self._expect(':')
        type_ast = self._parse_type_annotation()
        value = None
        self._skip_comments()
        if self._peek_is('='):
            self._advance()
            value = self._parse_expression(prec_min)
        return typed_declaration_node(
            pos = pos,
            declarator = declarator,
            name = name_tok[0],
            type = type_ast,
            value = value
        )

    # 解析带类型的连续/数量声明：&N:类型、*N:类型 等。
    # 返回 [start, end] 的语义与无类型版本一致，类型约束绑定到每个新空间。
    def _parse_typed_space(self, tok: tuple[str, ...]) -> dict:
        pos = [tok[1], tok[2]]
        self._skip_comments()
        count_tok = self._advance()
        count_pos = [count_tok[1], count_tok[2]]
        count_cls = number_node if '.' in count_tok[0] else integer_node
        count_value = count_cls(pos = count_pos, value = count_tok[0])
        self._expect(':')
        type_ast = self._parse_type_annotation()
        return typed_space_node(
            pos = pos,
            operator = tok[0],
            count = count_value,
            type = type_ast
        )

    # 解析类型标注：类型名、匹配器 类型名(参数...)，或混合列表 [T1, T2, Matcher(...)]。
    # 列表表示「任一命中」，与联合类型语义一致；参数位置可继续嵌套匹配器。
    def _parse_type_annotation(self) -> dict:
        self._skip_comments()
        tok = self._peek()
        if tok is None:
            line, col, f = self._eof_pos()
            raise self._error('类型标注缺失: 应为类型名、匹配器或混合列表', line, col, f)
        if tok[0] == '[':
            return self._parse_annotation_list(self._advance())
        return self._parse_annotation_term()

    # 解析类型标注中的单个项：类型名，或 类型名(参数...) 匹配器
    def _parse_annotation_term(self) -> dict:
        self._skip_comments()
        tok = self._peek()
        if tok is None:
            line, col, f = self._eof_pos()
            raise self._error('类型标注缺失: 应为类型名或匹配器', line, col, f)
        if not self._is_name_token(tok[0]):
            raise self._error('类型标注必须是类型名或匹配器', tok[1], tok[2], tok[3])
        self._advance()
        pos = [tok[1], tok[2]]
        self._skip_comments()
        if not self._peek_is('('):
            return name_node(pos = pos, value = tok[0])
        self._advance()
        args = []
        while True:
            self._skip_comments()
            if self._peek_is(')'):
                self._advance()
                break
            args.append(self._parse_type_annotation())
            self._skip_comments()
            if self._peek_is(','):
                self._advance()
                continue
            if self._peek_is(')'):
                self._advance()
                break
            cur = self._peek()
            if cur is None:
                line, col, f = self._eof_pos()
            else:
                line, col, f = cur[1], cur[2], cur[3]
            raise self._error('匹配器参数后应为 "," 或 ")"', line, col, f)
        return matcher_node(
            pos = pos,
            target = name_node(pos = pos, value = tok[0]),
            args = args
        )

    # 解析类型标注列表：[T1, Matcher(T2), ...]
    def _parse_annotation_list(self, tok: tuple[str, int, int, str]) -> dict:
        pos = [tok[1], tok[2]]
        items = []
        while True:
            self._skip_comments()
            if self._peek_is(']'):
                self._advance()
                break
            items.append(self._parse_type_annotation())
            self._skip_comments()
            if self._peek_is(','):
                self._advance()
                continue
            if self._peek_is(']'):
                self._advance()
                break
            cur = self._peek()
            if cur is None:
                line, col, f = self._eof_pos()
            else:
                line, col, f = cur[1], cur[2], cur[3]
            raise self._error('类型列表元素后应为 "," 或 "]"', line, col, f)
        if not items:
            raise self._error('类型标注不能为空: 应为类型名或匹配器', tok[1], tok[2], tok[3])
        return list_node(pos = pos, items = items)

    # 解析 import 表达式（库命名引入，表达式符号，与 -> 语义分离）：
    #   单条: import <expr>;           import <expr> = *name;
    #   列表: import [<expr>, ...];    import [<expr>, ...] = [*n1, *n2, ...];
    # 操作数是任意表达式（运行时求值为字符串路径或字符串路径列表），
    # 命名的 name 为静态标识符；命名引入右值必须是地址引用（* 前缀），
    # 裸标识符（import "xxx" = std）解析时报错。
    # AST 统一为
    # {"import": {"path": <表达式AST>, "name": <标识符或null|标识符列表>,
    #             "by_ref": <bool|null|bool列表>, "pos": [l,c]}}
    def _parse_import_expr(self, tok: tuple[str, int, int, str]) -> dict:
        pos = [tok[1], tok[2]]

        # 操作数右绑定优先级设为 prec_assign + 1：比赋值高一级，
        # 允许吞掉更高级运算符（如 + 拼接），但停在 '=' 前，
        # 避免 import <expr> = name; 的命名 '=' 被操作数吞掉
        operand = self._parse_expression(prec_assign + 1)
        kind = operand.kind
        name = None
        by_ref = None
        if self._peek_is('='):
            self._advance()
            if kind == 'list':
                name, by_ref = self._parse_import_name_list()
            else:
                # = 后必须是 * 前缀（地址引用绑定）。
                # 裸标识符（import "xxx" = std）会报错，提示改用地址引用写法。
                if self._peek_is('*'):
                    self._advance()
                    by_ref = True
                else:
                    name_tok = self._peek()
                    if name_tok[0][0].isalpha() or name_tok[0][0] == '_' or ord(name_tok[0][0]) > 127:
                        raise self._error(
                            'import 命名引入右值只能是地址引用: 要么提前声明变量后取地址（import "xxx" = *std），要么直接写 import "xxx" = *xxx',
                            name_tok[1],
                            name_tok[2],
                            name_tok[3]
                        )
                    raise self._error(
                        'import = 后应为标识符（可带 * 前缀）',
                        name_tok[1],
                        name_tok[2],
                        name_tok[3]
                    )
                name_tok = self._advance()
                if not (name_tok[0][0].isalpha() or name_tok[0][0] == '_' or ord(name_tok[0][0]) > 127):
                    raise self._error(
                        'import = 后应为标识符（可带 * 前缀）',
                        name_tok[1],
                        name_tok[2],
                        name_tok[3]
                    )
                name = name_tok[0]

        # 列表形式校验：路径列表不能为空、名称数量与路径数量一致
        if kind == 'list':
            items = operand['list']['items']
            if not items:
                raise self._error(
                    'import 列表引入: 路径列表不能为空',
                    tok[1],
                    tok[2],
                    tok[3]
                )
            if isinstance(name, list) and len(name) != len(items):
                raise self._error(
                    f'import 列表引入: 名称数量 ({len(name)}) 与路径数量 ({len(items)}) 不一致',
                    tok[1],
                    tok[2],
                    tok[3]
                )
        return import_node(
            pos = pos,
            path = operand,
            name = name,
            by_ref = by_ref
        )

    # 解析 -> 表达式（引入文件所有内容，表达式符号，与 import 语义分离）：
    #   -> <expr>;              （单文件，运行时求值为字符串路径）
    #   -> [<expr>, ...];       （多文件：依次引入每个文件的所有内容）
    # 语义：不打包为 library，把目标文件的顶层声明全部展开到当前作用域；
    # 展开后若与当前作用域存在同名标识符，产生警告（不静默覆盖、不报致命错误）。
    # -> 不再支持命名引入（= name / = *name 均报错，请改用 import 关键字）。
    # 操作数右绑定优先级设为 prec_assign + 1：允许吞掉更高级运算符
    # （如 + 拼接），但停在 '=' 前，便于检测命名写法并给出明确提示。
    # AST 统一为 {"include": {"path": <表达式AST>, "pos": [l,c]}}
    def _parse_include_expr(self, tok: tuple[str, int, int, str]) -> dict:
        pos = [tok[1], tok[2]]
        operand = self._parse_expression(prec_assign + 1)
        kind = operand.kind
        if self._peek_is('='):
            raise self._error(
                '-> 已不再支持命名引入（= name / = *name），语义已改为引入文件所有内容到当前作用域；如需库命名引入请使用 import 关键字',
                tok[1],
                tok[2],
                tok[3]
            )
        if kind == 'list':
            items = operand['list']['items']
            if not items:
                raise self._error(
                    '-> 引入列表: 路径列表不能为空',
                    tok[1],
                    tok[2],
                    tok[3]
                )
        return include_node(pos = pos, path = operand)

    # 解析 import 命名列表 [ *n1, *n2, ... ]，
    # 元素必须是带 * 前缀的静态标识符（地址引用绑定），
    # 裸标识符元素（[n1, n2]）直接报错。
    # 返回 (标识符字符串列表, 引用绑定标记列表)
    def _parse_import_name_list(self) -> tuple[list[str], list[bool]]:
        self._expect('[')
        names: list[str] = []
        by_refs: list[bool] = []
        while True:
            self._skip_comments()
            if self._peek_is(']'):
                self._advance()
                return names, by_refs

            # 元素必须带 * 前缀（地址引用绑定），裸标识符元素直接报错
            if self._peek_is('*'):
                self._advance()
                by_ref = True
            else:
                name_tok = self._peek()
                if name_tok[0][0].isalpha() or name_tok[0][0] == '_' or ord(name_tok[0][0]) > 127:
                    raise self._error(
                        'import 名称列表: 元素应为地址引用（带 * 前缀）: import ["path1", "path2"] = [*n1, *n2]',
                        name_tok[1],
                        name_tok[2],
                        name_tok[3]
                    )
                raise self._error(
                    'import 名称列表: 元素应为标识符（可带 * 前缀）',
                    name_tok[1],
                    name_tok[2],
                    name_tok[3]
                )
            name_tok = self._advance()
            if not (name_tok[0][0].isalpha() or name_tok[0][0] == '_' or ord(name_tok[0][0]) > 127):
                raise self._error(
                    'import 名称列表: 元素应为标识符（可带 * 前缀）',
                    name_tok[1],
                    name_tok[2],
                    name_tok[3]
                )
            names.append(name_tok[0])
            by_refs.append(by_ref)
            self._skip_comments()
            if self._peek_is(','):
                self._advance()

    # 核心 Pratt 解析：先 nud 然后循环 led（表达式内部跳过注释）
    def _parse_expression(self, min_prec: int) -> dict:
        self._skip_comments()
        if self._pos >= len(self._tokens):
            line, col, f = self._eof_pos()
            raise self._error('意外的标记: 文件结束', line, col, f)
        tok = self._advance()
        left = self._nud(tok)
        while True:
            self._skip_comments()
            if self._pos >= len(self._tokens) or self._lbp(self._peek()) <= min_prec:
                break
            tok = self._advance()
            left = self._led(left, tok)
        return left

    # 前缀解析：字面量、一元运算符、括号、代码块、列表
    def _nud(self, tok: tuple[str, int, int, str]) -> dict:
        val, line, col, f = tok
        pos = [line, col]

        # 字面量节点
        # 裸数字：无小数点为整数，含小数点为 number；下划线数位分隔由 tokenizer 校验
        if val[0].isdigit():
            if '.' in val:
                return number_node(pos = pos, value = val)
            return integer_node(pos = pos, value = val)
        if val.startswith('"') and val.endswith('"') or (val.startswith("'") and val.endswith("'")):
            return self._parse_string_literal(val, pos)
        if val.startswith('`') and val.endswith('`'):
            return special_number_node(pos = pos, value = val)

        # 复合结构前缀
        if val == '{':
            return self._parse_brace_or_code(tok)
        if val == '[':
            return self._parse_list(tok)
        if val == '(':
            # 括号表达式：消费 '(' 后对内部做完整表达式解析（不是单个 factor），
            # 消费 ')' 后生成 Brackets 节点，保留左括号的 line/col 供报错定位；
            # 无括号的表达式仍走原 Expression 节点路径。
            inner = self._parse_expression(prec_min)
            self._expect(')')
            return brackets_node(pos = pos, expr = inner)

        # break 语句（零元运算符，无操作数）
        if val == 'break':
            return break_node(pos = pos)

        # contiune 语句（零元运算符，无操作数，跳出当前迭代）
        if val == 'contiune':
            return contiune_node(pos = pos)

        # import 动态引入（表达式符号，前缀解析）：语义保持不变
        if val == 'import':
            return self._parse_import_expr(tok)

        # -> 引入文件所有内容（表达式符号，前缀解析）：与 import 语义分离，
        # 不再表示 import（打包为 library），而是展开全部顶层声明到当前作用域
        if val == '->':
            return self._parse_include_expr(tok)

        # 带类型的连续/数量声明：&N:类型 等，是连续声明运算符的表达式形式。
        if val in ('*', '**', '***', '&', '&&', '&&&') and self._looks_like_typed_space(
            self._pos,
            terminators = (')', ']', ',', '=', ';')
        ):
            return self._parse_typed_space(tok)

        # 定类声明是 * / ** / *** 前缀运算符的表达式形式，
        # 可出现在括号、参数列表等表达式位置，不局限于独立语句。
        if val in ('*', '**', '***') and self._looks_like_typed_declaration(
            self._pos,
            terminators = (')', ']', ',', '=', ';')
        ):
            return self._parse_typed_declaration(tok)

        # 一元运算符
        rbp = _prefix_rbp.get(val)
        if rbp is not None:
            operand = self._parse_expression(rbp)
            if val == '??':
                kind = operand.kind
                if kind not in ('name', 'member'):
                    raise self._error('注解运算符 ?? 后必须跟标识符或 库.成员', line, col, f)
            if val == 'delete':
                kind = operand.kind
                if kind not in ('name', 'member', 'subscript'):
                    raise self._error('delete 后必须跟标识符、成员或下标', line, col, f)
            if val in ('&', '&&', '&&&'):
                if operand.kind not in ('integer', 'number'):
                    raise self._error('连续声明操作数必须是整数', line, col, f)
            return unary_node(pos = pos, operator = val, operand = operand)

        # and 是二元逻辑与关键词，禁止作前缀（防止与一元 && 连续声明混淆）
        if val == 'and':
            raise self._error('and 是二元逻辑与运算符，不能用作前缀', line, col, f)

        # 标识符
        if val[0].isalpha() or val[0] == '_' or ord(val[0]) > 127:
            return name_node(pos = pos, value = val)
        raise self._error('意外的标记: ' + val, line, col, f)

    # 字符串字面量解析：支持插值 "${expr}"。
    # 设计（11 月 29 日调整）：
    #   "hello ${a}" 等价 "hello " + a.string；花括号内为完整表达式。
    #   插值符是 ${ 与 } 这一对，前缀 $ 使它与
    #   \N{CJK UNIFIED IDEOGRAPH-4E2D} 这类 Unicode 名称转义的花括号互不干涉。
    #   ${ 与 } 不配对时整段按字面文本处理，不产生插入。
    #   转义规则：\$ \{ \} \[ \] 输出对应的字面字符（反斜杠消失）。
    # 无插值时行为与旧版完全一致（原样返回 string 节点，解释器零新语义）。
    def _parse_string_literal(self, val: str, pos: list) -> dict:
        inner = val[1:-1]
        quote = val[0]
        segments = self._scan_string_segments(inner, pos)
        if not segments:
            return string_node(pos = pos, value = val)
        if len(segments) == 1 and segments[0][0] == 'str':
            data = segments[0][1]

            # 无 \$ \{ \} \[ \] 转换时原样返回，与旧版行为完全一致；
            # 有字面转义时按片段构造 value（反斜杠已去掉）
            if data == inner:
                return string_node(pos = pos, value = val)
            return string_node(pos = pos, value = quote + data + quote)
        nodes: list[dict] = []
        for seg in segments:
            if seg[0] == 'str':
                nodes.append(
                    string_node(pos = pos, value = quote + seg[1] + quote)
                )
            else:
                el, ec = self._advance_pos(pos[0], pos[1] + 1, inner[:seg[2]])
                nodes.append(self._parse_interpolated_expr(seg[1], el, ec))

        # 串以插值开头（首节点非 string 字面量）时补空串，保证结果始终为 string
        if nodes[0].kind != 'string':
            nodes.insert(0, string_node(pos = pos, value = '""'))
        acc = nodes[0]
        for nd in nodes[1:]:
            acc = binary_node(
                pos = pos,
                operator = '+',
                left = acc,
                right = nd
            )
        return acc

    # 扫描字符串内容（不含外层引号），拆分为交替的字符串片段与插值表达式源码。
    # 返回 [('str', 片段字符, 0), ('expr', 表达式源码, 表达式在 inner 中的起始下标), ...]。
    # 规则：\$ \{ \} \[ \] 输出对应的字面字符（反斜杠消失）；
    #       \N{名称} 整体属于字符串片段（名称里的花括号不参与插值）；
    #       其余 \x 原样保留（保留转义语义）；
    #       裸 ${ 向后找配对的 }（跳过转义与表达式内字符串，嵌套 { 计深度），
    #       找到则进入插值段；找不到则 ${ 整段按普通字符处理，不插入。
    def _scan_string_segments(self, inner: str, pos: list) -> list:
        segments: list = []
        cur: list[str] = []
        i = 0
        n = len(inner)
        while i < n:
            ch = inner[i]
            if ch == '\\':
                if i + 1 < n:
                    nxt = inner[i + 1]

                    # \N{名称}：整体保留原样，交给解释器解码，花括号不算插值
                    if nxt == 'N' and inner[i + 2:i + 3] == '{':
                        close = inner.find('}', i + 3)
                        if close < 0:
                            cur.append(inner[i:])
                            i = n
                        else:
                            cur.append(inner[i:close + 1])
                            i = close + 1
                        continue
                    if nxt in '{}[]$':
                        cur.append(nxt)
                    else:
                        cur.append(ch)
                        cur.append(nxt)
                    i += 2
                else:
                    cur.append(ch)
                    i += 1
            elif ch == '$' and inner[i + 1:i + 2] == '{':
                j = i + 2
                depth = 1
                quote = ''
                found = False
                while j < n:
                    c = inner[j]
                    if c == '\\':
                        j += 2
                        continue
                    if quote:
                        if c == quote:
                            quote = ''
                        j += 1
                        continue
                    if c == '"' or c == "'":
                        quote = c
                        j += 1
                        continue
                    if c == '{':
                        depth += 1
                    elif c == '}':
                        depth -= 1
                        if depth == 0:
                            found = True
                            break
                    j += 1
                if found:
                    if cur:
                        segments.append(('str', ''.join(cur), 0))
                        cur = []
                    expr_src = inner[i + 2:j]
                    if not expr_src.strip():
                        raise self._error(
                            '插值表达式不能为空',
                            pos[0],
                            pos[1]
                        )
                    segments.append(('expr', expr_src, i + 2))
                    i = j + 1
                    continue
                cur.append(ch)
                i += 1
            else:
                cur.append(ch)
                i += 1
        if cur:
            segments.append(('str', ''.join(cur), 0))
        return segments

    # 将插值表达式源码重新分词并解析为表达式 AST，并把节点 pos 平移到原文坐标
    def _parse_interpolated_expr(self, src: str, line: int, col: int) -> dict:
        if not src.strip():
            raise self._error('插值表达式不能为空', line, col)
        tk = tokenizer(src, filename = self._filename)
        toks = tk.tokenize()
        if not toks:
            raise self._error('插值表达式不能为空', line, col)
        sub = parser(toks)
        expr = sub._parse_expression(prec_min)
        self._shift_node_pos(expr, line - 1, col - 1)
        return expr

    # 递归平移 AST 节点的 pos（dict 中 'pos': [line, col]）：
    # 行号整体加 dl；仅片段首行（原行号 1）的列号加 dc，
    # 跨行片段后续行的列保持片段内相对值。
    def _shift_node_pos(self, node, dl: int, dc: int) -> None:
        if not isinstance(node, ast_node):
            return
        for item in node.walk():
            pos = item.pos
            if isinstance(pos, list) and len(pos) == 2:
                orig_line = pos[0]
                pos[0] += dl
                if orig_line == 1:
                    pos[1] += dc

    # 从 (line, col) 出发前进 offset 个字符（跨行感知），返回新的 (line, col)
    @staticmethod
    def _advance_pos(line: int, col: int, text: str) -> tuple:
        for ch in text:
            if ch == '\n':
                line += 1
                col = 1
            else:
                col += 1
        return line, col

    # 中缀解析：二元运算、索引、调用、构造、成员访问、三目、try 等
    def _led(self, left: dict, tok: tuple[str, int, int, str]) -> dict:
        val, line, col, f = tok
        real = val
        pos = [line, col]

        # 索引：a[b]
        if real == '[':
            right = self._parse_expression(prec_min)
            self._expect(']')
            return subscript_node(pos = pos, left = left, right = right)

        # 函数调用：a(b, c)
        if real == '(':
            args = self._parse_items(')')
            return function_node(pos = pos, name = left, arg = args)

        # 构造：A{x: 1, y: 2}
        if real == '{':
            items = self._parse_items('}')
            return new_node(pos = pos, type = left, include = items)

        # 成员访问：a.b
        if real == '.':
            if self._pos >= len(self._tokens):
                raise self._error('成员名应为标识符: 文件结束', line, col, f)
            name_tok = self._advance()
            nv, nl, nc, nf = name_tok
            if not (nv[0].isalpha() or nv[0] == '_' or ord(nv[0]) > 127):
                raise self._error('成员名应为标识符: ' + nv, nl, nc, nf)
            right = name_node(pos = [nl, nc], value = nv)
            return member_node(pos = pos, left = left, right = right)

        # 三目运算符：a ? b : c
        if real == '?':
            true_branch = self._parse_expression(prec_min)
            col_tok = self._advance()
            if col_tok[0] != ':':
                raise self._error('三目运算符缺少 ":"', col_tok[1], col_tok[2], col_tok[3])
            false_bp = _infix_lbp.get(real, prec_equal) - 1
            false_branch = self._parse_expression(false_bp)
            return ternary_node(
                pos = pos,
                operator = '?',
                condition = left,
                true_branch = true_branch,
                false_branch = false_branch
            )

        # try 语句：a | e : catch | : finally
        if real == '|':
            error_arg = self._parse_expression(prec_min)
            col_tok = self._advance()
            if col_tok[0] != ':':
                raise self._error('try 语句缺少 ":"', col_tok[1], col_tok[2])
            catch_block = self._parse_expression(prec_min)
            else_block: dict | None = None
            if self._pos < len(self._tokens) and self._peek_is(':'):
                self._advance()
                else_block = self._parse_expression(
                    _infix_lbp.get(real, prec_equal) - 1
                )
            return try_node(
                pos = pos,
                left = left,
                error_arg = error_arg,
                catch_block = catch_block,
                else_block = else_block
            )

        # 普通二元运算符（含赋值）
        lbp = _infix_lbp.get(real)
        if lbp is not None:
            right_bp = lbp if real not in _right_assoc else lbp - 1
            right = self._parse_expression(right_bp)
            if real == '=>':
                if left.kind != 'list':
                    raise self._error(
                        '=> 左侧必须是参数列表 [a, b, ...]',
                        tok[1],
                        tok[2],
                        tok[3]
                    )
                if right.kind != 'code':
                    raise self._error(
                        '=> 右侧必须是代码块 { ... }',
                        tok[1],
                        tok[2],
                        tok[3]
                    )
            operator = '&&' if real == 'and' else real
            if real in (
                '=',
                '+=',
                '-=',
                '*=',
                '/=',
                '\\=',
                '%=',
                '^=',
                '&=',
                '|='
            ):
                if left.kind == 'list':
                    raise self._error('无效的赋值目标', line, col, f)
                return assignment_node(pos = pos, operator = operator, left = left, right = right)
            return binary_node(pos = pos, operator = operator, left = left, right = right)
        raise self._error('意外的运算符: ' + val, line, col, f)

    # 解析代码块 { ... }，返回 code 节点
    def _parse_code_block(self, tok: tuple[str, int, int, str]) -> dict:
        pos = [tok[1], tok[2]]
        stmts = []
        while self._pos < len(self._tokens):
            self._skip_comments()
            if self._pos >= len(self._tokens) or self._peek_is('}'):
                break
            if self._peek_is(';'):
                self._advance()
                continue

            # 注解语句：仅语句级，解析后记录到注解表
            cur = self._peek()
            if cur and cur[0].startswith('@') and cur[0].endswith('#;'):
                self._parse_annotation()
                continue
            stmts.append(self._parse_statement())
        self._expect('}')
        return code_node(pos = pos, statements = stmts)

    # 解析裸花括号：先试探是否为 {k: v, k2: v2, ...} 字典字面量；
    # 若不存在顶层 ':' 或解析中途失败则回退为代码块 code 语义。
    # 块首为定类声明时直接按代码块解析：字典字面量条目不可能含顶层分号，
    # 由 _looks_like_typed_declaration 的 need_semicolon 判别。
    # 空 {} 维持代码块语义（空字典需用 dictionary{} 构造）。
    def _parse_brace_or_code(self, tok: tuple[str, int, int, str]) -> dict:
        pos = [tok[1], tok[2]]
        if self._peek_is('}'):
            return self._parse_code_block(tok)
        if self._looks_like_typed_declaration(self._pos, need_semicolon = True):
            return self._parse_code_block(tok)
        saved = self._pos
        try:
            first_key = self._parse_expression(prec_min)
        except Exception:
            self._pos = saved
            return self._parse_code_block(tok)
        if not self._peek_is(':'):
            self._pos = saved
            return self._parse_code_block(tok)

        # 确认是字典字面量，后续错误直接抛出（错误信息清晰）
        # 消费 ':'
        self._advance()
        items = [[first_key, self._parse_expression(prec_min)]]
        while self._pos < len(self._tokens):
            self._skip_comments()
            if self._peek_is('}'):
                break
            if not self._peek_is(','):
                t = self._peek()
                suffix = t[0] if t else '文件结束'
                if t is None:
                    line, col, f = self._eof_pos()
                else:
                    line, col, f = t[1], t[2], t[3]
                raise self._error(
                    '期望 "," 或 "}"，但遇到 ' + suffix,
                    line,
                    col,
                    f
                )

            # 消费 ','
            self._advance()
            self._skip_comments()
            if self._peek_is('}'):
                raise self._error(
                    '期望键值对，但遇到 "}"',
                    self._tokens[self._pos][1],
                    self._tokens[self._pos][2],
                    self._tokens[self._pos][3]
                )
            key = self._parse_expression(prec_min)
            if not self._peek_is(':'):
                t = self._peek()
                suffix = t[0] if t else '文件结束'
                if t is None:
                    line, col, f = self._eof_pos()
                else:
                    line, col, f = t[1], t[2], t[3]
                raise self._error(
                    '期望 ":"，但遇到 ' + suffix,
                    line,
                    col,
                    f
                )

            # 消费 ':'
            self._advance()
            value = self._parse_expression(prec_min)
            items.append([key, value])
        self._expect('}')
        return dictionary_literal_node(pos = pos, items = items)

    # 解析注解语句（@ [标识符][.{标识符}] # 内容 #;），记录注解后丢弃。
    # 新语法：@ 标识符 # 内容 #;，标识符可省略（省略时表示文件级注解，
    # 如 @ # 这是标准库 #; 即 @ 后直接 #，无标识符）。
    # 支持成员级注解：@ boolean.addition # 内容 #; 记录到 key "boolean.addition"
    def _parse_annotation(self) -> None:
        tok = self._advance()

        # 去掉开头的 '@'
        raw = tok[0][1:]
        i = 0
        while i < len(raw) and raw[i] in ' \t\r\n':
            i += 1
        target = ''
        if i < len(raw) and self._is_ident_start(raw[i]):
            j = i
            while j < len(raw) and self._is_ident_continue(raw[j]):
                j += 1
            target = raw[i:j]

            # 成员级注解：允许 类型名.成员名 形式（如 boolean.addition）
            while j < len(raw) and raw[j] == '.':
                k = j + 1
                if k >= len(raw) or not self._is_ident_start(raw[k]):
                    break
                while k < len(raw) and self._is_ident_continue(raw[k]):
                    k += 1
                target += '.' + raw[j + 1:k]
                j = k
            i = j
        while i < len(raw) and raw[i] in ' \t\r\n':
            i += 1
        if i >= len(raw) or raw[i] != '#':
            raise self._error('注解语句缺少 "#"', tok[1], tok[2], tok[3])
        content = raw[i + 1:].strip()

        # 去掉结尾的 '#;'（token 已包含结束符）
        if content.endswith('#;'):
            content = content[:-2].rstrip()
        elif content.endswith('#'):
            content = content[:-1].rstrip()
        if target:
            self._annotations[target] = content
        else:
            self._file_annotation = content

    # 判断字符能否作为标识符开头
    @staticmethod
    def _is_ident_start(ch: str) -> bool:
        return ch.isalpha() or ch == '_' or ord(ch) > 127

    # 判断字符能否在标识符中延续
    @staticmethod
    def _is_ident_continue(ch: str) -> bool:
        return parser._is_ident_start(ch)

    # 解析列表 [ ... ]，返回 list 节点
    def _parse_list(self, tok: tuple[str, int, int, str]) -> dict:
        pos = [tok[1], tok[2]]
        items = self._parse_items(']')
        return list_node(pos = pos, items = items)

    # 解析由分隔符（,）分隔的项序列，直到遇到 closing
    def _parse_items(self, closing: str) -> list:
        items: list[dict] = []
        expect_item = True
        while self._pos < len(self._tokens):
            self._skip_comments()
            if self._pos >= len(self._tokens) or self._peek_is(closing):
                break
            if self._peek_is(','):
                if expect_item:
                    items.append(
                        self._make_none(
                            self._tokens[self._pos]
                        )
                    )
                self._advance()
                expect_item = True
            else:
                items.append(self._parse_expression(prec_min))
                expect_item = False
        if expect_item and items:
            items.append(
                self._make_none(
                    self._tokens[self._pos - 1] if self._pos > 0 else self._tokens[0]
                )
            )
        if self._pos < len(self._tokens):
            self._expect(closing)
        return items

    # 跳过注释 token（以 # 开头和结尾的）
    def _skip_comments(self) -> None:
        while self._pos < len(self._tokens) and self._tokens[self._pos][0].startswith('#'):
            self._pos += 1

    # 查看当前 token
    def _peek(self) -> tuple[str, int, int, str] | None:
        if self._pos < len(self._tokens):
            return self._tokens[self._pos]
        return None

    # 判断当前 token 是否为指定值
    def _peek_is(self, val: str) -> bool:
        t = self._peek()
        return t is not None and t[0] == val

    # 前进一个 token
    def _advance(self) -> tuple[str, int, int, str]:
        t = self._tokens[self._pos]
        self._pos += 1
        return t

    # 期望当前 token 为指定值，否则报错
    def _expect(self, val: str) -> tuple[str, int, int, str]:
        self._skip_comments()
        t = self._peek()
        if t is None or t[0] != val:
            suffix = t[0] if t else '文件结束'
            if t is None:
                line, col, f = self._eof_pos()
            else:
                line, col, f = t[1], t[2], t[3]
            raise self._error(
                '期望 "' + val + '"，但遇到 ' + suffix,
                line,
                col,
                f
            )
        return self._advance()

    # 获取 token 的中缀优先级
    def _lbp(self, tok: tuple[str, int, int, str] | None) -> int:
        if tok is None:
            return -1
        real = tok[0]
        return _infix_lbp.get(real, -1)

    # 构造空值节点（用于空列表项或空参数）
    @staticmethod
    def _make_none(tok: tuple[str, int, int, str]) -> dict:
        return name_node(pos = [tok[1], tok[2]], value = 'none')

    # 构造解析错误
    def _error(self, msg: str, line: int, col: int, file: str | None = None):
        return tanex_script_error(
            message = msg,
            file = file or self._filename,
            line = line,
            col = col,
            code = 'parser'
        )
