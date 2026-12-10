# 贡献指南

## 提交前

1. **不要带任何真实凭据。** `.session.json`、`accounts.json`、`account.txt`、`logs/`
   已经在 `.gitignore` 里，但提交前仍请 `git status` 看一眼。
2. **不要贴真机抓包原文。** OBS 导出里含真实 uid、坐标、时间；要提交请先替换成
   `10000001` 这种占位值，并去掉 `lat/lng/gLat/gLng` 的精度（保留 5 位足够复现几何问题）。
3. **桌面与 Android 共用 `src/`。** 改了 `running/` 或 `policy/`，记得同步到
   `android/app/src/main/python/`，否则两端行为会分叉。

## 代码风格

- Python 3.11 兼容：f-string 不嵌套同类引号，文件不带 BOM。
- 外部输入一律容错：服务端返回可能是 `dict`、`list`、`None`，用已有的
  `_records()` / `_coord()` / `_num()` 处理，不要直接 `.get()`。
- 新增接口失败分支时，把服务端原话带上 —— 用户看到的报错要能自己判断下一步。

## 测试

```bash
cd src
python -m pytest -q
```

新增轨迹或报文逻辑，请补一条断言到 `test_run_consistency.py`，
覆盖「长度守恒 / 时间戳单调 / 点位命中」三者之一。

## 提交信息

```
fix(running): speed 字段改为配速（分/公里）

之前填的是 m/s，App 的实时配速曲线整体塌到 1'~4'。
真实样本统计 speed 均值 8.91，与该次 7.64 分/km 同量级。
```

前缀用 `feat / fix / docs / refactor / test / chore`，scope 用目录名。
