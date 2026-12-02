# RailRampage の立体の絵を Blender で描き出す。共通の部品は同じフォルダの blendkit.py。
# 使い方: blender --background --factory-startup --python tools/art/render.py -- <出力フォルダ> [game|promo|all]
# このあと python tools/art/pack.py <出力フォルダ> が assets/art/ に置く。
# 形の寸法と色は scripts/tuning.gd と scripts/palette.gd の定数をそのまま読む(ゲームの図形の絵と同じ大きさ・同じ色)。
# 1 単位 = ゲームの 10 px。絵はゲームの 2 倍の大きさで描く(拡大する車庫やタイトルでもぼけない)。
#   trolley-<車両>-<塗装>.png  5 台 × 塗装 5 = 25 枚。ゲームの Rect2(-56, -58, 112, 62)(原点はレール上)
#   <標的>.png                 crate・barrel・dummy・drum・wall・brick_piece。物の大きさ + 周り 2 px(原点は下辺中央)
#   rail.png                   線路の 1 区切り(枕木 1 本、横 24 px)。横に繰り返す。Rect2(0, -6, 24, 26)
#   panel.png                  奥の壁のコンクリートのパネル 1 枚(320×240、等倍)。縦横に繰り返す
#   promo-hero.png / promo-icon.png  README の見出しとアイコンの題材(背景は透明)
import math
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bmesh  # noqa: E402
import bpy  # noqa: E402
import blendkit as K  # noqa: E402

OUT = K.ARGS[0] if K.ARGS else "."
WHAT = K.ARGS[1] if len(K.ARGS) > 1 else "all"
os.makedirs(OUT, exist_ok=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCALE = 2  # 絵の px / ゲームの px


# ---- tuning.gd・palette.gd の const を読む(Vector2 → (x, y)、Rect2 → (x, y, w, h)、Color("#..") → "#..") ----
def _consts(path):
    text = open(path, encoding="utf-8").read()
    out = {}
    for m in re.finditer(r"^const (\w+)\s*(?::\s*[\w\[\]]+)?\s*=\s*", text, re.M):
        i = j = m.end()
        depth, in_str, buf = 0, False, []
        while j < len(text):
            c = text[j]
            if in_str:
                in_str = c != '"'
            elif c == '"':
                in_str = True
            elif c == "#":  # 注釈は行末まで飛ばす
                while j < len(text) and text[j] != "\n":
                    j += 1
                if depth == 0:
                    break
                continue
            elif c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
            elif c == "\n" and depth == 0:
                break
            buf.append(c)
            j += 1
        out[m.group(1)] = "".join(buf).strip()
    return out


class _Gd(dict):
    """1 つのファイルの const。そのファイルに無い名前は other(もう 1 つのファイル)から引く。"""
    def __init__(self, raw):
        super().__init__()
        self.raw = raw
        self.other = None

    def __missing__(self, k):
        if k not in self.raw:
            if self.other is not None and k in self.other.raw:
                return self.other[k]
            raise KeyError(k)
        e = self.raw[k]
        e = re.sub(r'Color\("(#\w+)"\)', r'"\1"', e)
        e = re.sub(r"\b(Vector2|Rect2)\(", "(", e)
        e = e.replace("true", "True").replace("false", "False")
        v = eval(e, {}, self)  # noqa: S307 (自分のリポジトリの定数だけ)
        self[k] = v
        return v


G = _Gd(_consts(os.path.join(ROOT, "scripts", "tuning.gd")))  # 寸法(Tuning)。色の名前は Palette から引く
G.other = _Gd(_consts(os.path.join(ROOT, "scripts", "palette.gd")))
G.other.other = G


def mix(a, b, t):
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(pa[k] + (pb[k] - pa[k]) * t):02x}" for k in range(3))


def rgb6(h):
    return h[:7]  # "#rrggbbaa" → "#rrggbb"


# ゲームの px(y は下向き)→ Blender の単位(z は上向き)
PX = 0.1


def P(x, y):
    return (x * PX, -y * PX)


def cam_rect(sc, rect, tilt=0.0, scale=SCALE):
    x, y, w, h = rect
    return K.ortho_cam(sc, w * PX, (round(w * scale), round(h * scale)), (P(x + w / 2, 0)[0], P(0, y + h / 2)[1]), tilt)


def link(o):
    bpy.context.collection.objects.link(o)
    return o


def prism(name, pts, y0, y1, mat, bevel=0.06, angle=35):
    """ゲームの px の多角形(正面の形)を、奥行き y0〜y1(単位)へ押し出した板。角を bevel で丸める。"""
    bm = bmesh.new()
    vs = [bm.verts.new((P(x, y)[0], y0, P(x, y)[1])) for x, y in pts]
    f = bm.faces.new(vs)
    ext = bmesh.ops.extrude_face_region(bm, geom=[f])
    bmesh.ops.translate(bm, vec=(0, y1 - y0, 0), verts=[e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = link(bpy.data.objects.new(name, me))
    o.data.materials.append(mat)
    if bevel:
        K.soften(o, bevel, 3, angle)
    return o


def lathe(name, profile, mat, loc=(0, 0, 0), n=48):
    """縦の軸のまわりに回した形。profile は [(半径, 高さ)](単位)を下から。"""
    bm = bmesh.new()
    rings = []
    for r, z in profile:
        rings.append([bm.verts.new((loc[0] + r * math.cos(2 * math.pi * k / n), loc[1] + r * math.sin(2 * math.pi * k / n), loc[2] + z))
                      for k in range(n)])
    for a, b in zip(rings, rings[1:]):
        for k in range(n):
            bm.faces.new((a[k], a[(k + 1) % n], b[(k + 1) % n], b[k]))
    bm.faces.new(rings[0][::-1])
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = link(bpy.data.objects.new(name, me))
    o.data.materials.append(mat)
    K.smooth(o, 50)
    return o


def box_px(name, rect, y0, y1, mat, r=0.04, seg=3):
    """ゲームの px の長方形 rect の正面で、奥行き y0〜y1 の角の丸い箱。"""
    x, y, w, h = rect
    c = P(x + w / 2, y + h / 2)
    return K.rbox(name, w * PX, h * PX, y1 - y0, min(r, w * PX / 2.1, h * PX / 2.1), (c[0], (y0 + y1) / 2, c[1]), mat, seg)


def _node_mix(nt, fac, a, b):
    m = nt.nodes.new("ShaderNodeMix")
    m.data_type = "RGBA"
    nt.links.new(fac, m.inputs[0])
    m.inputs[6].default_value = K.lin(a)
    m.inputs[7].default_value = K.lin(b)
    return m.outputs[2]


def stripes(name, a, b, width_px, rough=0.4, coat=0.3):
    """45 度の縞(警告のストライプ。ゲームの DrawUtil.stripes と同じ幅)。"""
    m = K.material(name, a, rough=rough, coat=coat)
    nt = m.node_tree
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    add = nt.nodes.new("ShaderNodeMath")
    add.operation = "SUBTRACT"
    nt.links.new(sep.outputs["X"], add.inputs[0])
    nt.links.new(sep.outputs["Z"], add.inputs[1])
    div = nt.nodes.new("ShaderNodeMath")
    div.operation = "DIVIDE"
    div.inputs[1].default_value = 2 * width_px * PX * math.sqrt(2)
    nt.links.new(add.outputs[0], div.inputs[0])
    fr = nt.nodes.new("ShaderNodeMath")
    fr.operation = "FRACT"
    nt.links.new(div.outputs[0], fr.inputs[0])
    gt = nt.nodes.new("ShaderNodeMath")
    gt.operation = "GREATER_THAN"
    gt.inputs[1].default_value = 0.5
    nt.links.new(fr.outputs[0], gt.inputs[0])
    nt.links.new(_node_mix(nt, gt.outputs[0], a, b), nt.nodes["Principled BSDF"].inputs["Base Color"])
    return m


def marker_mat(name):
    """試験用マーカー: 白の円を 4 つに分けて、右上と左下を墨(物の座標の x × z > 0)。"""
    m = K.material(name, rgb6(G["PAPER"]), rough=0.3, coat=0.5)
    nt = m.node_tree
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    nt.links.new(sep.outputs["X"], mul.inputs[0])
    nt.links.new(sep.outputs["Y"], mul.inputs[1])
    gt = nt.nodes.new("ShaderNodeMath")
    gt.operation = "GREATER_THAN"
    gt.inputs[1].default_value = 0.0
    nt.links.new(mul.outputs[0], gt.inputs[0])
    nt.links.new(_node_mix(nt, gt.outputs[0], rgb6(G["PAPER"]), rgb6(G["INK"])), nt.nodes["Principled BSDF"].inputs["Base Color"])
    return m


def grain(m, scale=(1.0, 1.0, 12.0), strength=0.25):
    """木目・板目(物の座標の 1 方向に伸ばした雑音の凹凸)。"""
    nt = m.node_tree
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = scale
    nt.links.new(tc.outputs["Object"], mp.inputs[0])
    tex = nt.nodes.new("ShaderNodeTexNoise")
    tex.inputs["Scale"].default_value = 3.0
    tex.inputs["Detail"].default_value = 6.0
    nt.links.new(mp.outputs[0], tex.inputs["Vector"])
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = strength
    bp.inputs["Distance"].default_value = 0.02
    nt.links.new(tex.outputs["Fac"], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], nt.nodes["Principled BSDF"].inputs["Normal"])
    return m


def marker(name, c_px, y, r_px=None):
    r = (r_px or G["DUMMY_MARKER_R"]) * PX
    c = P(*c_px)
    o = K.cyl(name, r, 0.04, (c[0], y, c[1]), (90, 0, 0), marker_mat(name), verts=32)
    o.location = (c[0], y, c[1])  # マーカーの材質は物の座標で 4 つに分ける(原点が円の中心)
    return o


def stage(samples=64, tilt=8.0):
    sc = K.reset(samples)
    K.world(sc, "#6d6a63", "#1b1a17", 0.7)
    K.studio(3.0, 0.9, "#fff1cf")
    return sc


# ---- 車両(Trolley.draw_body と同じ形・同じ色の組) ----
TUB = (-0.25, 2.6)  # 桶の奥行き(単位)。正面が -0.25


def wheels():
    ink = K.material("wheel", rgb6(G["INK"]), rough=0.35, metallic=0.6)
    hub = K.material("hub", rgb6(G["PAPER"]), rough=0.3, metallic=0.5)
    wy = -(G["TROLLEY_WHEEL_R"] + G["RAIL_WIDTH"] * 0.5)
    for wx in (-G["TROLLEY_WHEEL_X"], G["TROLLEY_WHEEL_X"]):
        c = P(wx, wy)
        for yy in (-0.55, 2.9):
            K.cyl(f"w{wx}{yy}", G["TROLLEY_WHEEL_R"] * PX, 0.45, (c[0], yy, c[1]), (90, 0, 0), ink, bevel=0.06)
        K.cyl(f"h{wx}", G["TROLLEY_HUB_R"] * PX, 0.2, (c[0], -0.82, c[1]), (90, 0, 0), hub, bevel=0.03)
        K.cyl(f"axle{wx}", 0.12, 3.6, (c[0], 1.2, c[1]), (90, 0, 0), ink)


def tub(pts, body, inner_hex="#151412"):
    """桶(正面の形 pts を奥へ押し出し、上の口を暗くする)。"""
    prism("tub", pts, *TUB, body, bevel=0.12)
    top = min(p[1] for p in pts)
    xs = [p[0] for p in pts if abs(p[1] - top) < 1.0]
    inner = K.material("inner", inner_hex, rough=0.8)
    prism("mouth", [(min(xs) + 3, top - 0.3), (max(xs) - 3, top - 0.3), (max(xs) - 3, top + 2), (min(xs) + 3, top + 2)],
          TUB[0] + 0.35, TUB[1] - 0.35, inner, bevel=0.0)


def body_mat(p, rough=0.32, metallic=0.25):
    m = K.material("body", mix(rgb6(p["body"][0]), rgb6(p["body"][1]), 0.22), rough=rough, metallic=metallic, coat=0.35)
    K.bump(m, scale=9.0, strength=0.05)
    return m


def front_strip(name, rect, mat, y=None):
    x, yy, w, h = rect
    return box_px(name, rect, (y if y is not None else TUB[0]) - 0.1, TUB[0] + 0.15, mat, r=0.03)


def trolley_standard(p):
    hw_t, hw_b = G["TROLLEY_TOP_W"] * 0.5, G["TROLLEY_BOTTOM_W"] * 0.5
    wy = -(G["TROLLEY_WHEEL_R"] + G["RAIL_WIDTH"] * 0.5)
    tub([(-hw_t, -G["TROLLEY_H"]), (hw_t, -G["TROLLEY_H"]), (hw_b, wy), (-hw_b, wy)], body_mat(p))
    band_y = (-G["TROLLEY_H"] + wy - G["TROLLEY_BAND_H"]) * 0.5
    front_strip("band", (-hw_b + 1, band_y, hw_b * 2 - 2, G["TROLLEY_BAND_H"]), stripes("hz", rgb6(p["trim"]), rgb6(G["INK"]), G["STRIPE_W"]))
    det = K.material("rivet", rgb6(p["detail"]), rough=0.25, metallic=0.6)
    for r in G["TROLLEY_RIVETS"]:
        c = P(*r)
        K.ball(f"rv{r}", G["TROLLEY_RIVET_R"] * PX * 1.2, (c[0], TUB[0] - 0.02, c[1]), (1, 0.5, 1), det, seg=16)


def trolley_heavy(p):
    body = [tuple(v) for v in G["HEAVY_BODY"]]
    tub(body, body_mat(p, rough=0.45, metallic=0.35))
    lip_y = -G["TROLLEY_H"] + G["HEAVY_LIP_H"]
    lip = [(-44, -48), (44, -48), (48, -44), (48, lip_y), (-48, lip_y), (-48, -44)]
    prism("lip", lip, TUB[0] - 0.18, TUB[1] + 0.1, K.material("lip", rgb6(p["trim"]), rough=0.4, metallic=0.4, coat=0.2), bevel=0.08)
    seam = K.material("seam", rgb6(G["HEAVY_SEAM"]), rough=0.7)
    for x in G["HEAVY_SEAM_X"]:
        box_px(f"seam{x}", (x - 1, lip_y, 2, -12 - lip_y), TUB[0] - 0.06, TUB[0] + 0.1, seam, r=0.0)
    det = K.material("rivet", rgb6(p["detail"]), rough=0.25, metallic=0.6)
    for y in G["HEAVY_RIVET_ROWS"]:
        for x in G["HEAVY_RIVET_X"]:
            c = P(x, y)
            K.ball(f"rv{x}{y}", G["HEAVY_RIVET_R"] * PX * 1.1, (c[0], (TUB[0] - 0.2) if y < lip_y else (TUB[0] - 0.02), c[1]), (1, 0.5, 1), det, seg=16)


def trolley_light(p):
    body = [tuple(v) for v in G["LIGHT_BODY"]]
    tub(body, body_mat(p, rough=0.22, metallic=0.55))
    ink = K.material("handrail", rgb6(G["INK"]), rough=0.3, metallic=0.6)
    rail = [tuple(v) for v in G["LIGHT_RAIL"]]
    r = G["LIGHT_RAIL_W"] * 0.5 * PX
    for yy in (0.0, 2.3):
        K.tube(f"rail{yy}", [(P(*q)[0], yy, P(*q)[1]) for q in rail], [r] * len(rail), ink, res=4)
        for x in G["LIGHT_POSTS"]:
            K.tube(f"post{x}{yy}", [(P(x, rail[1][1])[0], yy, P(x, rail[1][1])[1]), (P(x, rail[0][1])[0], yy, P(x, rail[0][1])[1])], [r, r], ink, res=4)
    sx, sy, sw, sh = G["LIGHT_STRIPE"]
    front_strip("stripe", (sx + 4, sy, sw - 8, sh), K.material("stripe", rgb6(p["trim"]), rough=0.35, coat=0.4))
    hole = K.material("hole", rgb6(p["detail"]), rough=0.6)
    rim = K.material("holerim", rgb6(G["INK"]), rough=0.4, metallic=0.5)
    for h in G["LIGHT_HOLES"]:
        c = P(*h)
        K.cyl(f"hole{h}", G["LIGHT_HOLE_R"] * PX, 0.1, (c[0], TUB[0] - 0.02, c[1]), (90, 0, 0), hole, verts=32)
        K.torus(f"holer{h}", G["LIGHT_HOLE_R"] * PX, 0.06, (c[0], TUB[0] - 0.06, c[1]), (90, 0, 0), rim)


def trolley_blast(p):
    stick = K.material("stick", rgb6(G["BLAST_STICK"]), rough=0.5, sss=0.1)
    for x, y, w, h in G["BLAST_STICKS"]:
        c = P(x + w / 2, y + h / 2)
        K.cyl(f"stick{x}", w * 0.5 * PX, h * PX, (c[0], 1.0, c[1]), (0, 0, 0), stick, verts=24, bevel=0.03)
    tx, ty, tw, th = G["BLAST_TIE"]
    box_px("tie", (tx, ty, tw, th), 0.55, 1.45, K.material("tie", rgb6(G["HAZARD"]), rough=0.4))
    fuse = [tuple(v) for v in G["BLAST_FUSE"]]
    K.tube("fuse", [(P(*q)[0], 1.0, P(*q)[1]) for q in fuse], [0.06] * len(fuse), K.material("fuse", rgb6(G["INK"]), rough=0.7), res=3)
    end = P(*fuse[-1])
    K.ball("spark", G["BLAST_SPARK_R"] * PX * 1.3, (end[0], 1.0, end[1]), mat=K.material("spark", rgb6(G["FX_SPARK"]), emit=6.0), seg=16)
    body = [tuple(v) for v in G["BLAST_BODY"]]
    tub(body, body_mat(p, rough=0.3, metallic=0.1))
    inset = (body[1][0] - body[2][0]) * G["BLAST_BAND_H"] / (body[2][1] - body[1][1])
    band = [(body[0][0] + inset * 0.2, body[0][1] + 0.6), (body[1][0] - inset * 0.2, body[1][1] + 0.6),
            (body[1][0] - inset, body[1][1] + G["BLAST_BAND_H"]), (body[0][0] + inset, body[0][1] + G["BLAST_BAND_H"])]
    prism("band", band, TUB[0] - 0.08, TUB[0] + 0.2, stripes("hz", rgb6(p["trim"]), rgb6(G["INK"]), G["STRIPE_W"]), bevel=0.02)
    c, r = G["BLAST_SIGN"], G["BLAST_SIGN_R"]
    sign = [(c[0], c[1] - r), (c[0] + r, c[1]), (c[0], c[1] + r), (c[0] - r, c[1])]
    prism("sign", sign, TUB[0] - 0.12, TUB[0] + 0.1, K.material("sign", rgb6(p["detail"]), rough=0.3, coat=0.5), bevel=0.03)
    ink = K.material("mark", rgb6(G["INK"]), rough=0.4)
    mk = G["BLAST_SIGN_MARK"]
    box_px("bar", (c[0] - 1, c[1] + mk[0], 2, mk[1] - mk[0]), TUB[0] - 0.17, TUB[0] - 0.08, ink, r=0.0)
    d = P(c[0], c[1] + G["BLAST_SIGN_DOT_Y"])
    K.cyl("dot", 0.12, 0.1, (d[0], TUB[0] - 0.13, d[1]), (90, 0, 0), ink, verts=16)


def trolley_prototype(p):
    body = [tuple(v) for v in G["PROTO_BODY"]]
    prism("shell", body, *TUB, body_mat(p, rough=0.18, metallic=0.05), bevel=0.35, angle=20)
    sx, sy, sw, sh = G["PROTO_STRIPE"]
    front_strip("stripe", (sx + 3, sy, sw - 6, sh), K.material("stripe", rgb6(p["trim"]), rough=0.3, coat=0.5), y=TUB[0] - 0.12)
    visor = [tuple(v) for v in G["PROTO_VISOR"]]
    prism("visor", visor, TUB[0] - 0.2, TUB[0] + 0.3, K.material("visor", rgb6(p["detail"]), rough=0.05, coat=1.0, metallic=0.2), bevel=0.08)
    marker("marker", tuple(G["PROTO_MARKER"]), TUB[0] - 0.12)


TROLLEYS = {"standard": trolley_standard, "heavy": trolley_heavy, "light": trolley_light, "blast": trolley_blast,
            "prototype": trolley_prototype}
TROLLEY_RECT = (-56, -58, 112, 62)


def render_trolleys():
    for tid, fn in TROLLEYS.items():
        for k, p in enumerate(G["TROLLEY_PAINTS"][tid]):
            sc = stage()
            fn(p)
            wheels()
            cam_rect(sc, TROLLEY_RECT, tilt=8.0)
            K.render(sc, f"{OUT}/trolley-{tid}-{k}.png")


# ---- 標的(Target.draw_shape と同じ大きさ。原点は下辺中央) ----
def target_rect(kind):
    w, h = G["TARGET_SIZE"][kind]
    return (-w / 2 - 2, -h - 2, w + 4, h + 4)


def crate():
    w, h = G["TARGET_SIZE"]["crate"]
    wood = grain(K.material("wood", mix(rgb6(G["WOOD_LIGHT"]), rgb6(G["WOOD_SHADE"]), 0.55), rough=0.75), (1.0, 1.0, 14.0), 0.3)
    K.rbox("box", w * PX, h * PX, w * PX, 0.05, (0, w * PX / 2, h * PX / 2), wood, seg=3)
    seam = K.material("seam", rgb6(G["WOOD_SEAM"]), rough=0.9)
    for k in range(1, G["CRATE_PLANKS"]):
        y = -h + h * k / G["CRATE_PLANKS"]
        box_px(f"seam{k}", (-w / 2 + 1, y - 0.8, w - 2, 1.6), -0.04, 0.05, seam, r=0.0)
    brace = grain(K.material("brace", rgb6(G["WOOD_BRACE_EDGE"]), rough=0.7), (14.0, 1.0, 1.0), 0.3)
    ins = G["CRATE_BRACE_INSET"]
    bw = 6.0  # 枠の板の幅(px)
    for r in ((-w / 2, -h, w, bw), (-w / 2, -bw, w, bw), (-w / 2, -h, bw, h), (w / 2 - bw, -h, bw, h)):
        box_px(f"frame{r}", r, -0.22, 0.1, brace, r=0.06)
    ln = math.hypot(w - 2 * bw, h - 2 * bw)
    for s, yy in ((1, -0.07), (-1, -0.12)):  # 筋交い 2 本(×。手前の 1 本が上に重なる)
        o = K.rbox(f"diag{s}", ln * PX, G["CRATE_BRACE_W"] * 1.5 * PX, 0.3, 0.05, (0, yy, h * PX / 2), brace, seg=3)
        o.rotation_euler = (0, -s * math.atan2(h - 2 * bw, w - 2 * bw), 0)
    nail = K.material("nail", rgb6(G["INK"]), rough=0.3, metallic=0.7)
    for x, y in ((-w / 2 + ins, -h + ins), (w / 2 - ins, -h + ins), (-w / 2 + ins, -ins), (w / 2 - ins, -ins)):
        c = P(x, y)
        K.ball(f"nail{x}{y}", G["CRATE_NAIL_R"] * PX * 1.2, (c[0], -0.24, c[1]), (1, 0.5, 1), nail, seg=12)


def barrel():
    w, h = G["TARGET_SIZE"]["barrel"]
    r0, H = w * 0.5 * PX, h * PX
    prof = [(r0 * (0.86 + 0.14 * math.sin(math.pi * k / 12)), H * k / 12) for k in range(13)]
    prof = [(r0 * 0.8, 0.0)] + prof + [(r0 * 0.8, H)]
    wood = K.material("staves", mix(rgb6(G["BARREL_STOPS"][2]), rgb6(G["BARREL_STOPS"][3]), 0.4), rough=0.6)
    nt = wood.node_tree
    tc = nt.nodes.new("ShaderNodeTexCoord")
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "X"
    wave.inputs["Scale"].default_value = 1.6
    wave.inputs["Distortion"].default_value = 0.6
    nt.links.new(tc.outputs["Object"], wave.inputs["Vector"])
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.35
    nt.links.new(wave.outputs["Fac"], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], nt.nodes["Principled BSDF"].inputs["Normal"])
    lathe("barrel", prof, wood, (0, r0, 0))
    hoop = K.material("hoop", rgb6(G["HOOP_STOPS"][1]), rough=0.35, metallic=0.85)
    for y in G["BARREL_BAND_Y"]:
        z = y * PX
        rr = r0 * (0.86 + 0.14 * math.sin(math.pi * z / H))
        o = lathe(f"hoop{y}", [(rr + 0.02, z - 0.3), (rr + 0.1, z - 0.25), (rr + 0.1, z + 0.25), (rr + 0.02, z + 0.3)], hoop, (0, r0, 0))
        o.name = f"hoop{y}"


def dummy():
    plastic = K.material("plastic", rgb6(G["HAZARD"]), rough=0.28, coat=0.6, sss=0.05)
    for i, limb in enumerate(G["DUMMY_LIMBS"]):
        box_px(f"limb{i}", limb, -0.2 if i < 2 else -0.5, 0.9 if i < 2 else 0.7, plastic, r=0.18)
    box_px("torso", G["DUMMY_TORSO"], -0.75, 0.75, plastic, r=0.32)
    box_px("belt", G["DUMMY_BELT"], -0.82, 0.82, K.material("belt", rgb6(G["INK"]), rough=0.5), r=0.12)
    hc = P(*G["DUMMY_HEAD"])
    K.ball("head", G["DUMMY_HEAD_R"] * PX, (hc[0], 0, hc[1]), (1, 0.95, 1.02), plastic)
    K.cyl("neck", 0.3, 0.5, (hc[0], 0, hc[1] - 0.95), (0, 0, 0), plastic)
    marker("m_head", tuple(G["DUMMY_MARKERS"][0]), -G["DUMMY_HEAD_R"] * PX * 0.93)
    marker("m_chest", tuple(G["DUMMY_MARKERS"][1]), -0.78)


def drum():
    w, h = G["TARGET_SIZE"]["drum"]
    r0, H = w * 0.5 * PX, h * PX
    paint = K.material("paint", rgb6(G["DRUM_STOPS"][2]), rough=0.25, coat=0.7, metallic=0.15)
    rims = [y * PX for y in G["DRUM_RIM_Y"]]
    prof = [(r0 * 0.92, 0.0), (r0, 0.08)]
    for z in rims + [H / 2 - 0.55, H / 2 + 0.55]:
        prof += [(r0, z - 0.12), (r0 * 1.035, z), (r0, z + 0.12)]
    prof += [(r0, H - 0.08), (r0 * 0.92, H)]
    prof.sort(key=lambda t: t[1])
    lathe("drum", prof, paint, (0, r0, 0))
    bh = G["DRUM_BAND_H"] * PX
    band = K.material("band", rgb6(G["HAZARD"]), rough=0.3, coat=0.6)
    lathe("band", [(r0 + 0.02, H / 2 - bh / 2), (r0 + 0.05, H / 2 - bh / 2 + 0.05), (r0 + 0.05, H / 2 + bh / 2 - 0.05),
                   (r0 + 0.02, H / 2 + bh / 2)], band, (0, r0, 0))
    ink = K.material("ink", rgb6(G["INK"]), rough=0.4)
    hh, hw = G["DRUM_SIGN_H"] * 0.5 * PX, G["DRUM_SIGN_HALF_W"] * PX
    cz = H / 2
    tri = [(0, cz + hh), (hw, cz - hh), (-hw, cz - hh), (0, cz + hh)]
    for a, b in zip(tri, tri[1:]):  # 警告の三角の縁(3 本の棒)
        o = K.rbox(f"sign{a}", math.dist(a, b) + 0.1, 0.16, 0.1, 0.04, ((a[0] + b[0]) / 2, -0.1, (a[1] + b[1]) / 2), ink, seg=2)
        o.rotation_euler = (0, -math.atan2(b[1] - a[1], b[0] - a[0]), 0)
    K.ball("signdot", 0.09, (0, -0.1, cz - hh * 0.55), (1, 0.5, 1), ink, seg=12)
    K.rbox("signbar", 0.13, hh * 0.8, 0.1, 0.04, (0, -0.1, cz + hh * 0.05), ink, seg=2)


def wall():
    w, h = G["TARGET_SIZE"]["wall"]
    K.rbox("mortar", w * PX, h * PX, 0.8, 0.02, (0, 0.5, h * PX / 2), K.material("mortar", rgb6(G["MORTAR_DEEP"]), rough=0.95), seg=2)
    rng = random.Random(G["BRICK_SEED"])
    tones = [rgb6(c) for c in G["BRICK_TONES"]]
    mats = []
    for i, t in enumerate(tones):
        m = K.material(f"brick{i}", t, rough=0.85)
        K.bump(m, scale=18.0, strength=0.4, detail=6.0)
        mats.append(m)
    half = G["MORTAR_W"] * 0.5
    rect_x, rect_y = -w / 2, -h
    for i in range(int(h / G["BRICK_ROW_H"])):
        top = rect_y + G["BRICK_ROW_H"] * i
        xs = [rect_x, rect_x + w] if i % 2 else [rect_x, 0.0, rect_x + w]
        for k in range(len(xs) - 1):
            r = (xs[k] + half, top + half, xs[k + 1] - xs[k] - G["MORTAR_W"], G["BRICK_ROW_H"] - G["MORTAR_W"])
            o = box_px(f"b{i}_{k}", r, -0.25 + rng.uniform(-0.04, 0.04), 0.6, mats[rng.randrange(len(mats))], r=0.12)
            o.rotation_euler = (0, math.radians(rng.uniform(-1.5, 1.5)), 0)


def brick_piece():
    w, h = G["TARGET_SIZE"]["brick_piece"]
    m = K.material("brick", rgb6(G["BRICK_TONES"][0]), rough=0.85)
    K.bump(m, scale=18.0, strength=0.45, detail=6.0)
    o = K.rbox("piece", w * PX * 0.94, h * PX * 0.94, 1.0, 0.14, (0, 0, h * PX / 2), m, seg=3)
    o.rotation_euler = (math.radians(6), math.radians(4), 0)


TARGETS = {"crate": crate, "barrel": barrel, "dummy": dummy, "drum": drum, "wall": wall, "brick_piece": brick_piece}


def render_targets():
    for kind, fn in TARGETS.items():
        sc = stage()
        fn()
        cam_rect(sc, target_rect(kind), tilt=6.0)
        K.render(sc, f"{OUT}/{kind}.png")


# ---- 線路の 1 区切り(枕木 1 本)。並べて継ぎ目が出ないよう、光は sun_light、レールは絵の外まで伸ばす ----
RAIL_RECT = (0, -6, 24, 26)


def rail_tile():
    sc = K.reset(64)
    K.world(sc, "#6d6a63", "#1b1a17", 0.6)
    K.sun_light(3.2)
    K.sun_light(1.6, (-10, 0, 0), "#fff1cf")
    steel = K.material("steel", rgb6(G["STEEL"]), rough=0.35, metallic=0.7)
    rw = G["RAIL_WIDTH"]
    K.rbox("rail", 12.0, rw * PX, 0.7, 0.08, (0, -0.2, 0), steel, seg=3)
    K.rbox("foot", 12.0, rw * 0.35 * PX, 1.1, 0.03, (0, 0.0, -(rw * 0.5 + 1.0) * PX), steel, seg=2)
    wood = grain(K.material("sleeper", rgb6(G["SLEEPER"]), rough=0.85), (12.0, 1.0, 1.0), 0.35)
    sx = G["SLEEPER_ON"] * 0.5
    c = P(sx, G["SLEEPER_DROP"])
    K.rbox("sleeper", G["SLEEPER_ON"] * PX, G["SLEEPER_W"] * PX, 2.2, 0.06, (c[0], 0.6, c[1]), wood, seg=3)
    cam_rect(sc, RAIL_RECT)
    K.render(sc, f"{OUT}/rail.png")


# ---- 奥の壁のパネル(320×240 の 1 枚、等倍)。縁を丸めた板なので、並べると継ぎ目が溝になる ----
def panel():
    pw, ph = G["PANEL_W"], G["PANEL_H"]
    sc = K.reset(64)
    sc.render.film_transparent = False
    K.world(sc, "#e8e2d6", "#3a3731", 0.5)
    K.sun_light(3.0, (35, 0, -28))
    m = K.material("concrete", rgb6(G["WALL_STOPS"][1]), rough=0.92)
    K.bump(m, scale=3.0, strength=0.35, detail=10.0)
    K.rbox("seam", pw * PX * 3, ph * PX * 3, 0.2, 0.0, (pw * PX / 2, 0.6, ph * PX / 2), K.material("gap", rgb6(G["WALL_SEAM"]), rough=0.95))
    K.rbox("panel", pw * PX - 0.12, ph * PX - 0.12, 1.0, 0.32, (pw * PX / 2, 0, ph * PX / 2), m, seg=4)
    bolt = K.material("bolt", rgb6(G["WALL_BOLT"]), rough=0.4, metallic=0.6)
    ins = G["PANEL_BOLT_INSET"]
    for x in (ins, pw - ins):
        K.cyl(f"bolt{x}", G["PANEL_BOLT_R"] * PX * 2.0, 0.3, (x * PX, -0.55, ins * PX), (90, 0, 0), bolt, verts=6, bevel=0.03)
    K.ortho_cam(sc, pw * PX, (int(pw), int(ph)), (pw * PX / 2, ph * PX / 2))
    K.render(sc, f"{OUT}/panel.png")


# ---- README の見出しとアイコンの題材(blendkit の hero_scene の構図) ----
def group(name, fn):
    """fn が作った物をまとめる空の親(位置・向きを後から付ける)。"""
    pre = set(bpy.data.objects)
    fn()
    piv = link(bpy.data.objects.new(name, None))
    for o in set(bpy.data.objects) - pre - {piv}:
        if o.parent is None:
            o.parent = piv
    return piv


def track(x0, x1):
    steel = K.material("steel", rgb6(G["STEEL"]), rough=0.35, metallic=0.7)
    wood = grain(K.material("sleeper", rgb6(G["SLEEPER"]), rough=0.85), (12.0, 1.0, 1.0), 0.35)
    for yy in (-0.3, 2.9):
        K.rbox(f"rail{yy}", x1 - x0, 0.6, 0.6, 0.08, ((x0 + x1) / 2, yy, 0), steel)
    for k in range(int((x1 - x0) / 2.4)):
        K.rbox(f"sl{k}", 0.6, 1.2, 4.4, 0.06, (x0 + 1.2 + k * 2.4, 1.3, -0.7), wood, seg=2)


def promo():
    # ゲームと同じ寸法(1 単位 = 10 px)で組んで、親ごと hero_scene の大きさへ縮める
    for kind in ("hero", "icon"):
        sc = K.hero_scene(kind, accent=rgb6(G["HAZARD"]))
        flying = ((("crate", crate, (7.0, 0, 6.0), (0, 28, 8)), ("dummy", dummy, (10.5, 2, 9.5), (10, -55, 12)),
                   ("crate2", crate, (13.5, -1, 1.5), (0, -18, -10))) if kind == "hero" else
                  (("crate", crate, (7.5, 0, 4.5), (0, 28, 8)),))
        def scene():  # noqa: E306
            track(-7, 20) if kind == "hero" else track(-12, 14)
            trolley_standard(G["TROLLEY_PAINTS"]["standard"][0])
            wheels()
            for name, fn, at, rot in flying:
                piv = group(name, fn)
                piv.location = at
                piv.rotation_euler = [math.radians(a) for a in rot]
        root = group("root", scene)
        s = 0.18 if kind == "hero" else 0.22
        root.scale = (s, s, s)
        root.rotation_euler = (0, 0, math.radians(-20))
        root.location = (-0.3 if kind == "hero" else -0.55, 0, 1.3 * s)
        K.render(sc, f"{OUT}/promo-{kind}.png")


if WHAT in ("game", "all"):
    render_trolleys()
    render_targets()
if WHAT in ("game", "all", "rail"):
    rail_tile()
if WHAT in ("game", "all", "panel"):
    panel()
if WHAT in ("promo", "all"):
    promo()
if WHAT in TARGETS:
    sc = stage()
    TARGETS[WHAT]()
    cam_rect(sc, target_rect(WHAT), tilt=6.0)
    K.render(sc, f"{OUT}/{WHAT}.png")
if WHAT in TROLLEYS:
    sc = stage()
    TROLLEYS[WHAT](G["TROLLEY_PAINTS"][WHAT][0])
    wheels()
    cam_rect(sc, TROLLEY_RECT, tilt=8.0)
    K.render(sc, f"{OUT}/trolley-{WHAT}-0.png")
