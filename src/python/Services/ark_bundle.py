"""明日方舟 Unity bundle(.ab)解析:提取 Spine 皮肤资产。

舟的包用 UnityCN 容器 + 魔改 LZ4(社区称 LZHAM/AK1):
- blockinfo 压缩字段按标准 LZ4;数据块在标准 LZ4 基础上做了
  token 高低 nibble 互换、match offset 两字节互换的混淆
- 包内是 SerializedFile(TextAsset .skel/.atlas + Texture2D 页面)

依赖 UnityPy 与 lz4,仅在扫描/导入皮肤时惰性导入。
"""
import io
import os
import struct

from Modules.Stream import Module

module = Module("ArkBundle")


def _read_cstr(buf: bytes, pos: int):
    end = buf.index(b"\0", pos)
    return buf[pos:end].decode("utf-8"), end + 1


def _descramble(data: bytes, uncompressed_size: int) -> bytearray:
    """还原 AK1 混淆:LZ4 块的 token nibble 与 offset 字节序交换。"""
    buf = bytearray(data)
    ip = 0
    data_cnt = 0
    while True:
        token = buf[ip]
        hi = token & 0x0F
        lo = (token >> 4) & 0x0F
        buf[ip] = (hi << 4) | lo
        ip += 1

        literal = hi
        if hi == 0x0F:
            while True:
                b = buf[ip]
                ip += 1
                literal += b
                if b != 0xFF:
                    break
        ip += literal
        data_cnt += literal

        if uncompressed_size - data_cnt < 12:
            break

        h8 = buf[ip]
        l8 = buf[ip + 1]
        buf[ip], buf[ip + 1] = l8, h8
        ip += 2

        match = lo + 4
        if lo == 0x0F:
            while True:
                b = buf[ip]
                ip += 1
                match += b
                if b != 0xFF:
                    break
        data_cnt += match
    return buf


def _decompress_block(data, comp_type, unc_size):
    import lz4.block as lz4block

    if comp_type == 0:
        return data
    if comp_type in (2, 3):
        return lz4block.decompress(data, uncompressed_size=unc_size)
    if comp_type in (4, 5):
        return lz4block.decompress(bytes(_descramble(data, unc_size)),
                                   uncompressed_size=unc_size)
    raise ValueError(f"不支持的压缩类型: {comp_type}")


def load_ark_bundle(path: str) -> dict:
    """解析 UnityCN 容器,返回 {内部文件名: bytes}。"""
    raw = open(path, "rb").read()
    pos = 0
    sig, pos = _read_cstr(raw, pos)
    if sig not in ("UnityFS", "UnityRaw"):
        raise ValueError(f"未知包签名: {sig}")
    ver, = struct.unpack_from(">I", raw, pos); pos += 4
    _, pos = _read_cstr(raw, pos)
    _, pos = _read_cstr(raw, pos)
    (total,) = struct.unpack_from(">q", raw, pos); pos += 8
    bi_comp, bi_unc, flags = struct.unpack_from(">III", raw, pos); pos += 12
    if ver >= 7:
        pos = (pos + 15) & ~15
    bi_start = total - bi_comp if flags & 0x80 else pos
    bi = raw[bi_start:bi_start + bi_comp]

    comp_type = flags & 0x3F
    if comp_type in (2, 3, 4, 5):
        bi = _decompress_block(bi, comp_type, bi_unc)
    elif comp_type == 1:
        import lzma
        bi = lzma.decompress(bi, format=lzma.FORMAT_ALONE)

    p = 16  # 跳过 16 字节哈希
    (count,) = struct.unpack_from(">I", bi, p); p += 4
    blocks = [struct.unpack_from(">IIH", bi, p + i * 10) for i in range(count)]
    p += count * 10
    (nodes_count,) = struct.unpack_from(">I", bi, p); p += 4
    nodes = []
    for _ in range(nodes_count):
        offset, size, _nf = struct.unpack_from(">QQI", bi, p); p += 20
        name, p = _read_cstr(bi, p)
        nodes.append((name, offset, size))

    data_pos = bi_start + bi_comp
    if flags & 0x200:
        data_pos = (data_pos + 15) & ~15
    chunks = []
    for unc, comp, blk_flags in blocks:
        chunks.append(_decompress_block(raw[data_pos:data_pos + comp], blk_flags & 0x3F, unc))
        data_pos += comp
    stream = b"".join(chunks)
    return {name: stream[off:off + size] for name, off, size in nodes}


def extract_spine_groups(ab_path: str) -> dict:
    """从 .ab 提取 Spine 皮肤组:{皮肤资源名: {"skel":bytes, "atlas":text, "pages":{页名:bytes}}}。

    只收集带 .skel 的组;非骨骼资源(立绘纹理等)忽略。
    纹理数据常分离在 .resS 节点,需按原名落盘让 UnityPy 自动关联。
    """
    import shutil
    import tempfile
    from pathlib import Path

    import UnityPy

    nodes = load_ark_bundle(ab_path)
    tmp = Path(tempfile.mkdtemp(prefix="arkab_"))
    try:
        for name, blob in nodes.items():
            (tmp / name).write_bytes(blob)
        assets = {}   # 资源名 -> bytes
        main_nodes = [n for n in nodes
                      if not n.endswith((".resS", ".resource"))]
        for node_name in main_nodes:
            try:
                env = UnityPy.load(str(tmp / node_name))
            except Exception as e:
                module.log_write(f"节点解析失败 {node_name}: {e}")
                continue
            for obj in env.objects:
                t = obj.type.name
                if t == "TextAsset":
                    data = obj.read()
                    name = getattr(data, "m_Name", "")
                    script = data.m_Script
                    if isinstance(script, str):
                        script = script.encode("utf-8", "surrogateescape")
                    assets[name] = script
                elif t == "Texture2D":
                    data = obj.read()
                    name = getattr(data, "m_Name", "")
                    buf = io.BytesIO()
                    try:
                        data.image.save(buf, "PNG")
                    except Exception as e:
                        module.log_write(f"纹理导出失败 {name}: {e}")
                        continue
                    assets[name + ".png"] = buf.getvalue()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    groups = {}
    for name, payload in assets.items():
        if not name.endswith(".skel"):
            continue
        stem = name[:-5]
        atlas_text = assets.get(stem + ".atlas", b"").decode("utf-8", "ignore")
        pages = {}
        for ln in atlas_text.splitlines():
            ln = ln.strip()
            if ln.lower().endswith((".png", ".jpg", ".jpeg")) and ln in assets:
                pages[ln] = assets[ln]
        if atlas_text and pages:
            groups[stem] = {"skel": payload, "atlas": atlas_text, "pages": pages}
    return groups


# 与皮肤无关的大目录,扫描时跳过加速
_SKIP_DIRS = {"resources", "plugins", "cefview", "webviewsdk", "translations",
              "gamepads", "sdkplugins", "sdkresources", "u8data", "il2cpp_data",
              "managed", "audio", "crashsightlog", "mmkv", "anti cheatexpert"}


def find_skinpack_files(game_dir: str) -> list:
    """在游戏目录内查找 skinpack 下的角色动画包 char_*.ab(限定深度防误扫全盘)。"""
    from pathlib import Path

    out = []
    game = Path(game_dir)
    for root, dirs, files in os.walk(game):
        rel = Path(root).relative_to(game).parts
        if len(rel) > 9:
            dirs[:] = []
            continue
        if Path(root).name.lower() == "skinpack":
            for f in files:
                if f.startswith("char_") and f.endswith(".ab"):
                    out.append(Path(root) / f)
        dirs[:] = [d for d in dirs if d.lower() not in _SKIP_DIRS and not d.startswith(".")]
    return out


def skin_key_from_name(skel_stem: str) -> str:
    """由资源名生成皮肤目录键: build_char_4133_logos_sale#21 -> logos_sale21。"""
    import re

    m = re.search(r"char_\d+_([0-9a-zA-Z]+?)_(.+)$", skel_stem)
    if not m:
        return re.sub(r"[^0-9a-zA-Z_]", "", skel_stem) or "custom"
    short, slot = m.group(1), m.group(2)
    slot = re.sub(r"[^0-9a-zA-Z]", "", slot)
    return f"{short}_{slot}".lower()
