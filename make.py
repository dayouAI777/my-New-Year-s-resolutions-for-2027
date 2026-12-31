#!/usr/bin/env python3
"""把自拍、愿望和分镜装进同目录的 index.html。全程离线，仅用 Python 3.9+ 标准库。"""
import argparse
import base64
import json
import re
import sys
from pathlib import Path

TOKEN = '{"name":"","line":"","end":"","items":[]}'
DEFAULTS = (
    "先来一场暴富", "提辆红色跑车", "当上豪门继承人", "海景房，一口气买两套",
    "坐私人飞机去上班", "买座小岛放个假", "开游艇去买菜", "环游世界一整圈",
    "让偶像给我开专场", "抽奖只中一等奖", "奶茶加料不看价", "每天睡到自然醒",
)
MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def check_file(path):
    if not path.is_file():
        raise ValueError(f"找不到文件 {path}")


def image_url(path):
    check_file(path)
    mime = MIME.get(path.suffix.lower())
    if not mime:
        raise ValueError(f"图片格式须为 JPG、PNG 或 WebP，收到 {path.name}")
    raw = path.read_bytes()
    good = {
        "image/jpeg": raw.startswith(b"\xff\xd8\xff") and b"\xff\xd9" in raw[3:],
        "image/png": raw.startswith(b"\x89PNG\r\n\x1a\n") and raw[12:16] == b"IHDR" and b"IEND" in raw[-32:],
        "image/webp": raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" and raw[12:16] in (b"VP8 ", b"VP8X", b"VP8L")
                      and int.from_bytes(raw[4:8], "little") + 8 <= len(raw),
    }
    if len(raw) < 24 or not good[mime]:
        raise ValueError(f"图片格式与扩展名不符，或文件不完整 {path.name}")
    return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")


def clean(text, field):
    if not isinstance(text, str) or not text.strip() or not text.isprintable():
        raise ValueError(f"{field}请填写单行文字")
    return text.strip()


def load_plan(path=None):
    if path is None:
        return [{"id": i, "note": text} for i, text in enumerate(DEFAULTS)]
    check_file(path)
    items = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(items, list) or len(items) != 12:
        raise ValueError("计划应为一个含 12 项的 JSON 数组，按一月至十二月排序")
    result = []
    for month, item in enumerate(items, 1):
        if not isinstance(item, dict) or type(item.get("id")) is not int or not 0 <= item["id"] <= 12:
            raise ValueError(f"{month} 月的 id 应为 0 至 12 的整数")
        note = clean(item.get("note"), f"{month} 月的 note ")
        result.append({"id": item["id"], "note": note})
    return result


def load_art(folder):
    if not folder.is_dir():
        raise ValueError(f"分镜目录不存在 {folder}")
    files, used = [], {}
    for file in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
        if not file.is_file():
            continue
        name = file.stem.upper()
        if re.fullmatch(r"0?[1-9]|1[0-2]", name):
            start, count = int(name) - 1, 1
        elif re.fullmatch(r"(?:V2)?[A-D]", name):
            start, count = "ABCD".index(name[-1]) * 3, 3
        else:
            continue
        if file.suffix.lower() not in MIME:
            raise ValueError(f"分镜 {file.name} 请转为 JPG、PNG 或 WebP")
        for pos in range(start, start + count):
            if pos in used:
                raise ValueError(f"{pos+1} 月重复使用了 {used[pos]} 和 {file.name}，请只保留一份")
            used[pos] = file.name
        files.append((start, count, file))
    if not files:
        raise ValueError("未找到分镜，请用 01 至 12 或 A 至 D、V2A 至 V2D 命名")
    art = [{"src": image_url(f), "from": start, "count": count} for start, count, f in sorted(files)]
    missing = [str(i + 1) for i in range(12) if i not in used]
    if missing:
        print("部分预览，尚缺月份 " + "、".join(missing), file=sys.stderr)
    return art


def assemble(template, selfie, art, plan=None, name="", music="C"):
    check_file(template)
    html = template.read_text(encoding="utf-8-sig")
    if html.count(TOKEN) != 1:
        raise ValueError("index.html 的空白标识缺失或重复，请换回本版空白模板")
    if music not in ("A", "B", "C"):
        raise ValueError("配乐请选择 A、B 或 C")
    items = load_plan(plan)
    payload = {
        "music": music, "name": clean(name, "署名") if name else "",
        "src": image_url(selfie), "eyes": [[.38, .39], [.62, .39]], "auto": True,
        "items": items, "text": "，".join(v["note"] for v in items), "art": load_art(art),
    }
    # 阻止用户文本提前结束 HTML 内的 JSON script 区域。
    data = json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
    for symbol in "<>&":
        data = data.replace(symbol, "\\u%04x" % ord(symbol))
    return html.replace(TOKEN, data, 1)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--selfie", type=Path, required=True, help="正脸参考照片")
    p.add_argument("--art", type=Path, required=True, help="分镜目录")
    p.add_argument("--plan", type=Path, help="可选的 12 项 JSON 清单")
    p.add_argument("--music", choices=["A", "B", "C"], type=str.upper, default="C",
                   help="A 暴富先眨眼、B 明天首映、C 兜风去买菜（默认）")
    p.add_argument("--name", default="", help="导演署名")
    p.add_argument("--out", type=Path, required=True, help="新建的 HTML 文件")
    args = p.parse_args()
    if args.out.suffix.lower() != ".html":
        p.error("输出文件请使用 .html 扩展名")
    if args.out.exists() or args.out.is_symlink():
        p.error(f"目标已存在，请另取文件名 {args.out}")
    try:
        html = assemble(Path(__file__).resolve().with_name("index.html"), args.selfie,
                        args.art, args.plan, args.name, args.music)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8", newline="\n") as target:
            target.write(html)
        print(f"已生成 {args.out.resolve()}")
    except (ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
