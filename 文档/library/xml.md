# `xml` XML 序列化库

> **导入**：`import "standard/xml" = *xml;`
> **来源**：`核心/standard_src/xml.tsuc`，纯 Tanex Script 实现
> **版本**：0.19.0 引入

---

## 模块概述

提供 TSuc 值 ↔ XML 文本的双向转换，接口与 [`json`](json.md) 对称（`stringify` / `parse` 成对出现）。
映射规则与 Python 的 `xmltodict` 保持一致，便于和 `json` 模块互转：

| XML | TSuc |
|-----|------|
| 元素 | `Dictionary` 的一个键，键名是标签名 |
| 属性 | 同名元素字典里的 `"@属性名"` 键 |
| 文本内容 | 同名元素字典里的 `"#text"` 键 |
| 重复出现的同名子元素 | 该键的值变成 `List` |
| 只有文本、没有子元素和属性 | 直接返回 `String` |
| 空元素 `<a />` | `none` |

**依赖**：`standard` 库（内部使用列表/字典/字符串操作）。

---

## 导出列表 (`public`)

```tanex script
*** public = ["stringify", "to_text", "parse", "parse_element"];
```

---

## 逐条目规范

### `stringify` — 序列化为 XML 文本

> **签名**：`*** stringify = [*value, [*declaration, boolean, false]] => { ... }`
> **参数**：
>
> | 名称 | 类型 | 必填 | 默认 | 说明 |
> |------|------|------|------|------|
> | `value` | `Dictionary` | 是 | — | 顶层必须是字典，键为标签名或 `"@属性"` / `"#text"` |
> | `declaration` | `Boolean` | 否 | `false` | 为 `true` 时前置 XML 声明 |
>
> **返回值**：`String`（XML 文本）
> **异常**：顶层不是字典时抛出 `error{"xml stringify: 顶层必须是字典"}`
> **复杂度**：O(N) 值大小
> **示例**：
> ```tanex script
> * doc = dictionary{};
> * body = dictionary{};
> body["@id"] = "7";
> body["item"] = [1, 2];
> doc["root"] = body;
> xml.stringify(doc);        # => <root id="7"><item>1</item><item>2</item></root> #;
> xml.stringify(doc, true);  # => 前面多一行 <?xml version="1.0" encoding="UTF-8"?> #;
> ```
> **注意事项**：
> - 空字典或 `none` 内容输出自闭合标签 `<a />`（斜杠前有一个空格）
> - 属性值转义 `&` `<` `>` `"` `'`，文本内容只转义 `&` `<` `>`

---

### `to_text` — 序列化为不带声明的 XML 文本

> **签名**：`*** to_text = [*value] => { $ stringify(value, false); }`
> **参数**：`value` (`Dictionary`) — 同 `stringify`
> **返回值**：`String`
> **说明**：等价于 `stringify(value)`，名字更直观，常用于 roundtrip 断言。

---

### `parse` — 解析完整 XML 文档

> **签名**：`*** parse = [*text] => { ... }`
> **参数**：`text` (`String`) — XML 文本
> **返回值**：`Dictionary`（单键：根标签名 → 内容）
> **异常**：
>
> | 情况 | 错误信息 |
> |------|----------|
> | 内容为空白 | `xml parse: 内容为空` |
> | 结束标签与开始标签不匹配 | `xml parse: 结束标签与开始标签不匹配` |
> | 根元素后还有内容 | `xml parse: 根元素之后还有多余内容` |
> | 元素名缺失 | `xml parse: 元素名不合法` |
>
> **复杂度**：O(N) 文本长度
> **示例**：
> ```tanex script
> * doc = xml.parse("<root id=\"7\"><item>a</item><item>b</item></root>");
> doc["root"]["@id"];        # => "7" #;
> doc["root"]["item"].size;  # => 2 #;
> ```
> **注意事项**：
> - 允许根元素前后出现空白与注释，但只能有一个根元素
> - 实体支持 `&amp;` `&lt;` `&gt;` `&quot;` `&apos;` 与数字实体 `&#65;` / `&#x42;`；不认识的实体原样保留

---

### `parse_element` — 解析单个元素

> **签名**：`*** parse_element = [*text] => { ... }`
> **参数**：`text` (`String`) — 一段以元素开头的文本
> **返回值**：`Dictionary`（单键：标签名 → 内容）；返回值与 `parse` 形状一致，只是不要求"唯一根元素 + 无剩余内容"的整篇校验
> **示例**：
> ```tanex script
> * fragment = xml.parse_element("<leaf>x</leaf>");
> xml.to_text(fragment);   # => <leaf>x</leaf> #;
> ```

---

## 内部辅助（以下划线 `_` 前缀）

| 函数 | 用途 |
|------|------|
| `_parse_element` | 解析一个元素，返回 `[标签名, 内容]` 列表 |
| `_parse_attributes` / `_parse_content` | 属性段与内容段解析 |
| `_attach_attributes` | 把属性挂到内容上（纯文本内容会被提升为字典） |
| `_merge_child` | 合并同名子元素（出现两次起变成列表） |
| `_unescape` / `_escape_text` / `_escape_code` | 实体解码与转义 |
| `_text_equals` | 逐字符比较字符串（规避 `string.equal` 在长度不同时越界） |
| `_peek` / `_peek_at` / `_next` / `_skip_misc` | 游标工具，游标放在单元素列表 `_cursor` 里 |

---

## 已知限制

- **混合内容会丢顺序**：`<r>head<b />tail</r>` 的文本会合并成一个 `#text`（`headtail`），序列化时文本排在子元素之前，无法还原原始交错顺序。这是 xmltodict 风格映射的固有代价；需要保序请直接处理文本。
- **不支持**：命名空间前缀的语义解析（`xmlns` 只当普通属性）、CDATA 内容原样当文本、DTD / 处理指令（除 XML 声明外会被跳过）。

---

## 版本历史

| 版本 | 变更 |
|------|------|
| 0.19.0 | 新增模块：`stringify`、`to_text`、`parse`、`parse_element` |
