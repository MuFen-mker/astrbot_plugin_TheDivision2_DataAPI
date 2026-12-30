# astrbot_plugin_TheDivision2_DataAPI

供 astrbot_plugin_TheDivision2 插件获取周商数据和图标素材等。

## 周商数据

- weekly_vendors.json：每周二由 GitHub Actions 从 ProtoTrack.gg 公开接口抓取，并读取插件仓库 data/data.db 完成翻译后生成；插件 /周商 命令读取该文件。
- all_vendors.json：旧版周商数据，保留兼容旧版本插件，不再自动更新。
- 抓取脚本 weekly.py 仅使用 Python 标准库，无第三方依赖。
