#!/bin/bash
# 双击运行：检查内容 → 生成清单 → 提交 → 推到 GitHub
cd "$(dirname "$0")" || exit 1
echo "== 小帆喝水 · 发布在线内容 =="
echo
if ! python3 工具/生成清单.py; then
  echo
  echo "❌ 上面有问题，改好再双击一次。"
  read -n 1 -s -r -p "按任意键关闭"
  exit 1
fi
git add -A
if git diff --cached --quiet; then
  echo "没有新改动需要提交。"
else
  git commit -q -m "更新内容 $(date '+%Y-%m-%d %H:%M')" && echo "✅ 已保存这次的改动"
fi
if ! git remote get-url origin >/dev/null 2>&1; then
  git remote add origin git@github.com:wanpyzhou/xiaofan-content.git
fi
echo "正在上传到 GitHub…"
if git push -u origin main; then
  # 让 jsDelivr 加速地址马上拿到新清单（失败也没关系）
  curl -s -m 10 "https://purge.jsdelivr.net/gh/wanpyzhou/xiaofan-content@main/manifest.json" >/dev/null 2>&1
  echo
  echo "✅ 发布好了！大约 1–10 分钟后，他打开 App（或在 设置 → 检查新图案和小贴士）就能收到。"
else
  echo
  echo "❌ 上传失败，把这个窗口截图发给 Claude。"
fi
echo
read -n 1 -s -r -p "按任意键关闭"
