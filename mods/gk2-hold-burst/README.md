# 深岩银河 · GK2 长按三连发

给侦察兵的深核 GK2 装上「点射扳机」（Burst Fire）后，轻点射击键打出一组三连发，按住即可连续打出多组。松手时，已经开火的那组会打完；换弹或切枪会结束本次续射，换弹后重新按键即可。全局「长按开火」可以保持关闭。

Windows Steam 单人实测版为 v7，游戏 Build ID 为 `27111607`。玩家安装包通过 mod.io 分发。房主、客机和原版大厅兼容性待测。

## 本地安装与卸载

1. 退出游戏。在 Steam 库右键《深岩银河》，选择「管理 → 浏览本地文件」。
2. 把本地构建生成的 `GK2HoldBurst_v7_P.pak` 放进 `FSD/Content/Paks/`。若曾参加早期测试，先移出旧版 GK2 测试包，一次只保留一个版本。
3. 启动游戏，在测试存档中装备 **GK2 + 点射扳机**，进入单人任务。

卸载时退出游戏，移走 `GK2HoldBurst_v7_P.pak` 即可。保留原版文件 `FSD-WindowsNoEditor.pak`。

直接放入游戏目录属于本地开发测试安装。游戏菜单可能显示「已过时 / Deprecated」和「沙盒」。本项目尚无 mod.io 官方审核分类。[社区本地测试指南](https://drg-modding.github.io/docs/guides/basic-modding-guide.html) · [Ghost Ship Games 分类审核清单](https://mod.io/g/drg/r/approval-process-and-checklist-for-upload/)

## 实现与冲突

模组覆写 GK2 武器蓝图 `WPN_AssaultRifle`。实际开火后，蓝图检查本地玩家、当前超频和射击键状态。武器结束原版冷却且玩家仍按住时，才安排下一组；松手时撤销尚未开火的请求。模组复用原版三连发、伤害和弹药结算。其他同样覆写这份 GK2 蓝图的模组可能发生冲突。

## 从源码构建

需要 Windows PowerShell 或 PowerShell 7、Python 3，以及 [repak v0.2.3](https://github.com/trumank/repak/releases/tag/v0.2.3) 和 [UAssetGUI v1.1.0](https://github.com/atenfyr/UAssetGUI/releases/tag/v1.1.0)。在本模组目录运行下列命令，把示例路径换成本机路径。

```powershell
$gamePak = 'D:\Steam\steamapps\common\Deep Rock Galactic\FSD\Content\Paks\FSD-WindowsNoEditor.pak'
$repak = 'D:\Tools\repak.exe'
$uasset = 'D:\Tools\UAssetGUI.exe'

.\Build-GK2HoldBurst.ps1 -GamePak $gamePak -Repak $repak -UAssetGUI $uasset -Python python
```

构建脚本从本机游戏包提取两个 GK2 资产，核对哈希，用 Python 修改蓝图，再封包、解包并校验蓝图内容。生成文件位于本模组目录。重新打包时，文件排列顺序可能影响整个包的哈希。

游戏更新后，可先单独检查 GK2 资产：

```powershell
.\Build-GK2HoldBurst.ps1 -GamePak $gamePak -Repak $repak -CheckCompatibility
```

若资产哈希变化，应先复核新蓝图。若更新涉及通用武器或输入机制，即使资产检查通过，也应在单人任务中复测满弹匣首组、持续点射、组内及组间松手，以及换弹后的首次长按。
