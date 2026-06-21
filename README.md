# 小说排版助手

小说排版助手是一个基于 `PySide6` 的桌面工具，用来整理 `TXT` / `EPUB` 小说文本。项目当前采用“先识别、再人工确认、最后整理导出”的保守流程，尽量避免误删正文内容。

它适合处理这类问题：

- 章节标题格式不统一
- 文本里混有网址、手机站域名、引流语等冗余内容
- 想用兼容 OpenAI 的接口辅助识别更隐蔽的广告、水印和平台提示
- 需要做基础清洗，如 HTML 实体、全角半角、汉字间多余空格
- 想检查章节编号是否断裂、章节长度是否异常、正文是否存在重复粘贴
- 想知道每条识别结果具体由哪条规则命中，并体检规则是否过宽或无效
- 想在导出前先按章节预览结果，并对原文逐行或整章微调

源文件不会被直接覆盖。所有处理都发生在内存中，最终通过“导出 TXT”生成新的文件。

## 当前工作流

1. 打开 `TXT` 或 `EPUB`（也可直接把文件拖入窗口）
2. 自动扫描章节标题和疑似冗余内容
3. 在“诊断”页查看章节结构、重复内容和规则体检结果，并按需跳转原文复核
4. 可选：在原文中多选样例，执行“AI生成规则”，把确认后的正则保存为章节标题规则、冗余内容规则或替换规则
5. 在识别结果中逐条确认、忽略、重置，或使用批量操作
6. 按需要启用文本清洗、章节标准化、简繁转换等选项
7. 执行整理
8. 在“整理结果”页按章节预览并导出新的 `TXT`

## 当前功能

### 1. 文件读取

- 支持读取 `TXT`
- `TXT` 会依次尝试以下编码：
  - `UTF-8`
  - `UTF-8-SIG`
  - `GB18030`
  - `GBK`
- 支持读取 `EPUB`
  - 解析 `OPF`、`spine` 和目录结构
  - 优先使用 EPUB 目录标题作为章节提示
  - 提取正文块级内容并转换为统一的纯文本扫描流程

### 2. 章节识别

- 基于规则识别章节标题
- 支持两类规则：
  - `regex`
  - `keyword`
- 当前默认规则覆盖了常见格式，例如：
  - `第12章 深渊`
  - `12. 深渊`
  - `序章 / 楔子 / 终章 / 后记 / 番外`
  - `Chapter 1 / Part 2`
- 仅对长度不超过 100 个字符的行尝试章节匹配，既能容纳带长副标题的标题，又能避免把整段正文误判为标题
- 会对重复章节标题追加警告标记
- 识别结果支持“仅重复标题”筛选

### 3. 冗余内容识别

- 基于规则识别疑似广告、水印和引流内容
- 支持两类规则：
  - `regex`
  - `keyword`
- 当前默认规则覆盖了常见噪声，例如：
  - `http://` / `https://`
  - `www.`
  - `m.xxx.xxx` 手机站域名
  - “手机用户请访问”“收藏本站”“最新网址”等引流语
- 可选“扫描后自动确认全部冗余”
- 可选“AI生成规则”
  - 使用兼容 OpenAI Chat Completions 的接口
  - 用户可以在原文预览中多选样例，或用“加入样例”跨章节累计样例
  - 原文预览支持右键菜单，可执行“整段编辑”“加入样例”“AI生成规则”“删除选中行”“清空样例”
  - 点击“AI生成规则”后会先展示即将发送的样例，并选择“章节标题规则”“冗余内容规则”或“替换规则”
  - 章节标题规则和冗余内容规则会根据样例篮、规则类型和少量上下文生成一条或多条正则
  - 替换规则会先把样例改成可编辑的“原文本 / 替换后”样例对，再让 AI 生成 `pattern` 和 `replacement`
  - 生成结果会先在本地编译并预览全文命中、样例覆盖和风险提示
  - 用户确认保存后，正则会加入对应规则列表，再通过本地规则重新扫描

### 4. 文本清洗与排版

- 基础清洗默认全部开启，集中在“标准清洗（推荐）”一个开关下，展开“高级”可单独控制下列每一项：
  - 不可见字符清理
    - 去除零宽空格、BOM、软连字等字符
  - 全角转半角 / `NFKC` 规范化
  - `HTML` 实体解码
    - 例如 `&amp;`、`&lt;`、`&nbsp;`
  - 删除相邻汉字之间多余空格
    - 章节标题行不受此项影响：标题里的空格用于分隔“第N章”与标题文字，会原样保留（如 `第一章 章节名` 不会被并成 `第一章章节名`）
  - 合并连续空行
  - 统一段首缩进为四个空格
- 按替换规则批量修正文案
  - 例如连字符转破折号、英文点转省略号
  - 支持正则替换和反向引用

### 5. 章节标题标准化

- 通过“章节标题”下拉框选择处理方式，各选项互斥：
  - `不处理`：保持原标题
  - `温和归一（中文数字→阿拉伯）`：将中文数字转换为阿拉伯数字，如 `第一章` -> `第1章`，不改写标题文字
  - `温和归一 + 重新编号`：在温和归一的基础上，按扫描顺序为 `第N章` 样式的标题重排编号
  - `强制统一「第N章 标题」`：将多种标题样式改写为统一格式
  - `强制统一 + 重新编号`：强制统一格式，并按扫描顺序重新编号
  - `强制前置「第X章」`：在每个章节标题前强行追加 `第X章 `，完整保留原标题文本
    - 适用于原标题格式过于特殊、无法被“强制统一”正常改写的情况，如 `闲话几句`、`楔子·初见` 等
    - 若标题已以 `第N章/节/卷/...` 开头，则跳过以避免重复前缀

### 6. 长段落处理与简繁转换

- 可选“拆分长段落”
  - 当段落足够长时，按句末标点拆分
  - 会尽量避免在引号包裹的对话中误切分
- 支持简繁转换
  - `简体 -> 繁体`
  - `繁体 -> 简体`

### 7. 诊断工作台

- 扫描完成后会在“诊断”页生成三类诊断结果：
  - 章节结构
  - 重复内容
  - 规则体检
- 章节结构诊断支持检查：
  - 疑似缺章
  - 章节编号倒退
  - 重复章节编号
  - 空章节
  - 异常短章 / 异常长章
  - 连续章节标题
  - 疑似未识别章节标题
- 重复内容检测支持检查：
  - 疑似重复章节
  - 完全重复段落
  - 近似重复段落
  - 高频重复提示语
- 规则体检支持检查：
  - 无法编译的正则
  - 完全重复的规则
  - 本次扫描零命中的规则
  - 命中过多的宽泛规则
  - 冗余规则命中长正文造成的误删风险
  - 替换规则改动章节标题、长正文或过多行的风险
- 点击诊断项会展示详情、建议和相关行号，并自动定位原文预览；双击诊断项可切回原文页。
- 识别结果表格的悬浮提示会显示命中的规则内容、规则说明和具体命中片段。

### 8. 识别结果处理

- 识别结果表格支持多选（按住 `Ctrl` / `Shift`），可对选中的一条或多条一次性执行：
  - `确认`
  - `忽略`
  - `重置`
- 批量操作：
  - `全确认冗余`
  - `全忽略章节`
  - `重置全部`
- 支持按关键词、类型、状态筛选识别结果

### 9. 预览与编辑

- 左侧章节列表支持搜索
- 章节列表会显示每章的大致字数
- 原文页顶部支持全文查找：
  - 输入关键字后会在整本正文中定位命中行
  - 用“上一个 / 下一个”或在输入框按回车在命中之间循环跳转
  - 跳转时自动把原文预览滚动到命中行并选中
- 预览区支持 `Ctrl + 鼠标滚轮` 缩放字号：
  - 作用于原文预览、整理结果和诊断详情
  - 缩放比例会记忆到下次启动
- 原文页顶部会显示当前选中的行号，便于定位当前编辑位置
- 原文预览会按行高亮：
  - 章节行
  - 待处理冗余
  - 已确认冗余
  - 已忽略冗余
- 整理结果页支持：
  - 按章节浏览整理后的正文
  - 搜索整理后的章节标题
  - 查看前言区段
  - 可选“显示与原文对照”：逐行红绿对照本章整理前后的差异（红色为原文、绿色为整理后；仅缩进等无意义改动视为未变，不标红绿）
- 支持对当前章节 / 区段进行整段多行编辑（在原文预览中右键“整段编辑”）：
  - 将章节标题和正文作为多行文本打开
  - 保存后整体替换原章节范围
  - 可在编辑框内自由增删行、合并段落
- 支持在原文预览中多选后批量删除行（右键“删除选中行”）
- 工具栏提供“撤销 / 重做”，支持多步往返
- 每次编辑后会自动重新扫描

### 10. 导出

- 整理完成后可导出新的 `TXT`
- 导出编码为 `UTF-8`
- 默认导出文件名为：`原文件名_整理后.txt`
- 默认导出目录为源文件所在目录
- 写入失败时（如目标只读、磁盘已满、文件被其他程序占用）会弹出可滚动的错误详情并在状态栏提示，不会直接崩溃

### 11. 操作便捷功能

- 应用启动时会在原文预览区显示欢迎引导卡片，帮助新用户快速了解使用流程；打开文件后自动隐藏
- 状态栏会显示实时的统计信息和操作反馈：
  - 扫描完成后显示章节数、冗余数和待处理数
  - 整理完成后显示生成的章节数和总行数
  - 确认/忽略操作后显示当前处理进度
- 识别结果表格支持右键菜单，提供确认、忽略、重置和批量操作快捷入口
- 批量操作按钮已整合为下拉菜单，节省界面空间
- 支持把 `TXT` / `EPUB` 文件直接拖入窗口打开
- 提供常用操作的键盘快捷键，默认绑定如下：

  | 操作 | 默认快捷键 | 生效范围 |
  | --- | --- | --- |
  | 打开文件 | `Ctrl+O` | 全局 |
  | 重新扫描 | `F5` | 全局 |
  | 执行整理 | `Ctrl+R` | 全局 |
  | 导出 TXT | `Ctrl+S` | 全局 |
  | 规则管理 | `Ctrl+M` | 全局 |
  | 撤销 | `Ctrl+Z` | 全局 |
  | 重做 | `Ctrl+Y` | 全局 |
  | 确认识别结果 | `Enter` | 识别结果表格内 |
  | 忽略识别结果 | `Delete` | 识别结果表格内 |
  | 重置识别结果 | `Backspace` | 识别结果表格内 |

- 点击工具栏右侧“设置”菜单中的“快捷键设置”可自定义上述快捷键（“AI 设置”也归入该菜单）
  - 在输入框内按下想要的组合键即可修改
  - 保存时会检查是否为空或互相冲突
  - 支持“恢复默认”一键还原
  - 识别结果表格内的快捷键仅在该表格获得焦点时生效，避免在其他输入框打字时误触
  - 自定义结果保存在本机 `shortcuts.json`
- 界面状态会记忆到下次启动，连同预览缩放比例一起保存在本机 `view_settings.json`：
  - 窗口大小 / 位置、主分隔条比例、整理结果页章节列表与正文的分隔条比例
  - 整理选项（文本清洗、章节标准化、简繁转换等勾选状态）
  - 上次打开文件的目录、“显示与原文对照”开关
- 未打开文件时，扫描 / 整理 / 导出 / AI生成规则等需要文档的操作会自动禁用，避免空操作

## 项目结构

下面只展开手写源码和运行相关文件；`.venv/` 和 `__pycache__/` 属于本地生成目录，不逐个展开内部文件。

```text
Novel Layout/
├─ core/
│  ├─ ai_regex_service.py
│  ├─ app_paths.py
│  ├─ cancellation.py
│  ├─ chapter_dedup_service.py
│  ├─ chapter_normalizer.py
│  ├─ chapter_scan_service.py
│  ├─ chapter_structure_diagnostic_service.py
│  ├─ duplicate_content_diagnostic_service.py
│  ├─ editor_service.py
│  ├─ epub_reader.py
│  ├─ layout_processor.py
│  ├─ noise_scan_service.py
│  ├─ rule_diagnostic_service.py
│  ├─ rule_store.py
│  ├─ settings_store.py
│  ├─ shortcut_store.py
│  ├─ text_normalizer.py
│  ├─ txt_reader.py
│  └─ view_store.py
├─ models/
│  ├─ ai_settings.py
│  ├─ diagnostic_item.py
│  ├─ document_state.py
│  ├─ edit_operation.py
│  ├─ processed_document.py
│  ├─ review_item.py
│  ├─ rule_set.py
│  └─ shortcut_settings.py
├─ ui/
│  ├─ ai_regex_review_dialog.py
│  ├─ ai_settings_dialog.py
│  ├─ app_window.py
│  ├─ chapter_edit_dialog.py
│  ├─ detection_table_model.py
│  ├─ error_dialog.py
│  ├─ preview_list.py
│  ├─ rule_manager_dialog.py
│  ├─ shortcut_settings_dialog.py
│  ├─ tasks.py
│  └─ tokens.py
├─ .venv/                  # 本地虚拟环境，按需创建
├─ __pycache__/            # Python 运行缓存
├─ icon.ico
├─ main.py
├─ novel_layout.spec
├─ README.md
├─ requirements.txt
├─ rules.json
├─ 启动.bat
└─ 启动.vbs
```

各目录和文件职责如下：

### 根目录

- `.venv/`：本地虚拟环境目录，安装依赖后会出现在这里；属于开发环境产物，不是业务源码。
- `__pycache__/`：Python 编译缓存目录；属于运行时生成内容。
- `icon.ico`：桌面程序图标资源，主程序和 PyInstaller 打包时都会使用。
- `main.py`：应用入口，负责创建 `QApplication`、设置应用名称和字体、加载图标并展示主窗口。
- `novel_layout.spec`：PyInstaller 打包配置，声明入口脚本、附带资源、隐藏导入和排除模块。
- `README.md`：项目说明文档，介绍功能、结构、安装运行方式和打包方式。
- `requirements.txt`：运行时 Python 依赖列表。
- `rules.json`：默认规则文件，保存章节规则、冗余规则和替换规则；开发模式下会直接读写这个文件。
- `启动.bat`：使用仓库内 `.venv\Scripts\pythonw.exe` 启动 GUI 的批处理脚本。
- `启动.vbs`：静默启动 GUI 的脚本，适合避免弹出控制台窗口。

### `core/`

- `core/chapter_dedup_service.py`：对章节标题做归一化比对，给重复标题追加警告信息，用于“仅重复标题”筛选和风险提示。
- `core/ai_regex_service.py`：调用兼容 OpenAI Chat Completions 的接口，根据用户选中的冗余样例生成可复用正则规则。
- `core/app_paths.py`：集中提供用户配置文件的可写路径（开发运行时写入仓库根目录，打包后写入 `%APPDATA%\Novel Layout\`），供 rule_store / settings_store / shortcut_store / view_store 共用。
- `core/cancellation.py`：定义 `OperationCancelled` 异常，供扫描、整理和后台诊断任务在用户取消或被新任务取代时协作式中断。
- `core/chapter_normalizer.py`：提供强制章节标题标准化逻辑，把多种标题样式尽量统一为 `第N章 标题` 的格式。
- `core/chapter_scan_service.py`：编译章节识别规则并扫描文本，找出疑似章节标题行，同时记录命中的规则信息。
- `core/chapter_structure_diagnostic_service.py`：基于章节识别结果和章节区段检查缺章、编号倒退、重复编号、异常章节长度、连续标题和疑似漏识别标题。
- `core/duplicate_content_diagnostic_service.py`：基于章节区段和段落指纹检查疑似重复章节、重复段落和近似重复段落。
- `core/editor_service.py`：负责原文编辑相关的数据操作，包括章节区段划分、修改行、插入行、单行 / 多行删除和区段替换。
- `core/epub_reader.py`：读取 `EPUB` 压缩包，解析 `OPF`、目录和正文内容，生成统一的纯文本文档和章节提示。
- `core/layout_processor.py`：整理流程核心，综合检测结果和用户选项执行删除冗余、文本清洗、章节标准化、长段切分、简繁转换并输出整理结果。
- `core/noise_scan_service.py`：编译冗余内容规则并扫描文本，识别网址、广告、水印和引流语等噪声，同时记录命中的规则信息。
- `core/rule_diagnostic_service.py`：统计章节规则、冗余规则和替换规则的命中情况，检查无效正则、重复规则、零命中、命中过宽和替换风险。
- `core/rule_store.py`：负责规则集的默认值构建、加载和保存；打包后会将用户规则持久化到 `%APPDATA%\Novel Layout\rules.json`。
- `core/settings_store.py`：负责 AI 设置的加载和保存；开发运行时写入仓库根目录，打包后写入 `%APPDATA%\Novel Layout\ai_settings.json`。
- `core/shortcut_store.py`：负责自定义快捷键的加载和保存；开发运行时写入仓库根目录，打包后写入 `%APPDATA%\Novel Layout\shortcuts.json`。
- `core/text_normalizer.py`：提供文本标准化工具，包括去除不可见字符、`NFKC` 规范化、`HTML` 实体解码、去除汉字间空格和执行替换规则。
- `core/txt_reader.py`：读取 `TXT` 文件并按多种编码顺序尝试解码，生成统一的文档状态对象。
- `core/view_store.py`：负责预览缩放比例、窗口大小 / 位置、主分隔条比例、整理选项、上次打开目录、对照开关等界面偏好的加载和保存；开发运行时写入仓库根目录，打包后写入 `%APPDATA%\Novel Layout\view_settings.json`。

### `models/`

- `models/ai_settings.py`：定义 AI 辅助识别的配置结构，包括接口地址、API Key、模型名、分批行数、temperature 和额外提示。
- `models/diagnostic_item.py`：定义诊断项的数据结构，包括诊断分类、严重程度、标题、建议、定位行和相关行。
- `models/document_state.py`：定义原始文档状态，保存全文文本、行列表、源路径和编码信息，并提供基于新行列表生成新文档的方法。
- `models/edit_operation.py`：定义一次可撤销编辑操作，记录编辑说明、编辑前文档和焦点行号。
- `models/processed_document.py`：定义整理选项、整理后章节结构和整理后文档结构，是整理流程输出的核心数据模型。
- `models/review_item.py`：定义识别结果的数据结构，包括识别类型、处理状态、单条检测项以及命中的规则信息。
- `models/rule_set.py`：定义章节规则、冗余规则、替换规则及其组合结构，供规则管理和扫描流程使用。
- `models/shortcut_settings.py`：定义可自定义快捷键的数据结构和默认绑定，供快捷键设置对话框和主窗口共用。

### `ui/`

- `ui/ai_regex_review_dialog.py`：实现 AI生成规则的预览与确认对话框，展示即将发送的样例、生成的正则及其全文命中、样例覆盖和风险提示。
- `ui/ai_settings_dialog.py`：实现 AI 设置对话框，支持启用开关、接口信息、批次大小、额外提示和连接测试。
- `ui/app_window.py`：主窗口实现，负责工具栏、章节列表、原文预览、诊断页、识别结果表格、编辑面板、整理结果页，以及扫描、整理、导出和规则管理的主交互流程。
- `ui/chapter_edit_dialog.py`：实现整段 / 整章多行编辑对话框，保存后由主窗口整体替换原文区段。
- `ui/detection_table_model.py`：提供识别结果表格的数据模型、筛选代理模型和表格委托，实现类型/状态/关键字过滤、重复标题高亮和规则命中说明。
- `ui/error_dialog.py`：提供可滚动的错误信息对话框，用于展示较长的异常或失败详情。
- `ui/preview_list.py`：实现原文预览列表的数据结构、列表模型和自定义绘制委托，把每一行渲染成带状态徽标和颜色语义的卡片。
- `ui/rule_manager_dialog.py`：实现规则管理对话框，支持章节规则、冗余规则、替换规则的新增、编辑、删除、启停和排序。
- `ui/shortcut_settings_dialog.py`：实现快捷键设置对话框，支持按键捕获、空值与冲突检查，以及一键恢复默认。
- `ui/tasks.py`：集中定义扫描、整理、AI生成规则、诊断四类后台 `QRunnable` 任务及其信号，运行在主窗口线程池上以避免界面卡死。
- `ui/tokens.py`：集中维护界面颜色和样式 token，并提供 `QColor` 辅助函数，供主窗口和自定义委托共用。

## 安装与运行

### 1. 创建虚拟环境

推荐在项目根目录创建本地虚拟环境：

```powershell
python -m venv .venv
```

### 2. 激活虚拟环境

PowerShell：

```powershell
.\.venv\Scripts\Activate.ps1
```

如果 PowerShell 因执行策略阻止激活，可以临时放开当前会话：

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\.venv\Scripts\Activate.ps1
```

如果你更习惯 `cmd`，可以使用：

```cmd
.venv\Scripts\activate.bat
```

### 3. 安装依赖

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

当前项目依赖：

- `PySide6`
- `ebooklib`
- `beautifulsoup4`
- `lxml`
- `opencc-python-reimplemented`

AI 辅助冗余识别使用 Python 标准库发起 HTTP 请求，不需要额外安装 OpenAI SDK。

### 4. 启动程序

激活虚拟环境后，直接运行：

```powershell
python main.py
```

如果你不想先激活虚拟环境，也可以直接调用虚拟环境里的解释器：

```powershell
.\.venv\Scripts\python.exe main.py
```

### 5. 使用启动脚本

在仓库内已经创建好 `.venv` 并安装依赖后，也可以直接使用：

- `启动.bat`
- `启动.vbs`

这两个脚本都依赖仓库中的 `.venv\Scripts\pythonw.exe`。

### 6. 退出虚拟环境

```powershell
deactivate
```

### 7. 在虚拟环境中打包

建议在虚拟环境里安装打包工具并执行打包：

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install pyinstaller
python -m PyInstaller novel_layout.spec
```

如果你不想先激活虚拟环境，也可以直接使用虚拟环境里的解释器打包：

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe -m PyInstaller novel_layout.spec
```

打包产物默认会输出到项目根目录下的 `dist/` 目录。

## 规则与配置

程序内置三类规则：

- 章节标题规则
- 冗余内容规则
- 替换规则

在“规则管理”窗口中可以：

- 新增规则
- 编辑规则
- 删除规则
- 启用 / 禁用规则
- 调整规则顺序

新增或编辑章节 / 冗余 / 替换规则时，对话框会即时预览该规则在当前已打开正文中的命中行（替换规则显示“原文本 → 替换后”对照），正则非法时会显示编译错误，便于在保存前确认效果。

规则保存位置：

- 开发运行时：项目根目录下的 `rules.json`
- PyInstaller 打包后：`%APPDATA%\Novel Layout\rules.json`

这意味着：

- 开发环境下修改规则会直接写回仓库内的 `rules.json`
- 打包后的可执行版本会把用户规则保存到系统用户目录，不会改动程序内置资源

AI 设置保存位置：

- 开发运行时：项目根目录下的 `ai_settings.json`
- PyInstaller 打包后：`%APPDATA%\Novel Layout\ai_settings.json`

AI 设置包含：

- 是否启用 AI生成规则
- 接口地址
- API Key
- 模型（通过接口获取后选择）
- temperature
- 额外提示词

## AI 与隐私

“AI生成规则”是可选功能，默认关闭。启用后，只有在手动点击“AI生成规则”时，程序才会把你在原文中选中的样例文本及少量上下文发送到配置的兼容 OpenAI 接口。

需要注意：

- 选中的样例文本和少量上下文会发送给你配置的 AI 服务方
- API Key 会以明文形式保存在本机 `ai_settings.json`
- AI 返回的是正则建议，不会直接删除正文
- 正则必须经过本地预览并由用户确认保存后才会参与后续扫描

## 打包

项目已提供 PyInstaller 配置，建议在已经激活的 `.venv` 中执行：

```powershell
python -m PyInstaller novel_layout.spec
```

`novel_layout.spec` 已包含：

- `rules.json`
- `icon.ico`
- `opencc`
- `ebooklib`
- `lxml`
- `bs4`

并排除了部分与当前项目无关的大型依赖，以减小体积。

## 说明

- 当前输出格式为 `TXT`，不会直接导出 `EPUB`
- 扫描和整理会在后台线程执行，并在状态栏显示进度条，以避免界面长时间卡死；执行期间可通过状态栏的“取消”按钮（AI生成规则的进度框也提供“取消”）放弃当前操作并立即恢复界面
- “诊断”页会在扫描、编辑、识别状态变更后于后台线程重新分析并刷新（大文档下分析结果会稍后出现，不阻塞界面），用于辅助复核；诊断项不会自动删除或改写正文
- 原文预览默认只展示聚焦位置附近的局部片段；按章节定位时会切换到当前章节范围，单次最多渲染约 2000 行（超长章节只显示当前位置附近），以保证大文档下的流畅度
- 仓库内提供了 `samples/` 回归样例，以及 `scripts/run_sample_regression.py` / `回归检查.bat`，可用于快速检查默认规则和关键整理逻辑是否发生回归
