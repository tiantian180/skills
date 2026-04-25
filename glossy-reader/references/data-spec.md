# 数据文件结构规范

本文档定义了 deep-read 精读页面的三个数据文件的格式。HTML 模板通过 `window.ARTICLE_DATA` 全局对象读取所有数据。

## 1. `data.js` — 元信息 + 术语词典 + UI 文案

```js
window.ARTICLE_DATA = {
  meta: {
    title_source: "原文标题",           // 必填
    title_target: "译文标题",           // 可选（无译文时为 null）
    author: "作者名",
    date: "YYYY-MM-DD",
    source: "原文 URL",
    cover: "封面图 URL（可选）",
    source_lang: "en",                  // ISO 639-1
    target_lang: "zh",                  // ISO 639-1 或 null
  },

  intro: {
    summary: "一句话摘要（HTML）",
    background: "背景介绍（HTML）",
    read_time: "约 X 分钟",
    level: "进阶 / 入门 / 高级",
    tags: ["标签1", "标签2"]
  },

  // UI 文案（根据 ui_lang 生成，所有界面文字从这里读取）
  ui: {
    toolbar_title: "文章短标题 — 精读版",
    btn_source: "原文",                 // 工具栏语言切换按钮
    btn_target: "译文",                 // 无译文时此字段不生成
    btn_explain: "💬 大白话",           // 大白话栏按钮
    btn_theme_dark: "🌙",
    btn_theme_light: "☀️",
    hero_summary_label: "一句话摘要",
    hero_bg_label: "背景介绍",
    hero_expand_hint: "点击展开",
    explain_title: "💬 大白话解释",
    explain_empty_icon: "💬",
    explain_empty_line1: "点击正文右侧的 💬 图标",
    explain_empty_line2: "这里会显示对应的大白话解释",
    term_label_meaning: "含义",
    term_label_context: "本文语境",
    link_label: "🔗 原文链接",
    link_hint: "点击以上链接跳转",
    lightbox_close: "×",
    rail_lang_to_target: "中",          // 切换到译文的按钮文案
    rail_lang_to_source: "EN",          // 切换到原文的按钮文案
    rail_parallel: "⇆",                // 对照按钮
    parallel_label_target: "中文对照",  // 对照气泡标题（当正文是原文时）
    parallel_label_source: "英文原文",  // 对照气泡标题（当正文是译文时）
    footer_source_label: "原文",
    footer_note: "精读版 · 术语注释与大白话讲解由 AI 协助整理，仅供学习参考"
  },

  // 术语词典
  glossary: {
    "TermName": {
      full: "全称（英文或原文）",
      translate: "翻译名",
      meaning: "通用含义（1-2 句话）",
      context: "本文中的具体含义/作用（1-2 句话）"
    }
    // ... 所有术语
  }
};
```

### 重要约束

- **glossary 的 key** 必须跟 HTML 里 `<span data-term="KEY">` 的值完全一致（大小写敏感）
- `meaning` 和 `context` 可以包含 HTML（如 `<code>`），但不要包含反引号
- 推测性的解释要明确说"根据上下文推测"

## 2. `data-sections.js` — 原文/译文段落

```js
window.ARTICLE_DATA.sections = [
  {
    id: "section-id",
    title_en: "原文章节标题 | null（无标题的开头部分）",
    paragraphs: [
      // 普通段落
      {
        id: "p1",
        en_html: "原文 HTML（含 <span data-term> 标记）",
        zh_html: "译文 HTML（含 <span data-term> 标记）"  // 无译文时不生成此字段
      },
      // 图片
      {
        id: "img-xxx",
        type: "image",
        src: "图片 URL",
        alt_en: "原文 alt",
        alt_zh: "译文 alt"   // 可选
      },
      // 视频
      {
        id: "vid-xxx",
        type: "video",
        src: "视频 URL"
      },
      // 代码块
      {
        id: "code-xxx",
        type: "code",
        lang: "bash",       // 可选
        code: "代码文本"
      },
      // 分隔线
      {
        id: "hr-xxx",
        type: "hr"
      },
      // TL;DR / 特殊列表
      {
        id: "p-tldr",
        type: "tldr",
        en_html: "<p><strong>TL;DR:</strong></p><ul>...</ul>",
        zh_html: "..."      // 可选
      }
    ]
  }
  // ... 更多章节
];
```

### 关键字段命名约定

- `en_html` / `zh_html` 只是示意名——**实际字段名应该用 `source_html` 和 `target_html`**
- 但为了兼容当前模板（基于第一次试点），**暂时保持 `en_html` / `zh_html`**
- 未来升级时可以改为通用命名

### 严禁事项

- **JS 模板字符串（反引号 `` ` ``）内绝对禁止嵌套反引号**！Markdown code 标记 `` `xxx` `` 必须转为 `<code>xxx</code>`
- 每次生成后必须用 Node 验证：`node -e "global.window={}; require('./data.js'); ..."`

### ⚠️ 媒体资源完整性（P0 级）

**原文中的每一张图片和每一个视频都必须转为对应的段落对象，插入到与原文相同的位置。**

遗漏媒体资源是最常见的 agent 错误。生成 sections 时，务必按以下流程处理原文中的每个元素：

| 原文元素 | 处理方式 |
|---------|---------|
| `![alt](url)` | → `{ id: "img-N", type: "image", src: url, alt_en: alt, alt_zh: "中文翻译" }` |
| `<video src="url">` | → `{ id: "vid-N", type: "video", src: url }` |
| `<iframe>` (YouTube 等) | → `{ id: "vid-N", type: "video", src: 提取的嵌入 URL }` |
| ` ``` code ``` ` | → `{ id: "code-N", type: "code", lang: "...", code: "..." }` |
| `---` | → `{ id: "hr-N", type: "hr" }` |
| 普通文本段落 | → `{ id: "pN", en_html: "...", zh_html: "..." }` |

**验收标准**：生成完成后，`type: "image"` 的数量必须等于原文中 `![]()` 的数量；`type: "video"` 的数量必须等于原文中视频标记的数量。不一致则必须修复。

## 3. `data-explanations.js` — 大白话解释

```js
window.ARTICLE_DATA.explanations = [
  {
    id: "ex-1",
    after_id: "p4",                     // 这个解释"锚定"在哪个段落 id 后面
    range: ["p1", "p6"],                // 这个解释覆盖的原文段落范围（闭区间）
    title: "解释标题（简短的问题形式最佳）",
    body: "<p>详尽的大白话解释（HTML）</p>"
  }
  // ... 更多解释
];
```

### 大白话撰写原则

- **面向零基础读者**：用比喻、日常例子、递进式讲解
- **详尽而不啰嗦**：一般 3-6 段，150-400 字
- **灵活分块**：一个解释可以覆盖多个原文段落（用 `range` 表示），也可以只讲一个段落
- **不是每个段落都需要解释**——只在确实有理解难度的地方加
