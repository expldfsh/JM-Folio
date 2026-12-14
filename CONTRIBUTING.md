# 参与 JMFolio 的开发

[English](#english) · [使用指南](docs/user-guide.md) · [从源码运行](docs/development.md)

欢迎用中文或英文参与。报告一个可以复现的问题、改进翻译、补充测试和提交代码，都能帮助下一位使用 JMFolio 的人。

## 从哪里开始

- **反馈问题**　先[搜索现有 Issue](https://github.com/expldfsh/JM-Folio/issues)。如果有相同问题，可以补充系统版本、操作步骤和验证结果。
- **提出建议**　[新建 Issue](https://github.com/expldfsh/JM-Folio/issues/new/choose)，说明你想完成什么、在哪一步遇到了困难。修改书库格式、同步规则或大范围交互前，建议先讨论兼容性和恢复方式。
- **第一次贡献**　可以从[适合新贡献者的问题](https://github.com/expldfsh/JM-Folio/labels/good%20first%20issue)开始。文案修正、小范围修复和补充测试可以直接发 PR。

## 提交第一个 PR

日常贡献请选 **`dev`** 作为目标分支。`main` 是稳定版，维护者在发布版本或紧急修复时更新它。

1. Fork 仓库，将自己的 Fork 克隆到本机。在仓库目录中运行以下命令，首次设置才需添加 `upstream`。
2. 从最新的 `upstream/dev` 建一个短期分支。即使 Fork 时只复制了 `main`，也可以这样开始。
3. 参照[开发说明](docs/development.md)运行项目，在空的测试书库里验证改动。一个 PR 尽量只解决一个问题。
4. 提交并推送到自己的 Fork，在 GitHub 选择 `expldfsh/JM-Folio` 的 **`dev`** 作为 base。写明修改原因、结果和未验证的部分。

```sh
git remote add upstream https://github.com/expldfsh/JM-Folio.git
git fetch upstream
git switch --no-track -c fix/library-filter upstream/dev
```

修改和提交后运行 `git push -u origin HEAD`。若 PR 需要调整，在同一分支追加提交即可。

## 验证与评审

- 代码改动请运行 `python -m unittest discover -s tests`。修复 Bug 时尽量附回归测试。纯文档改动可以说明检查了哪些链接、命令或示例。
- 界面文案在 [i18n.py](jmfolio/i18n.py) 维护。界面改动请检查中英文、浅色和深色、窄窗口与放大显示。截图请使用虚构书目。
- 文件、删除和云端改动请覆盖失败与恢复路径。使用临时目录和模拟服务，测试应能离线运行。保持旧书库、阅读进度和个人导入的 ZIP 可用。
- 请勿提交真实书库、漫画文件、登录信息、Cookie、R2 凭证或签名密钥。截图和日志请先打码。涉及安全漏洞时，请优先使用仓库的私密报告入口。若入口不可用，请先向维护者索取私下联系方式，公开内容中省略敏感细节。
- 评审时请给出能复现的例子，说明受影响的用户和平台。请尊重不同意见。提交前请确认你有权按项目的 [MIT 许可证](LICENSE) 分享改动。

<a id="english"></a>

## Contributing to JMFolio

[User guide](docs/user-guide.en.md) · [Development setup](docs/development.md)

Chinese and English are both welcome. A reproducible bug report, a clearer translation or an extra test can be as useful as a code change.

### Find something to work on

[Search existing issues](https://github.com/expldfsh/JM-Folio/issues) or [open an issue](https://github.com/expldfsh/JM-Folio/issues/new/choose). Describe the task you were trying to complete and where it went wrong. Please discuss changes to library formats, sync behavior or major workflows early so we can plan compatibility and recovery. For smaller fixes, documentation and tests, feel free to open a PR directly. Look for [good first issues](https://github.com/expldfsh/JM-Folio/labels/good%20first%20issue).

### Open a pull request

1. Fork and clone the repository. In your checkout, add the upstream remote once and start a short-lived branch from `upstream/dev`. This works even if your fork contains only `main`.
2. Follow the [setup guide](docs/development.md) and use a temporary library. Keep the change focused.
3. Commit, then run `git push -u origin HEAD`. Set the PR base to **`expldfsh/JM-Folio` → `dev`**. Maintainers use `main` for releases and urgent fixes. Explain the result, the checks you ran and any gaps. Push follow-up commits to the same branch.

```sh
git remote add upstream https://github.com/expldfsh/JM-Folio.git
git fetch upstream
git switch --no-track -c fix/library-filter upstream/dev
```

### Checks and review

- Run `python -m unittest discover -s tests` for code changes. Add a regression test when possible. For docs, mention which examples, commands or links you checked.
- Keep UI strings in [i18n.py](jmfolio/i18n.py). Check both languages and themes, a narrow window and larger text. Use fictional examples in screenshots.
- Exercise failure and recovery for file operations, deletion and cloud sync. Use temporary directories and mocked services so tests run offline. Preserve existing libraries, reading positions and imported ZIPs.
- Redact logs and screenshots. Keep real collections, comic files, logins, cookies, R2 credentials and signing keys out of submissions. For vulnerabilities, use private reporting when available. Otherwise ask a maintainer for a private channel without posting sensitive details.
- When reviewing, include a reproducible example and the affected platform. Be respectful. Only contribute material you can share under the project's [MIT license](LICENSE).
