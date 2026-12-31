#!/usr/bin/env python3
"""Muse 自动备份助手（纯 Python 标准库，无第三方依赖）。

统一处理扫描、打包、校验，避免每次现场手写命令漏掉排除规则。
用法见 SKILL.md 第 3.2 / 3.4 / 4.2 节。所有命令输出 JSON，方便 AI 读取。

子命令：
  scan            扫描要备份的文件，报文字/图片/视频各多少
  pack            打包成 ZIP，包内带 backup-manifest.json（逐文件 sha256）
  verify-zip      验一个备份 ZIP：清单里每个文件的大小和 sha256 对不对
  verify-restore  恢复后校验：A 类原样文件严格比 sha256，B 类合并文件只查存在
  version-compare 按数字段比较版本号，如 v1.10 > v1.4
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import zipfile
from pathlib import Path

VERSION = "1.5.1"

ROOT_FILES = ["MEMORY.md", "USER.md", "IDENTITY.md", "SOUL.md", "AGENTS.md", "TOOLS.md"]
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".heif", ".bmp", ".tiff", ".svg"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
EXCLUDE_DIRS = {"venv", ".venv", "node_modules", ".git", "__pycache__",
                ".thumbnails", "thumbs", "hidden_files",
                # 浏览器 profile 含 cookie/登录态，缓存可重建，都不进备份包
                "profiles", "standby-profile", "browser-profile",
                "chrome-profile", "chromium-profile", "firefox-profile"}
DOWNLOAD_DIRS = {"gufeng-duanju", "douyin-naodong", "downloads"}  # 只在 workspace/ 下
SECRET_NAMES = {"service-account.json", "creds.json", ".fernet-key"}
SECRET_EXTS = {".pem", ".key"}
# 本机设置和运行状态不进备份包：恢复时不能把旧账号的设置带回来覆盖新号
EXCLUDE_PATHS = {
    "workspace/custom-skills/muse-backup/config.md",
    "custom-skills/muse-backup/config.md",
}
REQUIRED_IN_ZIP = ["MEMORY.md", "tasks-and-goals.md", "backup-info.md", "backup-manifest.json"]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def category(name: str) -> str:
    ext = Path(name).suffix.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    return "text_other"


def excluded_reason(rel: str, is_dir: bool) -> str | None:
    """rel 是相对 home 的 posix 路径。返回排除原因，None 表示不排除。"""
    parts = rel.split("/")
    name = parts[-1]
    if rel in EXCLUDE_PATHS:
        return "local_config"
    if any(p in EXCLUDE_DIRS or p.endswith("-venv") for p in parts):
        return "program_env_or_cache"
    # 已知程序环境/缓存隐藏目录（用户自己的 .src 等隐藏目录不排除，照常备份）
    if any(p in {".npm-cache", ".cache", ".hatch-browser", ".next", ".nuxt",
                 ".turbo", ".parcel-cache", ".pytest_cache", ".mypy_cache"}
           or p.endswith("-cache") for p in parts):
        return "program_env_or_cache"
    # 浏览器 profile 目录（含 cookie/登录态）和 playwright 临时产物，只按目录段判断。
    # 精确/前缀匹配，不用子串，避免误杀 company_profile/、creator-profile/ 等用户目录；
    # 含浏览器特征文件的目录在 scan 时另行判断（见 is_browser_profile_dir）。
    dir_parts = parts if is_dir else parts[:-1]
    profile_prefixes = ("chrome-profile", "chromium-profile", "firefox-profile",
                        "browser-profile", "standby-profile")
    if any(p == ".camoufox" or p.startswith("playwright-artifacts-")
           or any(p == pre or p.startswith(pre + "-") or p.startswith(pre + "_")
                  for pre in profile_prefixes)
           for p in dir_parts):
        return "browser_profile_or_cache"
    if len(parts) >= 2 and parts[0] == "workspace" and parts[1] in DOWNLOAD_DIRS:
        return "downloaded_videos"
    if len(parts) >= 2 and parts[0] == "memory" and parts[1] in ("bank", "index"):
        return "system_internal"
    # goals/*/hidden_files/ 是内部运行记录
    if (len(parts) >= 4 and parts[0] == "workspace" and parts[1] == "goals"
            and parts[3] == "hidden_files"):
        return "goal_hidden_files"
    if not is_dir:
        if name in SECRET_NAMES or Path(name).suffix.lower() in SECRET_EXTS:
            return "secret"
        if name == ".env" or name.startswith(".env."):
            return "secret"
        if name.startswith("muse-backup") and name.endswith(".zip"):
            return "backup_zip_itself"
        if name.endswith(".旧版"):
            return "old_skill_version"
    return None


BROWSER_MARKERS = ("cookies.sqlite", "Local State", "places.sqlite")


def is_browser_profile_dir(path: Path) -> bool:
    """目录内含浏览器特征文件才算浏览器 profile，不靠名字子串猜。"""
    return any((path / marker).is_file() for marker in BROWSER_MARKERS)


def scan(home: Path, include_videos: bool):
    """返回 (files, excluded_counts)。files: [{arc, path, size, category}]"""
    files = []
    excluded = {}

    def note(reason):
        excluded[reason] = excluded.get(reason, 0) + 1

    def add(path: Path, arc: str):
        if path.is_symlink() or not path.is_file():
            note("non_regular")
            return
        cat = category(path.name)
        if cat == "video" and not include_videos:
            note("video_not_included")
            return
        files.append({"arc": arc, "path": str(path), "size": path.stat().st_size, "category": cat})

    for name in ROOT_FILES:
        p = home / name
        if p.exists():
            add(p, name)

    for top in ("memory", "workspace"):
        base = home / top
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            rel_dir = Path(dirpath).relative_to(home).as_posix()
            keep = []
            for d in sorted(dirnames):
                rel = f"{rel_dir}/{d}"
                reason = excluded_reason(rel, is_dir=True)
                if not reason and is_browser_profile_dir(Path(dirpath) / d):
                    reason = "browser_profile_or_cache"
                if reason:
                    note(reason)
                else:
                    keep.append(d)
            dirnames[:] = keep
            for fn in sorted(filenames):
                rel = f"{rel_dir}/{fn}"
                reason = excluded_reason(rel, is_dir=False)
                if reason:
                    note(reason)
                    continue
                add(Path(dirpath) / fn, rel)

    files.sort(key=lambda f: f["arc"])
    return files, excluded


def summarize(files, excluded):
    out = {"file_count": len(files), "total_bytes": sum(f["size"] for f in files),
           "by_category": {}, "excluded": excluded}
    for cat in ("text_other", "image", "video"):
        sel = [f for f in files if f["category"] == cat]
        out["by_category"][cat] = {"count": len(sel), "bytes": sum(f["size"] for f in sel)}
    return out


def cmd_scan(args):
    files, excluded = scan(Path(args.home).expanduser(), args.include_videos)
    result = summarize(files, excluded)
    if args.list_files:
        result["files"] = [{"arc": f["arc"], "size": f["size"], "category": f["category"]}
                           for f in files]
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_pack(args):
    home = Path(args.home).expanduser()
    out = Path(args.out).expanduser()
    files, excluded = scan(home, args.include_videos)
    manifest = []
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            # 流式写入+分块算 sha256，大视频不整文件读入内存
            z.write(f["path"], f["arc"])
            manifest.append({"arc": f["arc"], "size": f["size"],
                             "sha256": sha256_file(Path(f["path"])),
                             "category": f["category"]})
        for extra in args.extra or []:
            arc, _, src = extra.partition("=")
            if not arc or not src:
                print(json.dumps({"ok": False, "error": f"--extra 格式应为 包内名=本地路径: {extra}"},
                                 ensure_ascii=False))
                return 2
            src_path = Path(src).expanduser()
            z.write(src_path, arc)
            # extra 是包内说明/清单（meta 类）：verify-zip 校验它，
            # verify-restore 跳过——它恢复时不落盘成 ~/同名文件
            manifest.append({"arc": arc, "size": src_path.stat().st_size,
                             "sha256": sha256_file(src_path), "category": "meta"})
        manifest.sort(key=lambda m: m["arc"])
        z.writestr("backup-manifest.json",
                   json.dumps({"helper_version": VERSION, "files": manifest},
                              ensure_ascii=False, indent=2))
    result = summarize(files, excluded)
    result.update({"ok": True, "zip": str(out), "zip_bytes": out.stat().st_size,
                   "zip_sha256": sha256_file(out), "manifest_file_count": len(manifest)})
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def load_manifest(z: zipfile.ZipFile):
    try:
        data = json.loads(z.read("backup-manifest.json").decode("utf-8"))
        return data["files"]
    except Exception:
        return None


def cmd_verify_zip(args):
    zpath = Path(args.zip).expanduser()
    problems = []
    with zipfile.ZipFile(zpath) as z:
        names = set(z.namelist())
        for req in REQUIRED_IN_ZIP:
            if req not in names:
                problems.append({"arc": req, "problem": "required_missing"})
        manifest = load_manifest(z)
        if manifest is None:
            problems.append({"arc": "backup-manifest.json", "problem": "manifest_unreadable"})
            manifest = []
        checked = 0
        for m in manifest:
            if m["arc"] not in names:
                problems.append({"arc": m["arc"], "problem": "missing_in_zip"})
                continue
            data = z.read(m["arc"])
            checked += 1
            if len(data) != m["size"] or sha256_bytes(data) != m["sha256"]:
                problems.append({"arc": m["arc"], "problem": "size_or_sha256_mismatch"})
    result = {"ok": not problems, "zip": str(zpath), "checked": checked, "problems": problems}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


def cmd_verify_restore(args):
    """A 类（原样复制）：文件名+大小+sha256 必须全对。
    B 类（文本合并，--merged 列出的路径）：只查文件存在，不要求 sha256 一致，
    内容是否合对（新号原内容未丢+旧条目已合入+冲突已列出）由 AI 核对。"""
    home = Path(args.home).expanduser()
    merged = set()
    if args.merged:
        merged = {line.strip() for line in
                  Path(args.merged).expanduser().read_text(encoding="utf-8").splitlines()
                  if line.strip()}
    a_ok, a_bad, b_present, b_missing, skipped_meta = 0, [], [], [], []
    with zipfile.ZipFile(Path(args.zip).expanduser()) as z:
        manifest = load_manifest(z)
        if manifest is None:
            print(json.dumps({"ok": False, "error": "包里没有可读的 backup-manifest.json"},
                             ensure_ascii=False))
            return 2
        for m in manifest:
            if m.get("category") == "meta" or m["arc"] in (
                    "tasks-and-goals.md", "backup-info.md", "backup-manifest.json"):
                skipped_meta.append(m["arc"])
                continue
            target = home / m["arc"]
            if m["arc"] in merged:
                (b_present if target.is_file() else b_missing).append(m["arc"])
                continue
            if not target.is_file():
                a_bad.append({"arc": m["arc"], "problem": "missing"})
            elif target.stat().st_size != m["size"] or sha256_file(target) != m["sha256"]:
                a_bad.append({"arc": m["arc"], "problem": "size_or_sha256_mismatch"})
            else:
                a_ok += 1
    result = {"ok": not a_bad and not b_missing,
              "class_a_strict_ok": a_ok, "class_a_problems": a_bad,
              "class_b_merged_present": b_present, "class_b_merged_missing": b_missing,
              "skipped_meta": skipped_meta,
              "note": "B 类只查存在，合并内容由 AI 核对：新号原内容未丢、旧条目已合入、冲突已列出"}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


def parse_version(v: str):
    v = v.strip().lstrip("vV")
    parts = []
    for seg in v.split("."):
        num = ""
        for ch in seg:
            if ch.isdigit():
                num += ch
            else:
                break
        parts.append(int(num) if num else 0)
    return parts


def cmd_version_compare(args):
    a, b = parse_version(args.a), parse_version(args.b)
    n = max(len(a), len(b))
    a += [0] * (n - len(a))
    b += [0] * (n - len(b))
    cmp = (a > b) - (a < b)
    print(json.dumps({"a": args.a, "b": args.b, "compare": cmp,
                      "meaning": "a 更新" if cmp > 0 else ("一样" if cmp == 0 else "b 更新")},
                     ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser(description="Muse 自动备份助手")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("scan")
    p.add_argument("--home", default="~")
    p.add_argument("--include-videos", action="store_true")
    p.add_argument("--list-files", action="store_true")
    p.set_defaults(fn=cmd_scan)

    p = sub.add_parser("pack")
    p.add_argument("--home", default="~")
    p.add_argument("--out", required=True)
    p.add_argument("--include-videos", action="store_true")
    p.add_argument("--extra", action="append",
                   help="包内名=本地路径，可重复，如 tasks-and-goals.md=/path/tasks.md")
    p.set_defaults(fn=cmd_pack)

    p = sub.add_parser("verify-zip")
    p.add_argument("--zip", required=True)
    p.set_defaults(fn=cmd_verify_zip)

    p = sub.add_parser("verify-restore")
    p.add_argument("--zip", required=True)
    p.add_argument("--home", default="~")
    p.add_argument("--merged", help="B 类合并文件清单，一行一个包内路径")
    p.set_defaults(fn=cmd_verify_restore)

    p = sub.add_parser("version-compare")
    p.add_argument("a")
    p.add_argument("b")
    p.set_defaults(fn=cmd_version_compare)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
