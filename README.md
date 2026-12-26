# PaperWords

面向英文论文阅读的 Windows 英英词典。支持离线查词、英文释义与例句、智能划词、学术义项排序和生词收藏。韦氏与 DeepSeek 均为可选功能。

**[下载 Windows x64 独立版](https://github.com/Kongxr08/PaperWords/releases/download/v1.0.0/PaperWords-Windows-x64.zip)** · [版本说明](https://github.com/Kongxr08/PaperWords/releases/tag/v1.0.0) · [词库来源和许可](Sources.txt)

解压后双击 `PaperWords.exe`，无需安装 Python 或申请 API 密钥。

## 阅读 PDF

在 WPS PDF 中启用「选择」，拖选或双击英文单词，点击酒红色 PW 图标。图标会根据 WPS 选词工具条的位置自动避让。点击时会调用 WPS 复制选词，替换当前剪贴板内容。原句可手动补充。扫描件需先识别文字。

- **快速查询**　选词后按 **Ctrl + Alt + Shift + D**。若快捷键被占用，以浮窗底部显示为准。也可以手动复制后点击「读取复制内容」。
- **学术模式**　依据原句在本机调整义项顺序，可手动切换学科。排序结果仅供参考。
- **生词本**　点击「☆ 收藏」保存单词和原句。同一个词可以保留多条例句。清空历史不影响收藏。
- **完整词典**　点击浮窗左下角的入口，使用浏览器访问本机页面，查看更多释义、例句和查询历史。
- **后台运行**　Esc 收起浮窗，智能划词仍然有效。更新程序前请点击「退出」。

## 隐私与词库

默认使用 Simple English Wiktionary、English Wiktionary 和 Open English WordNet 的离线快照。部分词条没有音标或例句。数据来源、加工说明及许可见 [Sources.txt](Sources.txt)。

启用韦氏在线模式后，查询词会发到韦氏。点击「AI 语境解释」会将当前词和原句发给 DeepSeek。使用前请检查原句是否适合分享。

独立版通常把设置、查询历史和收藏保存在 `%LOCALAPPDATA%\PaperWords`。源码版使用 `data/`。密钥以明文保存在本机设置文件中，请勿上传或分享个人数据目录。

## 从源码运行

在 64 位 Windows 上使用带 Tkinter 的 Python 3.12 和 .NET Framework。下载上方原始发行 ZIP 到项目根目录。以下 PowerShell 命令会提取并校验离线词库，编译智能划词组件，生成单文件版，最后启动源码版。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\.venv\Scripts\python.exe tools/extract_lexicon.py PaperWords-Windows-x64.zip
.\.venv\Scripts\python.exe tools/build-paperwords.py
.\.venv\Scripts\python.exe desktop.py
```

发行包生成在 `dist/`。词库提取只读取压缩包，不运行包中的程序。单独运行网页版可在提取词库后运行 `python server.py`，服务仅监听本机。

## 测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

`tests/TestPlacement.cs` 是针对 WPS 工具条、屏幕边缘、多显示器及不同缩放比例的位置测试，可与 `SmartSelect.cs` 一起编译并指定 `TestPlacement` 为入口。
