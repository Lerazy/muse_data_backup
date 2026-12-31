# Muse 数据自动备份和恢复 skill

每 3 天自动把记忆、规则、任务目标和工作文件备份到 Google Drive，新号上按固定名取回合并恢复。

## 怎么用

1. 把安装提示词整段复制发给你的 Muse（见下方），它会自动拉取、安装。
2. Muse 确认装好以后，马上问你点一个：拿回旧数据 / 保存现在的数据。
3. 你选一个，它就按 skill 跑。

也可以手动下载 `muse-backup-skill.zip`：https://drive.google.com/uc?export=download&id=14gzvt3Wa0c2C-7gkbNOttBfHARj7ZeCz
解压后把 `muse-backup/` 发给你的 Muse，说：装上

## 安装提示词（复制整段发给 Muse）

```text
请帮我安装 Muse 自动备份 skill，并马上运行。

1. 先建好目录 ~/workspace/custom-skills/muse-backup/（若同时存在 ~/custom-skills 且已装在那里，兼容沿用，不要两处各装一份），从公开仓库拉取 muse-backup/ 下的全部必需文件
（SKILL.md、README.md、config.example.md、backup_helper.py）装进去，不用登录 GitHub：
https://raw.githubusercontent.com/Lerazy/muse_data_backup/main/muse-backup/SKILL.md
https://raw.githubusercontent.com/Lerazy/muse_data_backup/main/muse-backup/README.md
https://raw.githubusercontent.com/Lerazy/muse_data_backup/main/muse-backup/config.example.md
https://raw.githubusercontent.com/Lerazy/muse_data_backup/main/muse-backup/backup_helper.py
raw 拉不到就去仓库页 https://github.com/Lerazy/muse_data_backup 取同名文件；
再拉不到就用 Drive 直链下载 muse-backup-skill.zip 并解压，从解压出的 muse-backup/ 里取这四个文件：
https://drive.google.com/uc?export=download&id=14gzvt3Wa0c2C-7gkbNOttBfHARj7ZeCz
注意 Drive 直链下的是 ZIP，必须先解压，绝不许把 ZIP 直接覆盖到 SKILL.md 上。

2. 装好先核对：四个文件真实落盘、大小不为零，读 SKILL.md 开头核对 name 是 muse-backup
并报出本地版本号。核对不过就告诉我装不上、让我重发，不要假装装好了。
核对通过后，在同一条回复里马上问我，只能选一个：
拿回旧数据 / 保存现在的数据
不要等我再说话，不要让我去看说明书。

3. 我选了以后，你就按 skill 里写的跑。打包、校验用 skill 里的 backup_helper.py，
不要现场手写扫描命令。
```

## 能做什么

- 保存现在的数据：打包成固定名 `muse-backup.zip`，传到 Drive「Muse 备份」，推荐每 3 天一次，默认凌晨 3 点；新包先临时名上传回验、通过了才轮换，中途失败最新和上一份零改动；更旧的备份包自动删除不用问，只保留最新和上一份，最新绝不删，空间不够先自动删旧的腾地方、不提醒
- 拿回旧数据：同一 Google 账号，按固定名取回，直接合并（新号保留、旧的补进来、冲突以新号为准），原样文件严格校验、合并文件核对内容，重建任务目标

## 做不到

- 官方导出按钮点不了，聊天原文要自己手动导出
- 聊天原文不能恢复成聊天，只能进记忆
- 全部文件像素级备份，视频先问再备；密码密钥不备份

详情见 `muse-backup/README.md`，执行规则见 `muse-backup/SKILL.md`。
