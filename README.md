# Contributor Replay

用一份 Git 历史生成三个可离线打开的页面。**头像回放**让贡献者按首次提交顺序拼成项目图标，再次贡献时原位亮起。**贡献心电图**把提交量画成波形，能从多年趋势定位到某个月、某一周或某一天，还能把波峰变成节拍。**贡献者星团**用可旋转的三维星图展示共同署名关系。[看头像回放](https://app.aias.eu.org/shenyu/contributors/) · [听贡献心电图](https://app.aias.eu.org/hertzbeat/contributors/ecg/)

![Apache ShenYu 贡献者头像拼成项目标志的效果](dist/shenyu-preview.png)

## 在线生成与作品库

[打开 Replay Studio](https://app.aias.eu.org/contributor-replay/)。输入公开仓库的 `owner/repo` 或 GitHub HTTPS 地址，可选填分支或提交 SHA。三种动画默认全选。页面会提供任务进度，成功后将快照、头像和所选播放器保存到服务器。作品页可复制固定链接，再次打开无需重新拉取仓库。

在[个人年度贡献](https://app.aias.eu.org/contributor-replay/?kind=annual)输入 GitHub 用户名并选择年份，可以生成同一份年图的日历和 3D 地形视图。数据取自未登录访客可见的 GitHub 个人贡献日历，每天使用 GitHub 显示的贡献次数。作品记录年度总贡献、活跃天数以及该年内最长的连续贡献天数。当年作品截至生成当日（UTC），可以重新生成一份新的快照。

[GitHub 年度报告](https://app.aias.eu.org/contributor-replay/?kind=report)接受任意公开个人账号及年份，将公开贡献日历、本人发起的公开 PR 和仓库分布整理成可分享、打印的中文年度总结。贡献次数采用 GitHub 日历口径，仓库排名采用所选年份发起的公开 PR，年内合并数仅计算截至报告日期已合并的这些 PR。报告最多收录 GitHub 搜索返回的前 1,000 条 PR，对不完整结果注明覆盖范围。作品保存在同一作品库。

[仓库年度报告](https://app.aias.eu.org/contributor-replay/?kind=repo-report)按仓库和年份统计默认分支上的提交（含合并提交）、可关联到 GitHub 账号的主作者和每月活动量。PR 覆盖仓库所有目标分支，按当年发起且截至统计日已合并的口径汇总。每份最多收录 10,000 条提交和 1,000 条 PR 明细，覆盖范围标在报告中。

每份仓库快照最多扫描 10,000 条提交（含合并提交），支持最多 2,000 位贡献者。新建任务会根据 GitHub API 的剩余额度分散请求；遇到限流时自动等待并复用已获取的分页，服务重启后继续等待。等待期间作品页会显示任务状态，历史超过上限时则显示失败原因。作品库公开展示成功生成的作品。普通访问和播放直接读取已保存文件；只有新建作品才会请求 GitHub。网站使用 SQLite 记录任务、快照和状态，使用同一持久化目录保存静态资源。服务重启后会恢复未完成的任务。部署入口为 `studio/server.py`（Python 3.12、Waitress），可用 `REPLAY_STATE` 指定数据目录。在本地运行网站的命令如下。

```sh
REPLAY_STATE=./studio-data python3 studio/server.py --host 127.0.0.1 --port 19873
```

## 打开示例

下载或克隆本仓库，用浏览器打开 `dist/index.html` 即可离线播放。也可以运行 `python3 -m http.server 8000 --directory dist`，在浏览器访问 `http://localhost:8000`。

示例固定在 Apache ShenYu 的一个 master 快照，包含 **4,826 次非合并提交、663 位贡献者、498 张本地头像**。头像缺失时显示姓名首字。20 个正式版本出现在时间轴上作为刻度，播放顺序由提交决定。[查看快照](https://github.com/apache/shenyu/commit/3beb3709cd82814501904e9f9b4cc54e23bef3e1)

### Apache HertzBeat 示例

387 位贡献者沿着 HertzBeat 官方标志中的心跳线入场。回放取自 `apache/hertzbeat` 的 master 快照，包含 3,035 次非合并提交、328 张本地头像和 9 个正式版本刻度。打开 `examples/hertzbeat/index.html` 可离线观看。[在线播放](https://app.aias.eu.org/hertzbeat/contributors/) · [Git 快照](https://github.com/apache/hertzbeat/commit/05898771098aafcfdd3acb60520a910e587f8757)

同一份快照也提供贡献心电图，默认按 UTC 自然月汇总，每两秒一个月。顶部全局图始终显示快照覆盖的全部年份，框选区域对应下方的局部心电图。点击或拖动全局时间轴可暂停并定位。可切换到按周（周一至周日）或按天查看，并使用 0.5×、1×、2×、3× 播放。点击「开启声音」可听到浏览器实时合成的配乐：波峰触发低鼓，提交越密集，旋律音符越多；首次贡献加入高音，零提交的时段只保留轻拍。音乐跟随所选周期、暂停和倍速。波峰高度对应所选周期的提交次数，暂停或拖动时间轴可查看贡献者、首次贡献、提交链接及最近的版本发布日期。离线入口为 `examples/hertzbeat/ecg/index.html`。[打开心电图](https://app.aias.eu.org/hertzbeat/contributors/ecg/)

星团默认从第一条提交开始演变：首次署名点亮星点，首次共同提交生成连线，后续提交增大星点并增强连线。时间轴、合作排名与提交详情同步更新，拖动可回溯到任意提交，点击「完整星团」可直接查看最终快照。最终星团中有 387 颗星和 801 对共同署名关系，127 位没有共同署名记录的贡献者也有独立星点。拖动旋转视角，点击星点查看合作伙伴；点连线或选择一位伙伴，可以打开两人共同署名的具体提交。星点显示本地头像，缺图时显示姓名首字。球体积与当时累计参与的提交次数成正比，三维半径按提交数的立方根计算；拖动时间轴回溯时同步缩小。连线亮度随共同提交数增长，布局中较频繁的合作有更强的相互吸引。统计范围限于快照中的提交署名。离线入口为 `examples/hertzbeat/constellation/index.html`。[打开三维星团](https://app.aias.eu.org/hertzbeat/contributors/constellation/)

中心保留完整图标；头像遮罩取自同一 SVG 的白色路径，省去紫色底板。图标和贡献者头像保留各自权利。[官方 SVG](https://github.com/apache/hertzbeat/blob/05898771098aafcfdd3acb60520a910e587f8757/home/static/img/hertzbeat-logo.svg) · [Apache License](examples/hertzbeat/HERTZBEAT-LICENSE) · [NOTICE](examples/hertzbeat/HERTZBEAT-NOTICE)

## 给自己的项目生成回放

生成器使用 Python 3.10+ 和 Git，从本地完整克隆读取历史。在本仓库根目录运行下面的例子；把 `../shenyu` 换成你的工作区，`--github` 换成对应的 GitHub 仓库，`--logo` 指向透明背景的 SVG、PNG 或 WebP。

```sh
python3 scripts/build_replay.py \
  --checkout ../shenyu \
  --ref master \
  --github apache/shenyu \
  --name "Apache ShenYu" \
  --logo dist/shenyu-mark.svg \
  --out shenyu-replay
```

同一条命令会生成三个入口，均可直接用浏览器打开。

| 生成文件 | 观看方式 |
| --- | --- |
| `shenyu-replay/index.html` | 从头像入场顺序看项目的贡献者。 |
| `shenyu-replay/ecg/index.html` | 默认按月看全局趋势，点波峰查看提交。点「开启声音」试听，再从速度菜单选择 0.5× 到 3×。 |
| `shenyu-replay/constellation/index.html` | 旋转星团，查看个人协作关系与共同提交。 |

发布时将整个输出目录交给静态服务器。三个页面共用项目配置、提交数据和本地头像。每次生成请指定一个新目录。`--ref` 接受分支、标签和完整提交 SHA。

- **哪些提交入选？** 从指定快照沿所有父提交回溯，包含已合入分支的 PR 中仍然可达的提交。每个非合并 SHA 出现一次，按提交者时间排序，同秒按 SHA 排序。
- **怎样识别人？** 生成器读取作者和 `Co-authored-by` 尾注，使用工作区的 Git mailmap 归一化邮箱，每人在一次提交中只计一次。已知机器人跳过，只有机器人参与的提交仍保留在时间轴上。输出数据里没有邮箱字段。
- **怎样配头像？** 可用 `--avatars avatars.json` 提供本地映射，例如 `{"dev@example.org": "faces/dev.png"}`。键是规范化后的邮箱，图片路径相对于映射文件，支持 PNG、JPEG 和 WebP。生成器把用到的图片复制进站点，映射文件留在本地。
- **为什么重新生成后人数可能不同？** 内置示例额外按 GitHub 账号 ID 合并身份，并带有发布日和头像快照。通用脚本完全在本地工作，使用 Git 身份，默认版本刻度为空。

## 动画怎样画出来

1. **从图标找轮廓。** `shapeOf` 把图标等比画进 352 × 352 的离屏 Canvas，以 alpha 大于 127 的像素作遮罩。两遍距离扫描找出距透明边缘最远的点，作为头像飞出的起点。图标有实心背景时，头像也会铺满整个背景。
2. **给每个人找一个位置。** 在遮罩内铺六角网格，中心为项目标志留空。二分搜索能容纳全部贡献者的网格间距，再优先裁去边缘多出的点。剩余点从中心向外排序，按首次贡献顺序分配。换图标或改变人数，点位都会重新计算。
3. **把提交压成连续动画。** 每次提交占 1 份时间，每新增一位贡献者再加 6 份，然后把所有提交映射到 384 个十六分音符。默认 128 BPM，一轮 45 秒。没有提交的日期直接跳过，老贡献者提交时在自己的位置亮起；共同作者之间会画连线。
4. **只重画发生变化的部分。** 已就位的头像画入缓存画布，主画布每帧叠加正在飞入的头像、光圈和连线。这样镜头缩放时可以复用整层头像。可选配乐由 Web Audio 实时合成。[绘制与播放代码](dist/replay.js) · [配乐代码](dist/music.js)

要调整节奏，改 `replay.js` 中的 `BPM`（播放速度）或 `duration += 6`（新人入场的停留权重）。要减少装饰小点，把 `style.css` 中 `.rp-stage` 的 `background-size:36px 36px` 调大；每位贡献者仍保留一个头像位置。

### 心电图怎样生成配乐

心电图按 UTC 自然月、周或日聚合提交，每个周期占一拍。默认两秒一拍，3× 时约 0.67 秒一拍。每拍分成八等份，波峰落在主鼓点上。提交数相对于当前视图峰值越高，加入的旋律音符越多；本期有首次贡献者时，第二声鼓点上叠加一个高音。零提交的周期只保留轻拍，低音鼓与旋律随提交恢复。

浏览器用 Web Audio 现场合成鼓、低音和旋律。开启声音后，播放指针跟随音频时钟。音符提前约 320 毫秒排程，绘制慢一帧也能保持节拍。拖动时间轴会暂停；调整倍速时保留当前拍的位置和已响音符的尾音。[周期与播放逻辑](examples/hertzbeat/ecg/ecg.js) · [配乐实现](examples/hertzbeat/ecg/score.js)

### 回放数据格式

`project.js` 保存项目名、仓库、ref 和内嵌图标。`data.js` 是普通脚本，可以通过本地文件直接加载。下例中，提交行的最后两个数字表示同一提交的两位作者。

```js
window.contributorReplay = {
  head: "0123456789abcdef0123456789abcdef01234567",
  releases: [], // 可选刻度，按时间升序排列，每项为 [Unix 秒, 版本名]
  p: [["Alice", "avatars/0.png", ""], ["Bob", "", ""]],
  commits: [[1700000000, "0123456789abcdef0123456789abcdef01234567", 0, 1]]
};
```

## 来源与许可

头像构图、Canvas 播放器和 Web Audio 配乐改编自 yetone 的 Magpie，沿用 MIT 许可并保留原作者版权声明。本仓库将入场和点亮事件改为由提交驱动，并提供独立的 Git 数据生成器。[原版播放器](https://github.com/yetone/magpie/blob/1dd78b6c10c651d14313a097d57009e4868407bb/site/public/contributors-replay.js) · [原版配乐](https://github.com/yetone/magpie/blob/1dd78b6c10c651d14313a097d57009e4868407bb/site/public/contributors-music.js) · [MIT 许可](LICENSE)

示例标志来自 Apache ShenYu 官方网站仓库。Apache ShenYu 名称和标志归其权利人，贡献者头像也保留各自权利。替换这些素材时请保留适用的许可和署名。[标志来源](https://github.com/apache/shenyu-website/blob/6e2c9d01cb6f3fc1452211cfda9e898055c02de3/static/img/favicon.svg) · [Apache License 2.0](licenses/SHENYU-LICENSE) · [NOTICE](licenses/SHENYU-NOTICE)
