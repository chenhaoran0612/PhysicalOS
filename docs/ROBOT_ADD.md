# 添加机器人：仿真和真机两项（issue #91）

更新：2026-11-28。对应 GitHub issue #91「添加机器人」。页面其余部分见 [ROBOTS_PAGE.md](ROBOTS_PAGE.md)。

issue 的原话：「添加机器人只保留仿真和真机，真机默认SSH，页面排版优化，竖着排版」。排版和第三种方式的去留问过用户，下面两条是用户选的。

| 原来 | 现在 |
| --- | --- |
| 三项上下排列：添加仿真机器人、通过 SSH 调查真机、连接已在运行的机器人；每项一个标题，下面一个同名的小按钮 | 两项：「仿真机器人」和「真机」。两张竖长的卡片左右并排，上面是图标，下面是名称；整张卡片就是按钮 |
| 「通过 SSH 调查真机」 | 「真机」直接打开 SSH 表单（表单本身没有改） |
| 「连接已在运行的机器人」是第三项 | 不在选择里了。真机的 SSH 表单底部有一行小字「机器人上已经有接入服务？改用服务地址连接」，点了换成原来填服务地址和令牌的表单。已有机器人卡片上的「配置 SSH」打开的是同一个 SSH 表单，但没有这一行 |

- 两处用的是同一份标记（`rpWays()`）：还没有机器人时它就是页面的主体，有机器人后在页头「添加机器人」打开的对话框里。
- 窗口宽度不超过 420px 时两张卡片改成上下排列。
- 做法：`web/robots_page.js` 的 `RP_WAYS`、`rpWays()`、`RP_SERVICE_LINE`、`rpRealForm()`；样式在 `web/robots_page.css` 的 `.rp-ways`、`.rp-way`、`.rp-other-way`。`engineRobotOptions()`（`web/engineering.js`，三项的旧标记）没有改，这个页面不再用它。两项的 `data-action` 仍是 `sim-add` 和 `engine-ssh`，外层仍带 `robot-entry` 这个类。
- 对浏览器验收脚本：`addRobotWay(page, 'robot-add')` 和用了 `throughRobotsPage(page)` 的脚本里对 `[data-action="robot-add"]` 的点击，会先打开真机表单再点那一行，脚本本身不用改。按文字找「添加仿真机器人」「通过 SSH 调查真机」「连接已在运行的机器人」的要改成「仿真机器人」「真机」。
- 测试：`node tests/robots_page_logic.cjs`（两项、顺序、没有第三项、没有说明文字）；`tests/robots_page_browser.cjs` 第 1 步和第 4 步（空页面和对话框里都是两张并排的竖卡片、大小相同；真机打开 SSH 表单，表单里那一行打开服务地址表单）。
- [ROBOTS_PAGE.md](ROBOTS_PAGE.md) 里 issue #41、#53 的说明写的「三种添加方式」是当时的样子，以这里为准。
