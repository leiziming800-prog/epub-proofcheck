# EPUB Proofcheck · 电子书校订检查

A small, offline, read-only EPUB preflight tool for book proofreaders. It catches broken internal links and highlights suspicious OCR text before manual review or import into a reading app.

给校订者的本地检查工具。改完目录或脚注后，可以用它找到断链；中文 OCR 的替换字符和可疑空格单独列成待人工核对项。原书不会被修改，书稿不会上传。

## 快速使用

需要 Python 3.10 或更新版本，无第三方依赖。解压后在终端运行：

```sh
python3 epub_check.py "校订稿.epub"
python3 epub_check.py "校订稿.epub" --json > "校订检查.json"
python3 -m unittest discover -v
```

Windows 可把 `python3` 换成 `py -3`。若终端输出有乱码，使用 UTF-8 模式（`py -3 -X utf8 epub_check.py ...`）。

## 如何读报告

- `error` 是有明确结构依据的问题，如目录指向不存在的章节或锚点、重复锚点、清单缺文件、阅读顺序引用不存在的条目。
- `review` 是人工复核提示，如 OCR 替换字符、汉字间连续空格、明确标记的脚注没有找到返回正文的链接。空格可能来自刻意排版；普通未标记的脚注不在这一项的覆盖范围内。
- 退出码：0 无结构错误；1 有结构错误（或 `--strict` 下有待核提示）；2 无法打开电子书。元素序号是 XML 元素的计数位置，不是页码。

建议先处理断链，再按原书核对可疑文字。这个程序不替代 EPUBCheck，不纠正 OCR、重排版式或检查 CSS 资源；不会访问外部链接，也不能保证微信读书能导入。最终仍在实际客户端打开，核对目录跳转、脚注返回、翻页与调字体。

## 维护方式

报告问题时附工具版本、错误代码和一份自行制作或有权分享的最小复现样本。不要贴私人书稿、账号信息或无权分享的出版物。修改检查规则时先添加最小复现测试，确认错误与提示分开，并运行测试套件。示例只用自制的几行文字，不包含实际书籍内容。

## Example

```text
error: LINK_MISSING_ANCHOR | OPS/nav.xhtml | ch.xhtml#not-found
review: OCR_REPLACEMENT | OPS/ch.xhtml | <p> element 6: '阅  读和校�1'
```

License: MIT (see LICENSE).
