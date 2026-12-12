# `standard/container` 容器库

> **导入**：`import "standard/container" = *container;`（或 `import "standard" = *std;` 后用 `std.container.xxx`）
> **来源**：`核心/standard_src/container.tsuc`，纯 Tanex Script 实现
> **展开写法**：`-> "standard/container";` 后直接用 `stack`、`queue` 等，注意会一并铺平上级 `standard` 库的符号

---

## 模块概述

提供 13 个容器类型：链式链表、栈、队列、双端队列、二叉堆、优先队列、集合、二叉搜索树、并查集、前缀树、布隆过滤器。全部基于引导库的连续存储 `list{}` 或自定义 `type_type{}` 实现，不依赖 Python 后端。

**与 `list` 的关系**：语言内置的 `list` 是连续存储（`data`/`size`/`capacity`，索引 O(1)）；本模块的 `linked_list` 是原链表实现，追加 O(1)、索引 O(n)。

---

## 导出列表 (`public`)

```tanex script
*** public = [
    "linked_list", "linked_list_node",
    "stack", "queue", "double_ended_queue",
    "binary_heap", "priority_queue",
    "hash_set", "bst_node", "binary_search_tree", "disjoint_set",
    "trie", "bloom_filter"
];
```

---

## 逐条目规范

### 链表

#### `linked_list` — 单向链表

> **构造**：`linked_list{}` 空链表；`linked_list{列表}` 用现有列表初始化
> **成员**：`head`（首节点）、`tail`（尾节点）、`size`（元素个数，`Integer` 成员而非方法）
> **方法**：

| 方法 | 说明 | 复杂度 |
|------|------|--------|
| `append(value)` | 尾部追加 | O(1) |
| `index(i)` | 取第 `i` 个元素（越界报错） | O(n) |
| `index_set(i, value)` | 改写第 `i` 个元素 | O(n) |
| `delete_end()` | 删除尾部元素 | O(n) |
| `addition(other)` | 拼接两个链表，返回新链表 | O(n) |
| `multiply(count)` | 重复 `count` 次，返回新链表 | O(n·count) |

> **示例**：
```tanex script
import "standard" = *std;
import "standard/container" = *container;

* chain = container.linked_list{[1, 2, 3]};
std.print_line(chain.size, false);
chain.append(4);
std.print_line(chain.index(3), false);
* longer = chain.addition(container.linked_list{[5]});
std.print_line(longer.size, false);
```

---

#### `linked_list_node` — 链表节点

> **构造**：`linked_list_node{value, next}`（`next` 传 `none` 表示尾节点）
> **成员**：`value`（值）、`next`（下一节点，`linked_list_node` 或 `none`）
> **方法**：`index(i)` — 从当前节点起向下取第 `i` 个节点
> **说明**：一般不直接构造，由 `linked_list` 内部创建

---

### 线性容器

#### `stack` — 栈（后进先出）

> **构造**：`stack{}`
> **方法**：

| 方法 | 说明 |
|------|------|
| `push(value)` | 压栈 |
| `pop()` | 弹出栈顶并返回（空栈返回 `none`） |
| `top()` | 读取栈顶（不出栈） |
| `size()` | 元素个数 |
| `empty()` | 是否为空，返回 `Boolean` |
| `clear()` | 清空 |

> **示例**：
```tanex script
* pile = container.stack{};
pile.push(1);
pile.push(2);
std.print_line(pile.pop(), false);    # => 2 #;
std.print_line(pile.top(), false);    # => 1 #;
std.print_line(pile.empty());
```

---

#### `queue` — 队列（先进先出）

> **构造**：`queue{}`
> **方法**：

| 方法 | 说明 |
|------|------|
| `enqueue(value)` | 入队 |
| `dequeue()` | 出队并返回（空队列返回 `none`） |
| `front()` | 读取队首 |
| `size()` | 元素个数 |
| `empty()` | 是否为空 |
| `clear()` | 清空 |

> **说明**：内部用 `head` 下标 + 定期压缩，避免每次出队都搬移整个数组
> **示例**：
```tanex script
* line = container.queue{};
line.enqueue("a");
line.enqueue("b");
std.print_line(line.dequeue());       # => a #;
std.print_line(line.front());         # => b #;
```

---

#### `double_ended_queue` — 双端队列

> **构造**：`double_ended_queue{}`
> **方法**：`push_back(value)`、`push_front(value)`、`pop_back()`、`pop_front()`、`size()`、`empty()`
> **示例**：
```tanex script
* deck = container.double_ended_queue{};
deck.push_back(1);
deck.push_front(0);
std.print_line(deck.pop_front(), false);   # => 0 #;
std.print_line(deck.pop_back(), false);    # => 1 #;
```

---

### 堆与优先队列

#### `binary_heap` — 二叉堆（最小堆）

> **构造**：`binary_heap{}`
> **方法**：`push(value)`、`peek()`（读堆顶最小值）、`pop()`（弹出堆顶）、`size()`、`empty()`
> **内部**：`_sift_up` / `_sift_down` 维护堆序，数组下标 `2i+1` / `2i+2`
> **示例**：
```tanex script
* heap = container.binary_heap{};
heap.push(5);
heap.push(3);
heap.push(8);
std.print_line(heap.peek(), false);   # => 3 #;
std.print_line(heap.pop(), false);    # => 3 #;
```

---

#### `priority_queue` — 优先队列

> **构造**：`priority_queue{}`
> **方法**：`enqueue(value, priority)`（`priority` 越小越先出）、`dequeue()`、`size()`、`empty()`
> **说明**：元素以 `[priority, value]` 形式存放，内部是小顶堆
> **示例**：
```tanex script
* tasks = container.priority_queue{};
tasks.enqueue("低优先", 5);
tasks.enqueue("高优先", 1);
std.print_line(tasks.dequeue());      # => 高优先 #;
```

---

### 集合与树

#### `hash_set` — 集合

> **构造**：`hash_set{}`
> **方法**：`add(value)`、`contains(value)`（返回 `Boolean`）、`remove(value)`、`size()`、`empty()`
> **说明**：内部为线性查重（下标扫描），大量元素时查询为 O(n)
> **示例**：
```tanex script
* seen = container.hash_set{};
seen.add("x");
std.print_line(seen.contains("x"));   # => true #;
std.print_line(seen.size(), false);
```

---

#### `bst_node` / `binary_search_tree` — 二叉搜索树

> **`bst_node` 构造**：`bst_node{value}`；成员 `value`、`left`、`right`
> **`binary_search_tree` 构造**：`binary_search_tree{}`
> **方法**：

| 方法 | 说明 |
|------|------|
| `insert(value)` | 插入（重复值忽略） |
| `contains(value)` | 查找，返回 `Integer`：`1` 命中 / `0` 未命中 |
| `to_list()` | 中序遍历结果（升序列表） |
| `size()` | 节点数 |

> **注意**：`contains` 返回 `1` / `0` 而非 `Boolean`，判断时用 `t.contains(v) == 1`
> **示例**：
```tanex script
* tree = container.binary_search_tree{};
tree.insert(5);
tree.insert(3);
tree.insert(8);
std.print_line(tree.contains(3) == 1);
* ordered = tree.to_list();
std.print_line(ordered.size, false);   # => 3 #;
```

---

#### `disjoint_set` — 并查集

> **构造**：`disjoint_set{}`
> **方法**：

| 方法 | 说明 |
|------|------|
| `add(value)` | 加入一个新元素，各自成集合 |
| `find(value)` | 返回代表元 |
| `union(a, b)` | 合并两个元素所在集合 |
| `connected(a, b)` | 是否同集合，返回 `Integer`：`1` / `0` |
| `component_count()` | 当前集合个数 |

> **说明**：路径压缩 + 按秩合并
> **示例**：
```tanex script
* groups = container.disjoint_set{};
groups.add("a");
groups.add("b");
groups.union("a", "b");
std.print_line(groups.connected("a", "b") == 1);
std.print_line(groups.component_count(), false);   # => 1 #;
```

---

### 字符串容器

#### `trie` — 前缀树

> **构造**：`trie{}`
> **方法**：

| 方法 | 说明 |
|------|------|
| `insert(word)` | 插入单词 |
| `search(word)` | 是否完整存在，返回 `Integer`：`1` / `0` |
| `starts_with(prefix)` | 是否有以该前缀开头的单词，返回 `Integer`：`1` / `0` |

> **实现说明**：字符以「基 128 编码」的整数存进 `list`，用线性查找定位子节点（不依赖 `dictionary` 的字符串键）
> **示例**：
```tanex script
* words = container.trie{};
words.insert("cat");
std.print_line(words.search("cat") == 1);
std.print_line(words.starts_with("ca") == 1);
```

---

#### `bloom_filter` — 布隆过滤器

> **构造**：`bloom_filter{位宽}`，`位宽` 默认 `64`
> **方法**：`add(word)`、`contains(word)`（返回 `Boolean`，存在假阳性、不存在假阴性）
> **内部**：三处位 `hash_a`、`hash_b`、`(hash_a + hash_b) % bit_size`，由 `_hash_a` / `_hash_b` 计算，位置记录在 `bits` 整数列表中
> **示例**：
```tanex script
* filter = container.bloom_filter{128};
filter.add("hello");
std.print_line(filter.contains("hello"));   # => true #;
```

---

## 返回值一致性说明

`contains` / `search` / `starts_with` / `connected` 这类判定函数目前存在两种返回形态：

| 形态 | 出现位置 |
|------|----------|
| `Boolean`（`true` / `false`） | `stack.empty`、`queue.empty`、`hash_set.contains`、`bloom_filter.contains` |
| `Integer`（`1` / `0`） | `binary_search_tree.contains`、`disjoint_set.connected`、`trie.search`、`trie.starts_with` |

原因是这些函数用「结果变量 + 循环后统一 return」的写法（`$$` 循环体内直接 `return` 不会返回外层函数）。书写判断时按上表选择 `== 1` 或直接用作条件；后续若统一为 `Boolean` 会在版本历史中标注。

---

## 内部辅助(以下划线 `_` 前缀)

| 函数 | 用途 |
|------|------|
| `_linked_list_get_node` | 按序号递归定位链表节点 |
| `_bst_inorder` | 二叉搜索树中序遍历（供 `to_list` 使用） |
| `_container_encode` | 字符串转基 128 整数（供 `trie` / `bloom_filter` 使用） |
| `_container_contains_int` | 在整数列表中线性查找（同上） |

---

## 版本历史

| 版本 | 变更 |
|------|------|
| 1.8.0 | 原引导库链表实现迁入本模块，改名 `linked_list` / `linked_list_node` |
| 1.8.1 | 补 11 个容器（`stack` / `queue` / `double_ended_queue` / `binary_heap` / `priority_queue` / `hash_set` / `bst_node` / `binary_search_tree` / `disjoint_set` / `trie` / `bloom_filter`），导出 2 → 13 |
