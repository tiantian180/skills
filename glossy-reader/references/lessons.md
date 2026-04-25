# 踩坑经验

在开发 deep-read 过程中积累的经验教训。后续每次使用此 skill 时如果遇到新的坑，也应追加到这里。

---

## JS 模板字符串反引号嵌套（P0 级）

**问题**：原始 markdown 中的代码标记 `` `yabai` `` 被原样带入 JS 模板字符串，导致反引号嵌套，JS 语法错误，整个 data-sections.js 加载失败，页面空白。

**修复**：在生成 `en_html` / `zh_html` 之前，必须把所有 markdown 行内代码 `` `xxx` `` 转换为 `<code>xxx</code>`。

**自检**：每次生成数据文件后，必须运行：
```bash
node -e "global.window={}; require('./data.js'); require('./data-sections.js'); require('./data-explanations.js'); console.log('OK sections:', window.ARTICLE_DATA.sections.length)"
```

## Python 脚本占位符残留（P0 级）

**问题**：用 Python 正则批量替换时，先用 `__P0__` 等占位符保护 HTML 标签，处理完后还原——但由于正则匹配逻辑缺陷，部分占位符没有被还原，直接出现在页面上。

**教训**：
1. 占位符要用足够独特的字符串（如包含 NUL 字符 `\x01`）
2. 每次变换后必须 `grep -c "__P" file.js` 确认残留为 0
3. 最稳的做法：用 `original.md` 作为权威源，按 URL 反查原始 link text 还原

## 中文全角标点转换

**规则**：中文译文里的 `,.:;?!` 等半角标点，在相邻字符有中文时转为全角 `，。：；？！`。

**注意不要误转**：
- URL 里的 `.`（如 `cua.ai`）
- 版本号里的 `.`（如 `v0.1`）
- 英文缩写里的 `.`（如 `e.g.`）
- `<code>` 标签内的任何内容
- HTML 属性值内的任何内容

**方法**：用 lookbehind/lookahead 的正则——只在标点前后是 `[\u4e00-\u9fff]` 中文字符时才转换。

## 内联 style 优先级覆盖 CSS class

**场景**：大白话面板拖拽调宽后写了 `panel.style.width = 'Xpx'`，关闭面板时 CSS 的 `width: 0` 被内联 style 覆盖，面板关不掉。

**修复**：在 `setExplainOpen(false)` 中先 `panel.style.width = ''` 清除内联 width。

## 布局偏移问题

**核心教训**：任何"打开面板→正文移动"的设计都会被用户否决。

**最终方案**：
- 正文始终单栏居中（`max-width + margin: 0 auto`），不参与 flex 布局
- 所有面板（大白话栏、对照气泡）都用 `position: fixed`，浮在正文两侧 margin 空间上
- 打开/关闭面板时正文**零偏移**
- "1:2:1 三栏"只是 margin 留白的逻辑概念，不是真实的三个 DOM 容器

## 图片 lightbox 缓存

- 关闭 lightbox 时**不要清空 `img.src`**（`src = ''` 会释放位图缓存）
- 用 `Map<src, HTMLImageElement>` 预加载并永久持有引用
- 页面加载完后立即 `new Image(); img.src = url` 预缓存所有文章图片

## 浏览器缓存 vs 文件更新

- 给 `<script>` 标签带 `?v=N` 版本戳
- 每次更新数据文件后递增版本号
- 告知用户 Cmd+Shift+R 强制刷新

## 模板 source/target vs en/zh 命名不一致（P1 级，已修复）

**问题**：模板中段落初始化使用 `'source'`/`'target'` 作为语言标识（`div.dataset.lang = 'source'`、`body.className = 'para-body source'`、toolbar `data-lang="source"`），但 CSS 英文字体规则写的是 `.para-body.en`，切换逻辑判断的也是 `=== 'en'` / `=== 'zh'`。

**表现**：页面初始加载时英文段落没有衬线字体（CSS `.para-body.source` 不存在），必须先点一次语言切换按钮才能触发 `applyParaLang` 将类设为 `para-body en`，字体才正确。之后切换才正常。

**修复**：将模板中所有 6 处 `'source'`/`'target'` 统一为 `'en'`/`'zh'`：
1. toolbar `data-lang="source"` → `"en"`，`data-lang="target"` → `"zh"`
2. `div.dataset.lang = 'source'` → `'en'`
3. `body.className = 'para-body source'` → `'para-body en'`
4. 两处 rail 按钮文案判断 `=== 'source'` → `=== 'en'`
5. parallel translation 标签判断 `=== 'target'` → `=== 'zh'`
