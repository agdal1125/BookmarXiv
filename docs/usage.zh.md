# 按场景使用

[한국어](usage.md) · [English](usage.en.md) · [日本語](usage.ja.md) · [简体中文](usage.zh.md)

[README](../README.zh.md) · [使用手册](guide.zh.md) · [供智能体使用的安装步骤（仅韩语）](../SETUP.md)

这里只简要整理常用操作。如果尚未安装，请先[选择收集方法](../README.zh.md#collect)。

| 想做的事 | 方法 |
| --- | --- |
| **收集** · [交给 Grok Bot](#grokbot) | 在 Grok Bot 中连接 X 插件，请它整理。 |
| **收集** · [用 X API 自动收集](#auto) | 用 `bmxv --lang zh auto connect` 连接一次。 |
| **收集** · [粘贴一篇帖子](#add) | 把链接和正文交给 AI，请它保存。 |
| **收集** · [批量整理多篇帖子](#batch) | 汇总成文件，用 `bmxv sync` 审阅。 |
| **收集** · [按自己的标准筛选](#rules) | `bmxv rules --set` |
| **取用** · [在工作中获得推荐](#work) | `bmxv --lang zh skill install` 运行一次，之后照常工作。 |
| **取用** · [查找已保存的技巧](#browse) | `bmxv topics` → `bmxv show 主题ID` |
| **取用** · [记录试用结果](#decide) | `bmxv decide pass 技巧ID` 或 `fail` |

> 本文中标有**终端**的命令请在终端应用中输入，标有**发给 AI** 的文字请粘贴到帮你安装的那个 AI 对话中。如果找不到 `bmxv` 命令，请运行 `uv tool update-shell` 并重新打开终端。
>
> `bmxv` 默认以韩语输出。想看中文，请在 `bmxv` 后面加上 `--lang zh`（例如 `bmxv --lang zh topics`），或先在终端中运行 `export BMXV_LANG=zh`，之后在这个终端窗口中就会一直使用中文。

## 收集

无论用哪种方法，都会存入同一个私有归档库 `BookmarXiv-archive`。各方法需要准备的内容请看 [README](../README.zh.md#collect)。

<a name="grokbot"></a>

### 交给 Grok Bot

需要包含 Grok Bot 的 X 订阅，还可能需要 X API 额度。首次使用时，请粘贴 [Grok Bot 指南（仅韩语）](grokbot.md)中的设置提示词，让它完成安装并试审 5 条。可以把韩语原文直接交给 Grok Bot，也可以要求它用中文回复。之后在同一个对话中这样继续即可。

**发给 Grok Bot**

```text
用同样的方法再审阅 5 条新书签，并保存到我的归档库。
不要改动书签，也不要在 X 上发帖。
请告诉我保存、排除和暂缓的帖子数量，然后停下。
```

每天自动整理的例行任务提示词也在 [Grok Bot 指南（仅韩语）](grokbot.md)中。当前版本的完整流程尚未在 Grok Bot 中测试。

<a name="auto"></a>

### 用 X API 自动收集

这是不用 Grok Bot 的方法。连接一次后，GitHub 每 6 小时读取新书签，由 Claude 审阅并保存。需要 X 开发者应用和 API 额度，以及 Claude 订阅或 API 密钥。v0.4.0 安装包中没有此功能，需要[安装开发版](../README.zh.md#x-api)，并且尚未用真实账号测试。

**终端**

```sh
bmxv --lang zh auto connect
```

要停止，请运行 `bmxv auto off`；要重新开启，请运行 `bmxv auto on`。[详细说明（仅韩语）](auto.md)

<a name="add"></a>

### 粘贴一篇帖子

这种方法不需要 X API，由你自己复制链接和正文交给 AI。

**发给 AI**

```text
把这篇帖子保存到归档库。

帖子链接 =
帖子正文 =
```

请先[安装技能](#work)，AI 才能明白这句话。保存后，它会告诉你留下了哪些技巧、排除了哪些内容。如果把同一篇帖子再次发到对话框，它会重新审阅并消耗 AI 用量。只有用 `bmxv sync` 审阅时才会跳过已审阅的帖子。如果不使用技能，请在第一行写上 `请阅读 github.com/agdal1125/BookmarXiv 的 SETUP.md，并把这篇帖子添加到我的归档库。`，同时提供你的 X 用户名。SETUP.md 只有韩语版，可以直接让 AI 阅读。

<a name="batch"></a>

### 批量整理多篇帖子

如果帖子较多，请汇总成一个文件，每次审阅 5 篇。收集帖子的方法请参阅[如何制作文件](guide.zh.md#import)。如需自动抓取 X 页面内容，即使是自己的账号，也须事先获得 X 的书面许可。使用官方 API 的[自动收集](#auto)是另一种方式。

**发给 AI**

```text
请在终端中运行 bmxv --lang zh curator，阅读审阅方法，
然后每次审阅这个文件中的 5 篇帖子，并保存到我的归档库。
文件位置 =
每完成 5 篇，请告诉我保存、排除和暂缓的帖子数量，然后停下。
```

在终端中运行 `bmxv sync --status` 可以查看进度。`in_progress` 表示还有帖子待处理，`partial` 表示存在错误或暂缓的帖子。如需按固定间隔重复运行，请参阅[定期更新](guide.zh.md#sync)。

<a name="rules"></a>

### 按自己的标准筛选

写下保留和排除帖子的标准后，下次审阅就会开始应用。

**终端**

```sh
bmxv rules --set
```

输入标准后，在新的一行只输入一个英文句点（`.`），然后按 Enter。可以这样写。

> 保留可以直接照做的步骤和提示词原文。去掉发布宣传和没有依据的性能数据。

用 `bmxv rules` 查看，用 `bmxv rules --clear` 清除。`--set` 会整体替换现有标准。修改或清除标准后，下次运行 `bmxv sync` 时会从头重新审阅你提供的书签，因此 AI 用量可能增加。已经保存的技巧即使不符合新标准，也不会自动删除。

## 取用

用哪个 AI 收集都没关系。以下方法以 Claude Code 和 Codex 为准，其他支持 MCP 的应用可以[自行注册](guide.zh.md#clients)。

<a name="work"></a>

### 在工作中获得推荐

只需在终端运行一次。需要 v0.4.0 或更高版本、已创建的归档库，以及 Claude Code 或 Codex。如果使用的是旧版本，请先[更新](guide.zh.md#start)。

**终端**

```sh
bmxv --lang zh skill install
```

之后照常打开 `claude` 或 `codex` 交代任务即可。BookmarXiv 会指示已连接的 AI：如果有技巧能改进你的请求，就展示来源和推荐提示词，并等你在**接受、修改、使用原文**中做出选择。如果没有相关技巧，或请求中已经包含这些内容，就直接开始工作；对于简单的提问，则在回答中附上来源和状态。

- 技能是告诉 AI 如何使用归档库的说明。是否使用由 AI 判断，因此有时会被跳过。这时请对它说“也查一下我保存的技巧”。
- 只为一个应用安装时，加上 `--app claude` 或 `--app codex`。要移除，请运行 `bmxv skill remove`。
- 不使用技能、只连接本次对话时，请用 `bmxv --lang zh claude` 或 `bmxv --lang zh codex` 启动。
- 没有归档库也可以用 `bmxv --lang zh claude --demo` 连接虚构技巧试用。此时不会连接你自己的归档库。
- 在已登录的 Claude Code 和 Codex 的真实对话中，技能能否自动启用尚未测试。

<a name="browse"></a>

### 查找已保存的技巧

最简单的方法是在 GitHub 上打开私有仓库 `BookmarXiv-archive` 中的 `BookmarXiv.md`。在终端中，请先查看主题列表，再选择一个主题。

**终端**

```sh
bmxv topics
bmxv --lang zh show interview-notes
```

请把 `interview-notes` 换成列表中的主题 ID。输出如下。

```text
# interview-notes

- **未测试** (核查于 2026-12-28): Record each customer quote verbatim with its speaker and source. …
  - 技巧 ID: `trace-quotes`
  - 来源: <https://example.invalid/bookmark/3>
```

示例中的英文意思是“逐字记录每条客户原话，并注明发言人和来源”。已保存技巧的原文不会自动翻译。

技巧前面的标记表示它的可信程度。

| 标记 | 含义 |
| --- | --- |
| **已验证** | 负责审阅的 AI 在独立的公开资料中找到了依据。`bmxv` 只检查依据链接的格式，因此这既不保证属实，也不代表做过实际测试。重要内容请打开链接确认。 |
| **未测试** | 方法具体，但尚未测试。 |
| **已测试** | 你试用后，记录为成功。 |

资料说法不一致的技巧不会进入推荐，只会显示在 `bmxv review` 中。

<a name="decide"></a>

### 记录试用结果

请先用 `bmxv review` 查看未测试或存在分歧的技巧。每条技巧的第一行按`主题 / 状态 / 技巧ID`的顺序显示。存在分歧的技巧会在状态的位置显示冲突名称，请比较名称相同的技巧。

**终端**

| 情况 | 命令 |
| --- | --- |
| **未测试**的技巧试用后有效 | `bmxv decide pass 技巧ID` |
| 试用后无效 | `bmxv decide fail 技巧ID` |
| 从存在分歧的技巧中选择一条 | `bmxv decide choose 技巧ID` |
| 不需要这个主题 | `bmxv decide remove-topic 主题ID` |

`fail` 会移除该技巧，`choose` 会移除未选中的技巧，`remove-topic` 会移除该主题下的所有技巧，并阻止它们再次加入。不过，即使用了 `fail`，表述不同的类似技巧仍可能重新加入。**这三种操作都没有撤销命令**，请核对 ID 后再运行。

<a name="next"></a>

## 下一版本将加入的功能

以下功能和 [X API 自动收集](#auto)不在 v0.4.0 安装包中。从下一版本起可直接使用，想提前试用请[安装开发版](../README.zh.md#x-api)。

- **收集与筛选** · `bmxv clip` 把复制的帖子汇总到文件，`bmxv triage` 在交给 AI 之前把看起来更实用的帖子排到前面。这是根据词语推测的顺序，不是事实核查。
- **搜索归档库** · 用 `bmxv find` 搜索技巧，用 `bmxv stats` 查看概况。

## 遇到问题时

- **看不到技巧** · 先用 `bmxv sync --status` 确认是否已保存，再查看[故障排查](guide.zh.md#help)。
- **哪些内容保存在哪里？** · 请参阅[归档库与个人信息](guide.zh.md#faq)。
- **需要付费吗？** · BookmarXiv 免费。审阅会消耗所用 AI 的用量，自动收集还会消耗 X API 额度。Grok Bot 需要订阅，也可能消耗额度。[估算费用](guide.zh.md#cost)
- **想在其他电脑上使用** · 在新电脑上安装 `bmxv` 和 GitHub CLI（`gh`），登录同一个 GitHub 账号，然后运行 `bmxv topics`。
