# 移动端与无障碍走查（Beta 1.17）

检查日期：2026-11-10。使用现有 `http://127.0.0.1:8000` 及真实库；红岩学科 ID 为 `0f42b423-9cc3-47ef-ad53-5f133c857093`。没有重启 8000，也没有提交 Git。应用修改仅涉及 Layout、Sidebar、PageHeader、Modal、index.css，未编辑 pages/ 或 learning/ 组件。

源码在独立 Vite 5174 上验证，随后对构建产物在原 8000 服务上复跑。Node Playwright + Edge 与独立 Edge headless + Python 标准库 CDP 两条路径分别 **49 项检查、0 失败**。`npx.cmd tsc --noEmit`、`npm.cmd run build` 均通过；`.cmd` 是 Windows PowerShell 禁用 `.ps1` 时的同名入口。构建仍有既有的大包及混合导入提示。

## 页面与视口结果

以下宽度为 Playwright 的 `document.documentElement.scrollWidth/clientWidth`，每行均满足 `scrollWidth <= clientWidth + 1`，且恰有一个 `h1`。

| 页面 | 视口 | 宽度 / h1 | 问题或观察 | 修复与验证 |
| --- | --- | --- | --- | --- |
| `/` | 390×844 | 390/390；1 | 筛选条内部可横向滚动；卡片长标题有省略 | 保留容器内滚动、记录元素；移除 Layout 的横向裁切，仍无整页溢出 |
| `/` | 768×1024 | 768/768；1 | 筛选条内部滚动、卡片省略，不是整页溢出 | 页头标题与操作区允许收缩、换行；Tab 焦点通过 |
| `/practice` | 390×844 | 390/390；1 | 五个标签超出标签条可视宽度 | 保留标签条内部滚动；逐项切换自测、错题本、好题库、考试救急，h1 始终为 1 |
| `/practice` | 768×1024 | 768/768；1 | 未发现整页溢出 | 所有分区、键盘焦点、减少动态效果通过 |
| `/subjects` | 390×844 | 390/390；1 | 弹窗输入框的焦点轮廓为透明；弹窗原来仅正文限高 | 提高 focus-visible 样式优先级；整个弹窗按 dvh 限高、正文滚动，关闭按钮 44×44 |
| `/subjects` | 768×1024 | 768/768；1 | 同上；需验证长标题、长正文与关闭后的焦点 | 弹窗锁定背景滚动，长内容边界、Esc 关闭与触发按钮焦点恢复通过 |
| `/learning/{红岩id}` | 390×844 | 390/390；1 | 加载、失败分支缺 h1；加载骨架在 reduced-motion 下仍可能持续闪动 | Layout 在缺标题时提供读屏可见 h1，真实标题到达后撤下；停止骨架与旋转动画 |
| `/learning/{红岩id}` | 768×1024 | 768/768；1 | 同样需覆盖加载、正常、错误状态 | 模拟网络延迟进入真实加载分支，再恢复；另测不存在学科的失败分支，均为单一 h1 |
| `/chat` | 390×844 | 390/390；1 | 固定页面高度被换行后的输入区占满，欢迎内容上部被裁切 | 窄屏改为自然高度，消息区至少 16rem、至多 60dvh；截图确认内容完整 |
| `/chat` | 768×1024 | 768/768；1 | 未发现整页溢出 | 保留平板布局；表单及消息区键盘焦点、减少动态效果通过 |

## 溢出元素记录

脚本在每个检查状态记录全部溢出候选的 `tag`、完整 `class`、`width`、左右边界、`scrollWidth` 和最近的裁切/滚动容器，不用 `overflow-x:hidden` 隐藏布局缺陷。示例：

| 页面 / 视口 | tag + class 摘要 | width | 判断 |
| --- | --- | --- | --- |
| `/` / 390×844 | `div.flex.min-w-0.flex-1.items-center.gap-2.overflow-x-auto.pb-2` | 306px | 筛选条内部滚动，`containedScroll=true` |
| `/` / 390×844 | `button.…filter-pill.num.shrink-0` | 164px | 位于上述滚动容器，整页不溢出 |
| `/` / 390×844 | `h3.min-w-0.flex-1.truncate.pr-14.text-base.font-semibold.text-text` | 296px | 卡片标题省略，记录但不当作整页溢出 |
| `/practice` / 390×844 | `div[role=tablist].…overflow-x-auto.…` | 358px | 标签条内部滚动，保留键盘切换和焦点 |

完整候选列表在每次运行生成的 `results.json` 的 `records[].overflow` 中。CDP 使用普通滚动条，部分页面 clientWidth 为 380/758，drawer/modal 锁滚动时为 390/768；视口仍为指定的 390×844、768×1024，均按实时 clientWidth 断言。

## 无障碍基线

- Layout 增加“跳到主要内容”链接；标题兜底观察异步内容，不改页面文件。默认页面、练习分区、学习加载→正常和失败分支均检查原生 h1 数量。
- 通用 focus-visible 覆盖按钮、链接、表单、summary 和可聚焦区域，并覆盖输入框高优先级的 outline-none；夜幕侧栏使用 sidebar-accent 显示轮廓。脚本在键盘模式下逐个聚焦当前可见控件，检查轮廓/阴影。
- Sidebar 图标入口已有标签，保留标签并标明抽屉 modal 语义；Modal 保留“关闭”按钮标签以兼容既有测试，title 补充弹窗名称，装饰 X 对读屏隐藏。原生 dialog 限制背景交互；验证 Tab、Esc 和关闭后的焦点恢复。浏览器切至浏览器栏时的 body 焦点不视为背景控件泄漏。
- reduced-motion 保留短淡入反馈，关闭 pulse/spin/bounce/ping，限制其余动画仅一次，保留现有翻卡及进度条降级。延迟加载时也检查无限动画是否仍在运行。
- 增加移动顶栏安全区间距和滚动焦点留白。未使用禁止缩放的 viewport 设置。

本次为 Edge 视口模拟和 DOM/键盘规则检查，未做实体手机、iOS 软件键盘或屏幕阅读器人工验收，不代表完整 WCAG 认证。机械设计检查器另报既有字体、知识卡装饰线及 bounce 类名提示，未据此改动既有设计。

## 重复运行

仓库根目录执行，无需安装 Python 包：

```powershell
python tests/mobile_a11y_audit.py
python tests/mobile_a11y_audit.py --engine cdp
python tests/mobile_a11y_audit.py --screenshots --output-dir "$env:TEMP/mobile-a11y-evidence"
```

默认地址为 8000；使用 `--base-url http://127.0.0.1:5174` 可检查已运行的源码开发服务。脚本不会启动或重启应用服务。学科 ID 自动通过 `/api/subjects` 查找“红岩”，也可用 `--subject-id` 指向准备好的测试数据。弹窗压力测试仅修改临时 DOM，不保存表单或提交学习答案。

优先按现有 browser 测试的写法寻找 Node/Playwright：PATH、DSH runtime、Codex runtime；可用 `NODE_BINARY`、`PLAYWRIGHT_MODULE` 覆盖。自动模式不可用时，启动临时独立 Edge profile，以 Python 标准库 WebSocket/CDP 执行同一组规则；`EDGE_BINARY` 可覆盖浏览器路径。后备路径已用 `--engine cdp` 实跑。

默认输出为 Python 临时目录下 `study-agent-mobile-a11y/results.json`；截图需显式 `--screenshots`。终端打印实际输出路径。成功返回 0，规则失败返回 1，运行环境或页面无法检查返回 2；失败不会伪装为跳过成功。

本次最终证据目录（系统临时目录内）：`study-agent-mobile-a11y-final-playwright`、`study-agent-mobile-a11y-final-cdp`；源码复核为 `study-agent-mobile-a11y-final-source`，均为 49 项、0 失败。
