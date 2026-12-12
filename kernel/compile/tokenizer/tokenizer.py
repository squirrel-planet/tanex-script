import re
import sys
import unicodedata
from compile.preprocessor.source_map import source_map

sys.path.append('..')

from errors import tanex_script_error

# 字符串字面量中的单字符转义；多字符形态（八进制、\x、\u、\U、\N）另行校验
# 集合与 CPython 的 str 字面量对齐：放开 \a，双引号内也允许 \'
# \$ \{ \} \[ \] 是本语言特有：输出对应字面字符，不触发插值
_simple_escapes = frozenset({'a', 'b', 'f', 'n', 'r', 't', 'v', '\\', '"', "'", '{', '}', '[', ']', '$'})

# 八进制与十六进制数字集合，供多字符转义按位读取
_octal_digits = frozenset('01234567')
_hex_digits = frozenset('0123456789abcdefABCDEF')

# Unicode 码点上限，\U 转义不得超过该值
_max_codepoint = 0x10FFFF

# 裸数字文本：整数部分必填，小数点后必须紧跟数字，下划线仅作数位分隔
_number_text = re.compile('^[0-9][0-9_]*(?:[.][0-9][0-9_]*)?$')

# 反引号特殊数字文本：0x 十六进制、0b 二进制、0o 八进制、0d 十进制或 e 科学计数法
_special_number_text = re.compile(
    '^(?:[+-]?0[xX][0-9a-fA-F]+|[+-]?0[bB][01]+|[+-]?0[oO][0-7]+|[+-]?0[dD][0-9]+|[+-]?[0-9]+(?:[.][0-9]+)?[eE][+-]?[0-9]+)$'
)

# 非值关键字集合，这些关键字不作为值参与表达式
# and 在 parser 层作为二元逻辑与运算符（等价 &&）处理，故列入非值词（不作标识符值、不作 && 别名）
_non_value_words = frozenset(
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

# 关键字别名，分词时直接映射为对应运算符
# 注意：and 不在别名表——它在 parser 层作为二元逻辑与运算符（等价 &&）处理，
#      若在词法层映射为 &&，`and 3` 会被前缀一元 && 解析为连续声明，必须避免。
_keyword_aliases = {
    'or': '||',
    'not': '!',
    'is': '=='
}

# 分词器，将源码字符串分解为 token 流
class tokenizer(object):

    def __init__(self, source: str, filename: str = '<unknown>', source_map: source_map | None = None):
        self._source = source
        self._filename = filename
        self._source_map = source_map
        self._pos = 0
        self._line = 1
        self._col = 1

    # 执行分词，返回 (值, 行, 列, 文件名) 元组列表
    def tokenize(self) -> list[tuple[str, int, int, str]]:
        result: list[tuple[str, int, int, str]] = []
        while self._pos < len(self._source):
            self._skip_whitespace()
            if self._pos >= len(self._source):
                break
            ch = self._source[self._pos]
            if ch == '@':
                result.append(self._read_annotation())
            elif ch == '#':
                result.append(self._read_comment())
            elif ch == '"' or ch == "'":
                result.append(self._read_string(ch))
            elif ch == '`':
                result.append(self._read_special_number())
            elif ch.isdigit():
                result.append(self._read_number())
            elif self._is_identifier_start(ch):
                result.append(self._read_name())
            else:
                result.append(self._read_operator_or_delimiter())
        self._validate(result)
        return result

    # 判断 token 是否为值（参与表达式计算）
    @staticmethod
    def _is_value(val: str) -> bool:
        if not val:
            return False
        if val in _non_value_words:
            return False
        if val in (']', ')', '}'):
            return False
        if len(val) >= 2:
            if val[0] == '"' and val[-1] == '"' or (val[0] == "'" and val[-1] == "'"):
                return True
        if _number_text.match(val):
            return True
        if val[0] == '`':
            return True
        if val[0].isalpha() or val[0] == '_' or ord(val[0]) > 127:
            return True
        return False

    # 判断 token 是否为运算符或分隔符
    @staticmethod
    def _is_operator_or_delim(val: str) -> bool:
        if not val:
            return False
        if val in _non_value_words:
            return True
        if val in (';', ',', ':', '.', '?', '~'):
            return True
        if val.startswith('#') and val.endswith('#'):
            return True
        if val.startswith('@') and val.endswith('#;'):
            return True
        return False

    # 验证 token 序列：相邻 value 之间必须用分号或运算符分隔
    def _validate(self, tokens: list[tuple[str, int, int, str]]):
        for i in range(len(tokens) - 1):
            v1, l1, c1, f1 = tokens[i]
            v2, l2, c2, f2 = tokens[i + 1]
            if self._is_value(v1) and self._is_value(v2):
                raise self._make_error_at(
                    f'语句缺少结束符分号: "{v1}" 后应为分号或运算符',
                    l2,
                    c2,
                    f2
                )

    # 前进一个字符并更新行号列号，返回被跳过的字符
    def _advance(self) -> str:
        ch = self._source[self._pos]
        self._pos += 1
        if ch == '\n':
            self._line += 1
            self._col = 1
        else:
            self._col += 1
        return ch

    # 向前查看当前或偏移位置的字符
    def _peek(self, offset: int = 0) -> str:
        idx = self._pos + offset
        if 0 <= idx < len(self._source):
            return self._source[idx]
        return ''

    # 通过源映射解析实际文件名
    def _resolve_file(self, line: int) -> str:
        if self._source_map:
            mapped = self._source_map.lookup(line)
            if mapped:
                return mapped[0]
        return self._filename

    # 构造 token 元组，可指定行列（用于起始标记）
    def _make_token(self, value: str, line: int | None = None, col: int | None = None) -> tuple[str, int, int, str]:
        l = line or self._line
        c = col or self._col
        f = self._resolve_file(l)
        return (value, l, c, f)

    # 构造当前行/列的错误
    def _error(self, message: str):
        return tanex_script_error(
            message = message,
            file = self._filename,
            line = self._line,
            col = self._col,
            code = 'tokenizer'
        )

    # 构造指定行列的错误（用于验证阶段）
    def _make_error_at(self, message: str, line: int, col: int, file: str | None = None):
        return tanex_script_error(
            message = message,
            file = file or self._filename,
            line = line,
            col = col,
            code = 'tokenizer'
        )

    # 跳过空白字符（空格、制表符、回车、换行）
    def _skip_whitespace(self):
        while self._pos < len(self._source):
            ch = self._source[self._pos]
            if ch in ' \t\r\n':
                self._advance()
            else:
                break

    # 读取注释 token（# ... #）
    def _read_comment(self):
        start_line = self._line
        start_col = self._col
        self._advance()
        value_chars: list[str] = ['#']
        while self._pos < len(self._source):
            ch = self._source[self._pos]
            self._advance()
            value_chars.append(ch)
            if ch == '#':
                break
        else:
            raise self._error('未闭合的注释')
        return self._make_token(''.join(value_chars), start_line, start_col)

    # 读取注解 token（@ [标识符][.成员] # ... #;），注解为注释的变种。
    # 新语法：@ 标识符 # 内容 #;，标识符可省略（省略时表示文件级注解）。
    # 支持成员级注解：@ boolean.addition # 内容 #;
    def _read_annotation(self):
        start_line = self._line
        start_col = self._col

        # 跳过 '@'
        self._advance()
        value_chars: list[str] = ['@']

        # 跳过空白
        while self._pos < len(self._source) and self._source[self._pos] in ' \t\r\n':
            value_chars.append(self._source[self._pos])
            self._advance()

        # 可选标识符（含成员级 类型.成员）
        if self._pos < len(self._source) and self._is_identifier_start(self._source[self._pos]):
            while self._pos < len(self._source) and self._is_identifier_continue(self._source[self._pos]):
                value_chars.append(self._source[self._pos])
                self._advance()
            while self._pos < len(self._source) and self._source[self._pos] == '.':
                value_chars.append('.')
                self._advance()
                if self._pos >= len(self._source) or not self._is_identifier_start(self._source[self._pos]):
                    raise self._error('注解成员名不完整')
                while self._pos < len(self._source) and self._is_identifier_continue(self._source[self._pos]):
                    value_chars.append(self._source[self._pos])
                    self._advance()

        # 跳过空白
        while self._pos < len(self._source) and self._source[self._pos] in ' \t\r\n':
            value_chars.append(self._source[self._pos])
            self._advance()
        if self._pos >= len(self._source) or self._source[self._pos] != '#':
            raise self._error('注解语句缺少 "#" 分隔符')
        value_chars.append('#')
        self._advance()

        # 读内容直到 '#;' 结束
        while self._pos < len(self._source):
            ch = self._source[self._pos]
            self._advance()
            value_chars.append(ch)
            if ch == '#':
                if self._pos < len(self._source) and self._source[self._pos] == ';':
                    value_chars.append(';')
                    self._advance()
                    break
        else:
            raise self._error('未闭合的注解')
        return self._make_token(''.join(value_chars), start_line, start_col)

    # 读取字符串 token（" ... " 或 ' ... '），支持转义；单引号内不允许真实换行
    def _read_string(self, quote: str):
        start_line = self._line
        start_col = self._col
        self._advance()
        value_chars: list[str] = [quote]
        while self._pos < len(self._source):
            ch = self._source[self._pos]
            if quote == "'" and ch in '\r\n':
                raise self._make_error_at('单引号字符串不能跨行；换行请写 \\n', self._line, self._col)
            self._advance()
            value_chars.append(ch)
            if ch == '\\':
                if quote == "'" and self._peek() in ('\r', '\n'):
                    raise self._make_error_at('单引号字符串不能跨行；换行请写 \\n', self._line, self._col)
                self._read_escape(value_chars)
            elif ch == quote:
                return self._make_token(''.join(value_chars), start_line, start_col)
        raise self._error('未闭合的字符串')

    # 校验并消费一个转义序列（反斜杠已入栈，_pos 指向反斜杠后的引导字符）
    # 覆盖 CPython str 字面量的全部形态：单字符、八进制、\x、\u、\U、\N{名称}、续行
    # 差异：CPython 对未知字符名称、越界八进制只给 SyntaxWarning；
    #       本语言没有警告通道，一律按无效转义在编译期报错
    def _read_escape(self, value_chars: list[str]):
        err_line = self._line
        err_col = self._col
        if self._pos >= len(self._source):
            raise self._error('未闭合的字符串')
        lead = self._source[self._pos]

        # 反斜杠加换行：续行，与 CPython 一致，运行时把二者一并删除
        if lead in '\r\n':
            value_chars.append(lead)
            self._advance()
            if lead == '\r' and self._pos < len(self._source) and (self._source[self._pos] == '\n'):
                value_chars.append('\n')
                self._advance()
            return

        if lead in _simple_escapes:
            value_chars.append(lead)
            self._advance()
            return

        # 八进制 \o \oo \ooo，最多 3 位，取值必须落在 0-0o377
        if lead in _octal_digits:
            digits = self._take_run(_octal_digits, 3)
            value_chars.append(digits)
            if int(digits, 8) > 0o377:
                raise self._make_error_at(
                    f'八进制转义 "\\{digits}" 超出范围 0-0o377；本语言按无效转义报错',
                    err_line,
                    err_col
                )
            return

        # \xhh、\uXXXX、\UXXXXXXXX：定长十六进制，位数必须足额
        if lead in 'xuU':
            width = {'x': 2, 'u': 4, 'U': 8}[lead]
            value_chars.append(lead)
            self._advance()
            digits = self._take_run(_hex_digits, width)
            value_chars.append(digits)
            if len(digits) != width:
                raise self._make_error_at(
                    f'无效的字符串转义序列 "\\{lead}{digits}"；\\{lead} 需要正好 {width} 位十六进制数字',
                    err_line,
                    err_col
                )
            if int(digits, 16) > _max_codepoint:
                raise self._make_error_at(
                    f'无效的字符串转义序列 "\\{lead}{digits}"；码点超出 Unicode 上限 {_max_codepoint:X}',
                    err_line,
                    err_col
                )
            return

        # \N{字符名称}：名称必须能在 Unicode 名称库中查到单个字符
        if lead == 'N':
            value_chars.append(lead)
            self._advance()
            if self._pos >= len(self._source) or self._source[self._pos] != '{':
                raise self._make_error_at(
                    '无效的字符串转义序列 "\\N"；\\N 后必须跟 {字符名称}',
                    err_line,
                    err_col
                )
            close = self._pos + 1
            while close < len(self._source) and self._source[close] != '}':
                if self._source[close] in '"\'':
                    break
                close += 1
            if close >= len(self._source) or self._source[close] != '}':
                raise self._make_error_at(
                    '无效的字符串转义序列 "\\N{..."；字符名称缺少闭合的 }',
                    err_line,
                    err_col
                )
            name = self._source[self._pos + 1:close]
            value_chars.append('{' + name + '}')
            while self._pos < close + 1:
                self._advance()
            if not name.strip():
                raise self._make_error_at(
                    '无效的字符串转义序列 "\\N{}"；字符名称不能为空',
                    err_line,
                    err_col
                )
            try:
                char = unicodedata.lookup(name)
            except KeyError:
                raise self._make_error_at(
                    f'无效的字符串转义序列 "\\N{{{name}}}"；未知的 Unicode 字符名称',
                    err_line,
                    err_col
                )
            if len(char) != 1:
                raise self._make_error_at(
                    f'无效的字符串转义序列 "\\N{{{name}}}"；\\N 只接受单个字符，不接受命名序列',
                    err_line,
                    err_col
                )
            return

        raise self._make_error_at(
            f'无效的字符串转义序列 "\\{lead}"；若需要字面反斜杠，请写成 "\\\\{lead}"',
            err_line,
            err_col
        )

    # 从当前位置连续读取最多 count 个属于 allowed 的字符，返回读到的文本
    def _take_run(self, allowed: frozenset, count: int) -> str:
        chars: list[str] = []
        while len(chars) < count and self._pos < len(self._source):
            ch = self._source[self._pos]
            if ch not in allowed:
                break
            chars.append(ch)
            self._advance()
        return ''.join(chars)

    # 读取反引号特殊数字 token（`0x9178`、`0b1010`、`0d123`、`1e8`）
    def _read_special_number(self):
        start_line = self._line
        start_col = self._col
        self._advance()
        value_chars: list[str] = ['`']
        while self._pos < len(self._source):
            ch = self._source[self._pos]
            if ch == '`':
                self._advance()
                value_chars.append(ch)
                raw = ''.join(value_chars)
                text = raw[1:-1]
                if not _special_number_text.match(text):
                    message = '特殊数字格式错误：仅支持 0x 十六进制、0b 二进制、0o 八进制、0d 十进制与 e 科学计数法'
                    if text[:2].lower() == '0a':
                        message = '特殊数字不支持 0a（无意义）：请使用 0x、0b、0d、0o 或 e'
                    raise self._make_error_at(message, start_line, start_col)
                return self._make_token(raw, start_line, start_col)
            if ch in '\r\n':
                raise self._make_error_at('特殊数字不能跨行', self._line, self._col)
            value_chars.append(ch)
            self._advance()
        raise self._error('未闭合的特殊数字字面量')

    # 读取裸数字 token：无小数点为整数，带小数点为 number（如 18、1.8）
    def _read_number(self):
        start_line = self._line
        start_col = self._col
        chars: list[str] = []
        while self._pos < len(self._source) and (self._source[self._pos].isdigit() or self._source[self._pos] == '_'):
            chars.append(self._source[self._pos])
            self._advance()
        if self._peek() == '.' and (self._peek(1).isdigit() or self._peek(1) == '_'):
            chars.append('.')
            self._advance()
            while self._pos < len(self._source) and (self._source[self._pos].isdigit() or self._source[self._pos] == '_'):
                chars.append(self._source[self._pos])
                self._advance()
        value = ''.join(chars)
        if '_' in value:
            self._validate_number_underscore(value, start_line, start_col)
        return self._make_token(value, start_line, start_col)

    # 校验数字字面量内容中的下划线数位分隔规则：
    # 下划线仅作数位分隔（不改变数值），不允许连续下划线、
    # 不允许数字开头/结尾的下划线、不允许小数点前后的下划线。
    # text 为无引号的裸数字文本。
    def _validate_number_underscore(self, raw: str, line: int, col: int):
        s = raw
        if s.startswith('-'):
            s = s[1:]
        if '.' in s:
            int_part, _, frac_part = s.partition('.')
        else:
            int_part, frac_part = s, ''
        self._check_underscore_segment(int_part, '整数部分', line, col)
        self._check_underscore_segment(frac_part, '小数部分', line, col)

    # 校验单个数字分段（整数部分或小数部分）中的下划线
    def _check_underscore_segment(self, seg: str, part_name: str, line: int, col: int):
        if not seg:
            return
        if '__' in seg:
            raise self._make_error_at(
                f'数字字面量{part_name}不允许连续下划线',
                line,
                col
            )
        if seg.startswith('_') or seg.endswith('_'):
            raise self._make_error_at(
                f'数字字面量{part_name}的下划线不能位于开头或结尾（下划线仅作数位分隔）',
                line,
                col
            )

    # 判断字符能否作为标识符开头
    def _is_identifier_start(self, ch: str) -> bool:
        return ch.isalpha() or ch == '_' or ord(ch) > 127

    # 判断字符能否在标识符中延续
    def _is_identifier_continue(self, ch: str) -> bool:
        return self._is_identifier_start(ch)

    # 读取标识符/关键字 token，遇到别名时映射为对应运算符
    def _read_name(self):
        start_line = self._line
        start_col = self._col
        chars: list[str] = []
        while self._pos < len(self._source) and self._is_identifier_continue(self._source[self._pos]):
            chars.append(self._source[self._pos])
            self._advance()
        name = ''.join(chars)
        alias = _keyword_aliases.get(name)
        if alias is not None:
            return self._make_token(alias, start_line, start_col)
        return self._make_token(name, start_line, start_col)

    # 读取运算符或分隔符 token，优先匹配多字符运算符
    def _read_operator_or_delimiter(self):
        ch = self._source[self._pos]
        start_line = self._line
        start_col = self._col

        # 三元、二元、赋值运算符匹配
        if ch == '*' and self._peek(1) == '*' and (self._peek(2) == '*'):
            return self._multi_char('***', start_line, start_col)
        if ch == '*' and self._peek(1) == '*':
            return self._multi_char('**', start_line, start_col)
        if ch == '*' and self._peek(1) == '=':
            return self._multi_char('*=', start_line, start_col)
        if ch == '<' and self._peek(1) == '<':
            return self._multi_char('<<', start_line, start_col)
        if ch == '<' and self._peek(1) == '=':
            return self._multi_char('<=', start_line, start_col)
        if ch == '<' and self._peek(1) == '-':
            return self._multi_char('<-', start_line, start_col)
        if ch == '>' and self._peek(1) == '>':
            return self._multi_char('>>', start_line, start_col)
        if ch == '>' and self._peek(1) == '=':
            return self._multi_char('>=', start_line, start_col)
        if ch == '=' and self._peek(1) == '=':
            return self._multi_char('==', start_line, start_col)
        if ch == '=' and self._peek(1) == '>':
            return self._multi_char('=>', start_line, start_col)
        if ch == '!' and self._peek(1) == '=':
            return self._multi_char('!=', start_line, start_col)
        if ch == '&' and self._peek(1) == '&' and (self._peek(2) == '&'):
            return self._multi_char('&&&', start_line, start_col)
        if ch == '&' and self._peek(1) == '&':
            return self._multi_char('&&', start_line, start_col)
        if ch == '&' and self._peek(1) == '=':
            return self._multi_char('&=', start_line, start_col)
        if ch == '|' and self._peek(1) == '|':
            return self._multi_char('||', start_line, start_col)
        if ch == '|' and self._peek(1) == '=':
            return self._multi_char('|=', start_line, start_col)
        if ch == '|' and self._peek(1) == '>':
            return self._multi_char('|>', start_line, start_col)
        if ch == '$' and self._peek(1) == '$':
            return self._multi_char('$$', start_line, start_col)
        if ch == '+' and self._peek(1) == '=':
            return self._multi_char('+=', start_line, start_col)
        if ch == '-' and self._peek(1) == '=':
            return self._multi_char('-=', start_line, start_col)
        if ch == '-' and self._peek(1) == '>':
            return self._multi_char('->', start_line, start_col)
        if ch == '/' and self._peek(1) == '=':
            return self._multi_char('/=', start_line, start_col)
        if ch == '\\' and self._peek(1) == '=':
            return self._multi_char('\\=', start_line, start_col)
        if ch == '%' and self._peek(1) == '=':
            return self._multi_char('%=', start_line, start_col)
        if ch == '^' and self._peek(1) == '=':
            return self._multi_char('^=', start_line, start_col)
        if ch == '?' and self._peek(1) == '?':
            return self._multi_char('??', start_line, start_col)

        # 单字符运算符和分隔符
        single_map = {
            '(': '(',
            ')': ')',
            '[': '[',
            ']': ']',
            '{': '{',
            '}': '}',
            ';': ';',
            ',': ',',
            ':': ':',
            '~': '~',
            '!': '!',
            '+': '+',
            '-': '-',
            '*': '*',
            '/': '/',
            '\\': '\\',
            '%': '%',
            '^': '^',
            '<': '<',
            '>': '>',
            '=': '=',
            '|': '|',
            '?': '?',
            '.': '.',
            '$': '$',
            '&': '&'
        }
        if ch in single_map:
            self._advance()
            return self._make_token(single_map[ch], start_line, start_col)
        raise self._error(f'非法字符: {repr(ch)}')

    # 生成多字符运算符 token
    def _multi_char(self, op: str, line: int, col: int):
        for _ in op:
            self._advance()
        return self._make_token(op, line, col)
