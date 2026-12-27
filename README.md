# PaperWords Agent 预览版

在 Windows 上读英文论文时，选中单词就能查英文释义和例句。预览版保留 B 版浮窗、三部离线词库、查询历史和生词本。首次启动默认离线，无需注册或安装 Python。

本分支是 `agent-preview`。[稳定版 v1.0.0](https://github.com/Kongxr08/PaperWords/releases/tag/v1.0.0) 仍使用原来的程序与数据目录。

## 试读一段论文

1. 若稳定版正在后台运行，先在它的右下角点击「退出」，让预览版使用全局快捷键和划词图标。双击 `PaperWords-Agent-Preview.exe`。
2. 在 WPS PDF 中启用「选择」，拖选英文词或短语，点酒红色 PW 图标。点击时会调用 WPS 的复制功能，替换剪贴板内容。也可以用浮窗底部显示的快捷键，或手动复制后点「读取复制内容」。
3. **小卡片**先显示一个义项，支持滚动、收藏和展开。若选中的是 `regression`，原句中有 `logistic regression`，程序会尝试把整个术语作为查询词，也可以切回原词。
4. **展开**后可核对「论文原句」、调整学科、查看词典来源及例句。点「☆ 收藏」保存当前词和原句。清空历史不会删除收藏。「完整词典」在本机浏览器中打开。
5. 按 Esc 收起浮窗。后台仍可划词，再次打开 EXE 可唤回窗口。点「退出」完全关闭。在「设置 → 划词与学术」中可单独关闭小卡片、专业短语识别和智能划词。

程序优先使用阅读器提供的选区与上下文。WPS 无法提供原句时，点击图标后会尝试用 Windows 本机 OCR 读取选词附近的行文片段。多栏排版、跨行断词、重复词或缺少 OCR 语言包都可能影响识别。无法可靠匹配时只查所选词，可手动补充原句。扫描版 PDF 需要先识别为可选择的文字。

## 什么时候使用 DeepSeek

点击顶部「离线 ▾」或「设置 → DeepSeek」，选择模式。联网模式需在本机填入自己的 API Key，点击「保存设置」。默认使用 [DeepSeek Flash](https://api-docs.deepseek.com/quick_start/pricing/)（`deepseek-flash`），调用会产生费用。

| 模式 | 浮窗行为 |
| --- | --- |
| 离线 | 只查本地词库，在本机按学科和原句调整义项顺序。 |
| 智能 | 普通词优先使用词典。遇到部分专业术语、疑难词或歧义时自动请求简短解释。 |
| Agent | 每次符合条件的查询都会请求语境解释。可继续追问，让它改用简单英语、举学术例句、用中文辅助或分析原句。 |

两种联网模式都支持手动追问。**保存模式不会触发 AI 分析。** OCR 片段、从整句提取的术语和生词本原句需先核对，再手动点击「AI 语境解释」或发送问题。切换词语或原句会重置追问上下文。停止生成可放弃当前结果，但已发出的请求仍可能计费。

Agent 可以按需调用两项只读工具，分别是本地查词（`lookup_dictionary`）和义项排序（`rank_senses`）。结果中会标出 AI 生成的解释和实际使用的工具。模型只收到当前阅读所需的内容，无法操作电脑或浏览整篇 PDF。专业释义和例句请对照原文核实。

## 数据与隐私

- 联网模式会向 DeepSeek 发送当前词、原句、学科和问题，按需附上离线词典片段及当前话题最近四轮对话。程序只在内存中保留追问上下文。涉及未公开内容时请使用离线模式。
- 完整词典网页可单独选词典来源。若选择韦氏，网页和联网模式的浮窗会向韦氏发送查询词。离线模式的浮窗只查本地。
- 独立版将设置、历史和收藏保存在 `%LOCALAPPDATA%\PaperWords-Agent-Preview`。不会导入或覆盖稳定版的个人数据。Windows 下密钥由当前账户通过 DPAPI 加密保存。历史和收藏包含可读文本，请勿分享个人数据目录。分享程序只需发送 EXE 或发行 ZIP。
- 离线数据来自 Simple English Wiktionary、English Wiktionary 和 Open English WordNet 的快照。部分词条没有音标或例句。详见[词库来源和许可](Sources.txt)。

## 从源码构建

在 64 位 Windows 上使用带 Tkinter 的 Python 3.12 和 .NET Framework。将[稳定版 ZIP](https://github.com/Kongxr08/PaperWords/releases/download/v1.0.0/PaperWords-Windows-x64.zip) 放在项目根目录。提取脚本只读取并校验其中的离线词库，不运行旧程序。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\.venv\Scripts\python.exe tools/extract_lexicon.py PaperWords-Windows-x64.zip
.\.venv\Scripts\python.exe tools/build-paperwords.py
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

构建脚本会编译划词组件并检测 Windows OCR 支持。输出为 `dist/PaperWords-Agent-Preview.exe` 和附说明与许可的 `dist/PaperWords-Agent-Preview-Windows-x64.zip`。源码运行可用 `.\.venv\Scripts\python.exe desktop.py`，其个人数据目录为项目内的 `data/`。

Python 测试用模拟响应覆盖 DeepSeek 请求和工具调用，不需要付费密钥。将 `tests/TestPlacement.cs` 与 `SmartSelect.cs` 一起编译、指定 `TestPlacement` 为入口可测试 WPS 图标避让及原句定位。启用 `PW_OCR` 编译并传入 `--ocr` 可用合成样张测试本机 OCR。
