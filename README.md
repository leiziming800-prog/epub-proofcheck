# EPUB Proofcheck · 电子书校订检查

A small, offline, read-only EPUB preflight tool for book proofreaders. It catches broken internal links and highlights suspicious OCR text before manual review or import into a reading app.

这是一个给电子书校订用的本地检查脚本。全程离线、只读，不会改动原书，也不会把书稿传到任何地方。改完目录或脚注之后跑一遍，能帮你把内部断链抓出来，顺便把中文 OCR 常见的乱码字符和多余空格标出来方便人工核对。

## 怎么用

装好 Python 3.10 或更高版本就能直接跑，不需要额外装第三方库：

```bash
python3 epub_check.py "校订稿.epub"
python3 epub_check.py "校订稿.epub" --json > "校订检查.json"
python3 -m unittest discover -v
```

用 Windows 的话，把 `python3` 换成 `py -3`；要是终端显示乱码，加上 UTF-8 参数就行：`py -3 -X utf8 epub_check.py ...`。

有上一版的话，可以对比两份书，看看这次新冒出了哪些断链，目录、阅读顺序和脚注回链有没有变：

```bash
python3 epub_check.py "新稿.epub" --baseline "上一版.epub" --json > "差异.json"
```

## 报告怎么看

程序会把问题分成两类：

- `error` 是实打实的结构硬伤，比如目录指到了不存在的章节或锚点、锚点重复、文件清单漏了文件，或者阅读顺序里引用了不存在的条目。
- `review` 是拿不准、需要你自己翻书确认的地方，比如 OCR 替换字符、汉字之间莫名其妙连着空格，或者有明确标记的脚注找不到返回正文的链接。因为有些空格可能是故意排版的，没加专门标记的普通脚注也查不到，所以这里只做提示。

退出码很简单：`0` 代表没有结构错误，`1` 代表有结构错误（如果加了 `--strict`，有待核对项也会返回 `1`），`2` 代表电子书打不开或无法可靠地完成对比。另外，报告里写的“元素序号”是 XML 元素的计数位置，不是阅读器里的页码。

修的时候建议先清掉断链，再去对照原书看可疑文字。这只是一个轻量预检工具：它替代不了 EPUBCheck，不会自动改 OCR 错字、重排版式或检查 CSS，也不会联网测外部链接。定稿前还是得自己在阅读器里打开，实测一遍目录跳转、脚注返回、翻页和调字体。

## 维护与反馈

报 bug 时请顺手带上工具版本号、报错代码，以及一个你自己新造的（或有权公开的）最小复现样本，别直接发私人书稿、账号信息或有版权限制的书。

如果自己改检查规则，记得先补一条最小复现测试，把 `error` 和 `review` 分开测清楚，跑通全部单元测试。仓库里的示例和测试数据都只用自己编的几行字，不放真实书籍内容。

配套流程：[EPUB 验收与续作 Skill](SKILL.md)。许可证：[MIT](LICENSE)。
