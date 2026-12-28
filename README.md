# PaperWords Agent 0.2

在 Windows 上读英文论文时，选中单词就能查英文释义和例句。0.2 保留 B 版浮窗、三部离线词库、查询历史和生词本。首次启动默认离线，无需注册或安装 Python。

本分支是 `agent-preview`。[稳定版 v1.0.0](https://github.com/Kongxr08/PaperWords/releases/tag/v1.0.0) 仍使用原来的程序与数据目录。

## 试读一段论文

1. 若稳定版正在后台运行，先在它的右下角点击「退出」，让预览版使用全局快捷键和划词图标。双击 `PaperWords-Agent-0.2.exe`。
2. 在 WPS PDF 中启用「选择」，拖选英文词或短语，点酒红色 PW 图标。点击时会调用 WPS 的复制功能，替换剪贴板内容。也可以用浮窗底部显示的快捷键，或手动复制后点「读取复制内容」。
3. **小卡片**先显示一个义项，支持滚动、收藏和展开。若选中的是 `regression`，原句中有 `logistic regression`，程序会尝试把整个术语作为查询词，也可以切回原词。
4. **展开**后可核对「论文原句」、调整学科、查看词典来源及例句。点「☆ 收藏」保存当前词和原句。清空历史不会删除收藏。「完整词典」在本机浏览器中打开。
5. 按 Esc 收起浮窗。后台仍可划词，再次打开 EXE 可唤回窗口。点「退出」完全关闭。在「设置 → 划词与学术」中可单独关闭小卡片、专业短语识别和智能划词。

程序优先使用阅读器提供的选区与上下文。WPS 无法提供原句时，点击图标后会尝试用 Windows 本机 OCR 读取选词附近的行文片段。多栏排版、跨行断词、重复词或缺少 OCR 语言包都可能影响识别。无法可靠匹配时只查所选词，可手动补充原句。扫描版 PDF 需要先识别为可选择的文字。

## 0.2 阅读工具

点「03 论文原句」旁的「阅读工具」。工具窗口先在本机工作，支持以下操作。

| 工具 | 用法 |
| --- | --- |
| 术语对比 | 输入两个术语对照本地词典义项、例句和来源。例如 accuracy 和 precision。 |
| 长难句分析 | 直接选中整句或粘贴英文原句。先按标点与连接词分段，联网后可让 AI 进一步分析主干和修饰关系。 |
| 论文检索 | 选择一篇文字版 PDF 或 UTF-8 TXT。按词或短语匹配，显示最多三处片段及提取文本中的页段位置。 |
| 生词与笔记检索 | 同时检索收藏和笔记。「全部阅读笔记」可查阅和删除本机笔记。 |
| 撰写阅读笔记 | 可以自己写，也可以先在「提问」里选「整理笔记草稿」发送。工具会带入最近的 AI 回答供核对，点「确认保存」才写入本机。 |

PDF 由本机 PDFium 提取文字。文件最多 100 MB，PDF 最多 500 页，提取结果最多 200 万字符。原文只保留在本次程序内存中，可随时移除。扫描、加密、多栏和特殊排版可能导致提取失败、断行或顺序有误，请对照原文确认。TXT 页码按换页符计算。

在「设置 → 外观」预览墨绿夜间配色，点「取消」可还原。可选小卡片毛玻璃依赖 Windows 的显示支持，无法模糊背景时仍保留轻微透明效果。双击卡片正文可展开完整的 B 版浮窗。

## 什么时候使用 DeepSeek

点击顶部「离线 ▾」或「设置 → DeepSeek」，选择模式。联网模式需在本机填入自己的 API Key，点击「保存设置」。默认使用 [DeepSeek Flash](https://api-docs.deepseek.com/quick_start/pricing/)（`deepseek-flash`），调用会产生费用。

| 模式 | 浮窗行为 |
| --- | --- |
| 离线 | 只查本地词库，在本机按学科和原句调整义项顺序。 |
| 智能 | 普通词优先使用词典。遇到部分专业术语、疑难词或歧义时自动请求简短解释。 |
| Agent | 每次符合条件的查询都会请求语境解释。可继续追问，让它改用简单英语、举学术例句、用中文辅助或分析原句。 |

「测试连接」只校验密钥和模型列表，不提交原句，也不测试余额或实际对话。两种联网模式都支持流式回答及手动追问。**保存模式不会触发 AI 分析。** OCR 片段、从整句提取的术语和生词本原句需先核对，再手动点击「AI 语境解释」或发送问题。切换词语或原句会重置追问上下文。停止生成可放弃当前结果，但已发出的请求仍可能计费。

Agent 默认可调用本地查词、义项排序、术语对比和句子结构提示。另有两项只读检索工具。论文或个人记录检索后，只有点击「请 AI 解读」才向 DeepSeek 提供上方已显示的检索词和片段。这些工具无法读取其他文件、任意搜索整本笔记或保存内容。工具窗口的 AI 请求单独处理，不发送既往对话，回答也不作为后续对话历史。回答下方标注实际使用的工具和可用的参考来源。AI 可能出错，请核对原文。

## 数据与隐私

- 联网模式会向 DeepSeek 发送当前词、原句、学科和问题，按需附上离线词典片段及当前话题最近四轮对话。程序只在内存中保留追问上下文。涉及未公开内容时请使用离线模式。
- 完整词典网页可单独选词典来源。若选择韦氏，网页和联网模式的浮窗会向韦氏发送查询词。离线模式的浮窗只查本地。
- 0.2 继续使用 Agent 预览版的数据目录。设置、历史、收藏和阅读笔记保存在 `%LOCALAPPDATA%\PaperWords-Agent-Preview`。不会导入或覆盖稳定版的个人数据。Windows 下密钥由当前账户通过 DPAPI 加密保存。历史、收藏和笔记包含可读文本，请勿分享个人数据目录。分享程序只需发送 EXE 或发行 ZIP。
- 离线数据来自 Simple English Wiktionary、English Wiktionary 和 Open English WordNet 的快照。部分词条没有音标或例句。详见[词库来源和许可](Sources.txt)。PDFium 和 pypdfium2 许可随 EXE 和 ZIP 一同打包，解压 ZIP 后可在 `licenses/PDFium/` 中查阅。

## 从源码构建

在 64 位 Windows 上使用带 Tkinter 的 Python 3.12 和 .NET Framework。将[稳定版 ZIP](https://github.com/Kongxr08/PaperWords/releases/download/v1.0.0/PaperWords-Windows-x64.zip) 放在项目根目录。提取脚本只读取并校验其中的离线词库，不运行旧程序。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3 pypdfium2==5.13.0
.\.venv\Scripts\python.exe tools/extract_lexicon.py PaperWords-Windows-x64.zip
.\.venv\Scripts\python.exe tools/build-paperwords.py
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

构建脚本会编译划词组件并检测 Windows OCR 支持。输出为 `dist/PaperWords-Agent-0.2.exe` 和附说明与许可的 `dist/PaperWords-Agent-0.2-Windows-x64.zip`。源码运行可用 `.\.venv\Scripts\python.exe desktop.py`，其个人数据目录为项目内的 `data/`。

Python 测试用模拟响应覆盖 DeepSeek 请求和工具调用，不需要付费密钥。将 `tests/TestPlacement.cs` 与 `SmartSelect.cs` 一起编译、指定 `TestPlacement` 为入口可测试 WPS 图标避让及原句定位。启用 `PW_OCR` 编译并传入 `--ocr` 可用合成样张测试本机 OCR。
