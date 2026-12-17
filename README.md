# 章阁

本地小说结构管理工具。单个 exe，一个明文库文件夹，专为「部 → 卷 → 章」的长篇写作准备。

- 纯本地运行，不联网、不上传，断网也能写
- 库是明文 `library.json` + `attachments/`，随时可以拷贝、备份、进 Git
- 支持正文富文本（段落 / 小标题 / 粗体 / 斜体）、大纲、发表记录、插图
- 导出纯文本 / Word / PDF（PDF 带插图与页码）
- 一键本地备份 + Gitee 远程备份，两者都能从「恢复备份」还原
- 独立安装程序，安装到用户目录、写系统卸载项，卸载不删书库

## 界面结构

| 区域 | 内容 |
| --- | --- |
| 左侧 | 结构树：部 / 卷 / 章，可拖拽排序 |
| 右侧页签 | 正文 / 大纲 / 发表 / 插图 / 全书 |
| 顶部工具栏 | 新建部、新建卷、新建章、上移下移、导出、Gitee 备份、本地备份、恢复备份、设置、主题 |
| 底部状态栏 | 字数统计、保存状态、库路径 |

## 库结构

```
库文件夹/
├── library.json          全书结构、大纲、正文、发表记录
├── attachments/          部 / 卷 / 章插图
├── backups/              本地备份（library_日期_时间.json）
└── ...
```

`library.json` 里的正文是 HTML 子集（`p` / `h3` / `b` / `i`），人眼可读，也能直接改。

## 开发与打包

```bash
# 依赖
pip install python-docx reportlab pillow requests pyinstaller

# 源码运行
python main.py

# 打包单文件 exe（Windows）
pyinstaller --noconfirm --clean --onefile --windowed --name 章阁 ^
  --icon assets\zhangge.ico --add-data "assets\zhangge.ico;assets" main.py
```

## 目录

```
main.py            启动入口、单实例保护、异常日志
zhangge/ui.py      主界面
zhangge/model.py   数据结构与库读写
zhangge/rich.py    富文本子集与正文互转
zhangge/export.py  txt / docx / pdf 导出
zhangge/sync.py    Gitee 备份 / 远程恢复（OpenAPI v5）
zhangge/dialogs.py 各类对话框
zhangge/theme.py   浅色 / 深色主题
assets/            图标
installer/         独立安装程序源码（安装 / 修复 / 卸载）
```

## 快速开始

1. 下载 `章阁安装程序.exe`（Release 附件），双击安装；
2. 首次启动会自动在 `文档\章阁` 建立书库，直接开写；
3. 要用 Gitee 备份：把 `config.example.json` 复制为 `config.json` 参考字段格式，
   或在软件「设置」里直接填仓库地址、分支与私人令牌。

`config.json` 里存的是本机设置与令牌，已在 `.gitignore` 中排除，不会进仓库；
小说库（`library.json`、`attachments/`）同样不入库。

## 双平台发布

主仓库在 Gitee，通过 Gitee「仓库镜像管理」推送到 GitHub，两个仓库保持同一份提交历史：
改代码只推 Gitee，GitHub 由镜像自动同步。

## 版本 1.1.1 修复

- 全新的空仓库首次备份必失败（Gitee 返回 `400 sha is missing`）：远程无此文件时改用 POST 创建，
  失败再取 sha 用 PUT 覆盖，空仓库也能一次备份成功。
- 从 Gitee 恢复时插图丢失：`attachments` 改为递归遍历，子目录插图一并拉回。
- 内容未变仍重复提交：上传前按 git blob sha1 比对，一致直接跳过。

## 版本 1.1.0 修复

- Gitee 备份：连接测试改为探测仓库、默认分支与写权限；分支填错自动改用仓库真实分支；
  401 / 403 / 404 / 20MB 超限等错误翻译成中文原因和下一步怎么做。
- 新增「文件 → 恢复备份…」（`Ctrl+R`）：列本地备份、从文件导入、从 Gitee 拉取最新备份，
  恢复前自动把当前库另存为 `library_before_restore_*.json`，远程恢复会一并并回插图。
- 本地备份同一秒内多次执行不再互相覆盖（自动加 `_01` 后缀）。
- 新增独立安装包：`章阁安装程序.exe`，可安装、覆盖修复、从系统卸载列表卸载。

## 说明

- 图钉住的是「本地写作台」，不做在线协作、不做自动投稿，发表动作仍在平台侧完成，章阁只记录发表状态、平台、链接、日期与备注。
- Gitee 备份使用仓库地址 + 私人令牌（OpenAPI v5 上传），令牌保存在本地 `config.json`，不会写入库。
- 单实例保护：同一时间只允许一个窗口，避免并发写库。

## 许可

MIT
