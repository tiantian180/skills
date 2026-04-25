---
name: glossy-reader
description: "Glossy Reader — Turn any article into an interactive annotated reading page: click-to-reveal term glossary bubbles, paragraph-level source/translation toggle with side-by-side comparison, plain-language explainer sidebar, image lightbox, day/night theme. Supports any language pair or source-only mode. Triggers: 精读, glossy reader, glossy read, annotated reader, 文章精读, 阅读辅助, 读文章, 学习文章, read article, interactive reader, annotated reading"
version: "1.0.0"
---

# Glossy Reader · 文章精读阅读器

把任意文章转成**交互式精读 HTML 页面**，让读者在阅读原文的同时获得即时的术语解释、译文对照和大白话解读——而这些附加功能**绝不干扰原文阅读体验**。

## 核心原则

> **原文阅读体验 > 一切附加功能。**
> 附加功能要"存在感低、不打扰、按需展开"。
> 用户可以完全不使用任何附加功能，只阅读原文，这种路径必须保持专注。

1. **绝对还原原文**：章节标题、段落顺序、图片、视频、代码块、分隔线——全部按原文原位呈现，不自创标题、不重新分段、不丢失媒体资源。
2. **零布局偏移**：打开/关闭任何面板或气泡时，正文**不移动哪怕一像素**。所有附加 UI 都是浮动层（fixed/absolute），不占文档流。
3. **术语解释用灰色虚线下划线 + 点击触发**，不用 hover（减少噪音）。点击气泡外区域即自动关闭。
4. **链接不自动跳转**：点击链接先弹气泡展示目标 URL，用户在气泡内再点才真正打开。若链接文字同时是术语，气泡里"解释 + 分隔线 + 跳转链接"合一。
5. **大白话栏是 fixed 浮层**，不影响正文；可拖拽边缘调节宽度。
6. **对照气泡是 fixed 浮层**，浮在正文左侧 margin 空间；可拖拽移动；支持多个气泡同时共存。
7. **图片点击放大**（lightbox），关闭后不重新加载（内存缓存）。
8. **日/夜主题切换**，保存到 localStorage。

## 工作流

当用户提供一篇文章（URL / 文件路径 / 粘贴文本）并要求精读时：

### Phase 1：获取原文 & 媒体清单
1. 如果是 URL → `curl` 下载 raw 文本保存为 `original.md`（优先 raw 链接，如 `raw.githubusercontent.com`）
2. 如果 curl 失败或是渲染页 → `web_fetch` 抓取
3. 如果是本地文件 → 直接读取
4. **校验**：确保拿到的是完整原文（非摘要），包含所有章节
5. **⚠️ 媒体清单（必须）**：扫描原文，列出所有图片和视频，记录数量和位置。具体做法：
   - 统计 `![](url)` 图片标记数量和每张图的 alt 文本
   - 统计 `<video>`、`<iframe>`、YouTube/Bilibili 嵌入等视频标记
   - 将统计结果作为 **Phase 4 的验收标准**——生成的 data-sections.js 中 `type: "image"` 和 `type: "video"` 段落数量必须与此一致

### Phase 2：分析 & 搜索资料
1. 通读全文，识别所有**专有名词、缩写、API 名、框架名、新概念、品牌名**
2. 对不确定的术语**调用 web_search 查证**，确保解释准确
3. 对品牌/自造词（如项目名）给出**推测性解释**（明确说"根据上下文推测"）

### Phase 3：询问用户偏好
需要确认的信息（如果用户没提前说明）：
- **译文语言**：是否需要译文？目标语言是什么？（默认：原文非中文则译为中文；原文是中文则译为英文）
- **UI 语言**：界面文案用什么语言？（默认：跟译文语言一致，无译文则跟原文语言一致）
- **是否需要大白话解释？**（默认：需要，用 UI 语言撰写）

### Phase 4：生成数据文件
按照 `references/data-spec.md` 中的规范生成三个 JS 数据文件：
- `data.js` — meta + glossary + ui 文案
- `data-sections.js` — 原文/译文段落
- `data-explanations.js` — 大白话解释

**关键约束**：
- JS 模板字符串（反引号）内**禁止嵌套反引号**！原文中的 markdown code（`` `xxx` ``）必须转为 `<code>xxx</code>`
- 中文译文必须使用**全角标点**（，。：；？！""）
- **⚠️ 媒体完整性**：原文中每一张图片必须对应一个 `type: "image"` 段落，每一个视频必须对应一个 `type: "video"` 段落，**插入位置必须与原文一致**。禁止遗漏任何媒体资源。
- 每次生成后**必须运行验证脚本**（语法 + 媒体计数）：
```bash
node -e "
  global.window={};
  require('./data.js');
  require('./data-sections.js');
  require('./data-explanations.js');
  let imgs=0, vids=0, codes=0;
  window.ARTICLE_DATA.sections.forEach(s=>s.paragraphs.forEach(p=>{
    if(p.type==='image') imgs++;
    if(p.type==='video') vids++;
    if(p.type==='code') codes++;
  }));
  console.log('OK sections:', window.ARTICLE_DATA.sections.length,
    'images:', imgs, 'videos:', vids, 'code-blocks:', codes,
    'explanations:', window.ARTICLE_DATA.explanations.length,
    'glossary:', Object.keys(window.ARTICLE_DATA.glossary).length);
"
```
- **将输出的 images/videos 数量与 Phase 1 媒体清单核对**——如果不一致，必须修复后才能继续

### Phase 5：组装 HTML
1. 把 `assets/template.html` 复制到输出目录
2. 确保三个数据文件的 `<script>` 引用路径正确，带 `?v=` 版本戳
3. 用 `python3 -m http.server` 或类似方式启动本地预览
4. 用 `preview_url` 展示给用户

### Phase 6：交付
1. 用 `deliver_attachments` 交付 HTML + 数据文件
2. 记录本次经验到工作记忆

## 文件结构

```
deep-read/
├── SKILL.md              ← 本文件
├── assets/
│   └── template.html     ← 可复用 HTML 模板（CSS+JS，零硬编码文案）
└── references/
    ├── data-spec.md      ← 数据文件结构规范
    └── lessons.md        ← 踩坑经验
```

## 多语言支持

| 场景 | source_lang | target_lang | ui_lang |
|------|-------------|-------------|---------|
| 英文文章，中文读者 | en | zh | zh |
| 中文文章，英文读者 | zh | en | en |
| 日文文章，中文读者 | ja | zh | zh |
| 中文文章，纯精读（无译文） | zh | null | zh |
| 英文文章，纯精读（无译文） | en | null | en |

当 `target_lang` 为 null 时：
- 段落左侧不显示语言切换按钮和对照按钮
- 顶部工具栏不显示"原文/译文"切换
- 只保留术语气泡 + 大白话侧栏
