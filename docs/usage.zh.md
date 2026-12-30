# 按场景使用

[한국어](usage.md) · [English](usage.en.md) · [日本語](usage.ja.md) · [简体中文](usage.zh.md)

[README](../README.zh.md) · [使用手册](guide.zh.md) · [供智能体使用的安装步骤（仅韩语）](../SETUP.md)

这里只简要整理常用操作。如果尚未安装，请先[让 AI 帮你安装](../README.zh.md#start)。

| 想做的事 | 方法 |
| --- | --- |
| [添加新帖子](#add) | 把链接和正文交给 AI，请它审阅。 |
| [在工作中获得推荐](#work) | 用 `bmxv claude` 或 `bmxv codex` 打开对话。 |
| [查找已保存的技巧](#browse) | `bmxv topics` → `bmxv show 主题ID` |
| [按自己的标准筛选](#rules) | `bmxv rules --set` |
| [记录试用结果](#decide) | `bmxv decide pass 技巧ID` 或 `fail` |
| [批量整理多篇帖子](#batch) | 汇总成文件，用 `bmxv sync` 审阅。 |

> 本文中标有**终端**的命令请在终端应用中输入，标有**发给 AI** 的文字请粘贴到帮你安装的那个 AI 对话中。如果找不到 `bmxv` 命令，请运行 `uv tool update-shell` 并重新打开终端。
>
> `bmxv` 默认以韩语输出。想看中文，请在 `bmxv` 后面加上 `--lang zh`（例如 `bmxv --lang zh topics`），或先在终端中运行 `export BMXV_LANG=zh`，之后在这个终端窗口中就会一直使用中文。

<a name="add"></a>

## 添加新帖子

在 X 上收藏帖子后，内容不会自动同步进来。攒下一些有用的帖子后，请自行复制链接和正文交给 AI。

**发给 AI**

```text
请审阅这篇帖子，并添加到我的 BookmarXiv 归档库。
去掉广告，并告诉我保存、排除和暂缓的帖子数量。
不要访问 X。

我的 X 用户名 =
帖子链接 =
帖子正文 =
```

如果是新对话，AI 还不了解 BookmarXiv，请在最前面加上一行：`请阅读 github.com/agdal1125/BookmarXiv 的 SETUP.md。` SETUP.md 目前只有韩语版，可以请 AI 用中文说明。

<a name="work"></a>

## 在工作中获得推荐

需要事先安装 Claude Code 或 Codex。在终端中输入 `cd` 和一个空格，把要工作的文件夹拖到终端窗口里，然后按 Enter。接着运行下面两条命令中适合你的一条。

**终端**

```sh
bmxv claude
```

```sh
bmxv codex
```

然后照常交代任务即可。BookmarXiv 会指示已连接的 AI：如果有技巧能改进你的请求，就展示来源和推荐提示词，并等你在**接受、修改、使用原文**中做出选择。如果没有相关技巧，或请求中已经包含这些内容，就直接开始工作；对于简单的提问，则在回答中附上来源和状态。

- 直接运行 `claude` 或 `codex` 不会建立连接。如需始终保持连接，请[在应用中直接注册](guide.zh.md#clients)。
- 即使没有归档库，也可以用 `bmxv claude --demo` 连接虚构技巧试用。此时不会连接你自己的归档库。
- 如果没有出现推荐，请直接提出：“请从 BookmarXiv 的主题列表中查找适合这项任务的技巧。”

<a name="browse"></a>

## 查找已保存的技巧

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

<a name="rules"></a>

## 按自己的标准筛选

写下保留和排除帖子的标准后，下次审阅就会开始应用。

**终端**

```sh
bmxv rules --set
```

输入标准后，在新的一行只输入一个英文句点（`.`），然后按 Enter。可以这样写。

> 保留可以直接照做的步骤和提示词原文。去掉发布宣传和没有依据的性能数据。

用 `bmxv rules` 查看，用 `bmxv rules --clear` 清除。`--set` 会整体替换现有标准。修改或清除标准后，下次运行 `bmxv sync` 时会从头重新审阅你提供的书签，因此 AI 用量可能增加。已经保存的技巧即使不符合新标准，也不会自动删除。

<a name="decide"></a>

## 记录试用结果

请先用 `bmxv review` 查看未测试或存在分歧的技巧。每条技巧的第一行按`主题 / 状态 / 技巧ID`的顺序显示。存在分歧的技巧会在状态的位置显示冲突名称，请比较名称相同的技巧。

**终端**

| 情况 | 命令 |
| --- | --- |
| **未测试**的技巧试用后有效 | `bmxv decide pass 技巧ID` |
| 试用后无效 | `bmxv decide fail 技巧ID` |
| 从存在分歧的技巧中选择一条 | `bmxv decide choose 技巧ID` |
| 不需要这个主题 | `bmxv decide remove-topic 主题ID` |

`fail` 会移除该技巧，`choose` 会移除未选中的技巧，`remove-topic` 会移除该主题下的所有技巧，并阻止它们再次加入。不过，即使用了 `fail`，表述不同的类似技巧仍可能重新加入。**这三种操作都没有撤销命令**，请核对 ID 后再运行。

<a name="batch"></a>

## 批量整理多篇帖子

如果帖子较多，请汇总成一个文件，每次审阅 5 篇。收集帖子的方法请参阅[如何制作文件](guide.zh.md#import)。如需自动收集 X 内容，即使是自己的账号，也须事先获得 X 的书面许可。

**发给 AI**

```text
请在终端中运行 bmxv --lang zh curator，阅读审阅方法，
然后每次审阅这个文件中的 5 篇帖子，并保存到我的归档库。
文件位置 =
每完成 5 篇，请告诉我保存、排除和暂缓的帖子数量，然后停下。
```

在终端中运行 `bmxv sync --status` 可以查看进度。`in_progress` 表示还有帖子待处理，`partial` 表示存在错误或暂缓的帖子。如需按固定间隔重复运行，请参阅[定期更新](guide.zh.md#sync)。

## 遇到问题时

- **看不到技巧** · 先用 `bmxv sync --status` 确认是否已保存，再查看[故障排查](guide.zh.md#help)。
- **哪些内容保存在哪里？** · 请参阅[归档库与个人信息](guide.zh.md#faq)。
- **需要付费吗？** · BookmarXiv 免费，但审阅会消耗所用 AI 的用量。[估算费用](guide.zh.md#cost)
- **想在其他电脑上使用** · 在新电脑上安装 `bmxv` 和 GitHub CLI（`gh`），登录同一个 GitHub 账号，然后运行 `bmxv topics`。
