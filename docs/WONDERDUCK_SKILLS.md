# WonderDuck 的技能模型和训练数据（issue #101）

幻尔科技 WonderDuck 已经验收的六个技能接进了系统：仿真的 WonderDuck 自带这六个技能，在仿真里真的运行；模型库、训练与改进、训练与测试数据里有它们的模型、验收记录和回放录像。未来怎么在系统里训练技能，见 [SKILL_TRAINING_PLAN.md](SKILL_TRAINING_PLAN.md)。

## 用户定的事（2026-12-02，本 issue 的会话里）

| 问题 | 决定 |
|---|---|
| 怎么展示 | 真跑 + 录像：仿真的 WonderDuck 在应用的仿真里真的运行每个技能，另有验收回放 |
| 接哪些训练数据 | 验收数据（固定组、独立组、延迟 / 电压 / 摩擦扫描、安全数字、训练来历）+ 每个技能现有的一段回放 |
| 真机 | 这次只做仿真；从应用装到真机上运行写进规划 |

## 接进来的技能

| 技能 | 技能名 | 训练来历 | 固定组 / 独立组 / 扫描 | 真机 |
|---|---|---|---|---|
| 假动作点球 | `wonderduck.penalty` | 第 17 次训练，8750 次迭代 | 10/10 · 10/10 · 70/70 | 跑过，没摔 |
| 单脚探水 | `wonderduck.water` | 第 26 次，17500 | 10/10 · 10/10 · 140/140 | 跑过，没摔 |
| 地板舞定格 | `wonderduck.floor_spin` | 第 20 次，13750 | 10/10 · 10/10 · 120/120 | **2026-12-02 跑过一次，第 9.33 秒摔倒** |
| 没电了，又满了 | `wonderduck.recharge` | 第 30 次，8250 | 10/10 · 10/10 · 140/140 | 跑过，没摔 |
| 醉鸭不倒（绕场两圈） | `wonderduck.drunk_circle` | v2，5500 | 10/10 · 10/10 · 70/70 | 跑过，没摔 |
| 闪身步 | `wonderduck.flash_step` | A 版（v1，1500） | 10/10 · 10/10 · 70/70 | A 版没摔；B 版摔过两次，所以交付 A 版 |

「鞠躬鞠过头」还在训练，页面上列出来，标「训练中」，没有技能文件。

每个技能在页面上的「训练与验收」里有：两组逐场结果、条件扫描（一种条件一行）、力矩和关节余量等数字、真机上跑过的记录（好的坏的都写）。数字全部来自训练项目的验收记录，没有重新算。

**训练曲线（2026-12-02 用户追加：「把训练曲线也接进去」）。** 每个技能的「训练与验收」里有两张图：平均回报和平均回合长度，横轴是迭代次数，每次训练一条线，交付的版本出自哪次训练、哪次迭代用绿线和圆点标出；下面可以展开每次训练的结束数值。七个技能（含还在训练的「鞠躬鞠过头」）一共 174 次训练。数据是从训练服务器上每次训练的日志里读出来的，每次训练降采样到最多 40 个点，随套件带一个 `wonderduck/curves.json`（约 160 kB），不在模型包里，所以模型包和登记的校验和没有变。没有接的：各奖励项、损失、学习率等其他量；地板舞定格第 4501 次迭代之前的日志训练时已经清掉了。各次训练的叫法不统一，页面用它们自己的名字（v17、run26），同名的用开始时间。

两处要知道的：

- **没电了，又满了**：它的裁判在验收之后（12-02）加了一条「转向不超过 15°」，按这条规则已验收的技能十场都不过（它转了 37–73°）。这里按验收时的规则判定，新规则的情况写在它的记录里。它的技能文件没有登记过校验和，和验收记录的对应关系只有报告里的一句话。
- **地板舞定格**：仿真验收全过，真机上摔过，报告里没有写；是从真机日志里找出来的。

## 是怎么做的

**一只鸭变两只鸭。** 原来的代码只认 Microduck。现在「是哪只鸭」是一张表（`brainos/wonderduck_kit.py`，和 `brainos/duck_kit.py` 里 Microduck 的那些名字一一对应），`DuckKit(platform, product=…)` 按表干活，两只鸭走同一套代码：

- `platform.ducks` 是两套，`platform.duck_for(请求)` 按请求里的 `kit` 或仿真机器人自己的型号选一套；`platform.duck` 仍然是 Microduck，原来的调用不变。
- 仿真的 WonderDuck 的本体名是 `brainos.duck_body:wonderduck`（同一个本体，另一个名字），页面靠它区分两种仿真小鸭。
- 两只鸭都有叫 `penalty`、`water` 的节目，所以 WonderDuck 的技能叫 `wonderduck.<节目>`，模型库里的编号是 `hubm-wduck-…`、评测集是 `hubs-wduck-…`。Microduck 的编号一个都没变。
- 状态里多了 `duck_kits`（两只鸭的目录）；`duck_kit` 还在，还是 Microduck。
- 再接第三台有技能模型的机器人：加一张这样的表，在 `service.py` 里登记一行。

**一个技能是一个 ONNX 文件。** 就是真机程序加载的那个文件（61 个输入，14 个关节目标，每秒 50 次，自己结束，然后交给站立策略）。模型包里的 `show.json` 写明是哪个文件；`brainos/duck_engine.py` 见到它就不读 PyTorch 权重，而是用包里自带的运行程序（`project/app_kit/runner.py`）：技能验收时用的裁判、厂家标定的舵机模型和站立策略，原样运行，裁判说通过才算通过。WonderDuck 的舵机很软，站着不动也要靠站立策略，所以仿真里它不演出时也在跑这个策略。

**用的是 WonderDuck 自己的模型。** 之前应用里的「WonderDuck」用的其实是 Pollen Microduck 的模型。现在换成厂家训练工程里 WonderDuck 自己的模型。原模型的网格有 295 MB，编译要 6.5 GB 内存，所以做了瘦身：碰撞用的网格只留凸包（物理引擎本来就只用凸包），显示用的网格合并顶点；瘦身后 10 MB。

**包放在哪。** 六个包在套件的 `wonderduck/` 文件夹里，和 Microduck 的包共用同一个物理引擎（MuJoCo 3.10.0、onnxruntime 1.20.1，正好是同一个版本）。校验和登记在 `wonderduck_kit.SHOWS`，换过的包不会被使用。安装包因此大 54 MB。

## 核对过什么

- **六个判定程序统一成一个接口**：每个技能在这台 Mac 上跑固定组十个起姿，判定全部和验收记录一致（60/60）。步数和 A100 上的记录在三个技能上差 1–7 步，同一台机器上直接跑原来的判定程序结果完全一样，所以差别来自机器，不是接口。
- **瘦身后的模型**：凸包顶点和原模型在世界坐标里相差不到 6 纳米，接触点相差几纳米；质量、惯量、摩擦等参数完全相同。轨迹不是逐位相同的（纳米级的差别在带接触的行走里会被放大），固定组 60 场判定全部一致，步数有 22 场不同，最多差 13 步（醉鸭不倒）。独立组和扫描条件没有在瘦身模型上重跑。
- **在应用里真跑**：六个包在应用自己的物理进程里（没有 PyTorch、SciPy 的环境）各跑通一遍；通过应用加一个仿真 WonderDuck，六个技能依次运行全部通过（`tests.test_wonderduck_kit.RealKit`）；浏览器里走一遍（`tests/wonderduck_browser.cjs`，真包）。
- 包里的判定代码原样复制，一行没改。它用到的 `bam` 是带进包里的；`torch` 只在导入时出现，包里是个空壳；醉鸭不倒的裁判要用 SciPy 的 `find_peaks`，包里是它的 NumPy 移植（和 SciPy 对照 16000 例无差别）。

## 没做的和要留意的

- 真机：应用不能把技能装到真机上，也不读真机的运行结果。真机记录是从训练项目的文档和日志抄进包里的文字。
- 应用里的「时长」是技能从开始到自己结束的时间（例如没电了又满了 22.1 秒），验收记录里的「用时」是裁判计时的那一段（16.6 秒），两个数不同是正常的。
- 之前按旧模型添加的仿真 WonderDuck（如果有）不是这次的鸭：它没有技能。重新添加一个。
- 资料库里 WonderDuck 的 MJCF 资料还是厂家包里 Microduck 的那份模型，这次没动。
- 厂家的模型、标定和站立策略文件不公开，带这些文件的安装包只供内部使用和演示。

## 下次训练项目交付新技能时

在训练项目 `~/code/wonderduck-rl` 里（工具都在 `app_kit/`）：

1. `app_kit/evidence_tools/collect.py`：把新技能的验收记录整理成统一格式（每个技能一个解析函数）。
2. `app_kit/adapters.py` 里给它加一个适配（指向它的判定程序），`app_kit/verify.py <技能>` 核对固定组。
3. `app_kit/pack.py`：出模型包、`training.json` 和 `delivery.json`；`app_kit/pack_verify.py` 核对瘦身模型和应用的物理进程。
4. 把 `delivery.json` 里那一项抄进 `brainos/wonderduck_kit.py` 的 `SHOWS`（校验和是特意手工登记的）。
5. 训练曲线：`ssh -p <端口> <训练服务器> 'CUDA_VISIBLE_DEVICES= nice ~/wonderduck-rl/wonderduck_rl/.venv/bin/python -' < app_kit/curves_remote.py > app_kit/_out/curves/raw.json`（只读，不在服务器上写文件），再 `python app_kit/curves.py` 出 `curves.json`。
6. `python scripts/duck_kit.py collect --from ~/code/duck-rl --wonderduck ~/code/wonderduck-rl`，再 `build`。
7. 跑下面的测试。

## 测试

```
python -m unittest tests.test_wonderduck_kit                      # 造出来的包；两只鸭互不相干
NX_DUCK_REAL_KIT=1 python -m unittest tests.test_wonderduck_kit.RealKit   # 真包，要先 build 套件；约 2 分钟
node tests/duck_logic.cjs
python tests/duck_browser_fixture.py info.json &  node tests/wonderduck_browser.cjs info.json shots     # NX_DUCK_REAL_KIT=1 用真包
python scripts/build_macos.py --freeze-check                      # 打包后的程序把六个包各跑一遍（wonderduck_smoke）
```
