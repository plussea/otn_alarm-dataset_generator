# -*- coding: utf-8 -*-
"""生成「光网络故障定位难点」一页 PPT：真实拓扑故障传播图 + 跨层穿透图 + PPTX 组装。"""
import sys, os, json

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
sys.path.insert(0, os.path.join(BASE, ".deps"))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from matplotlib.lines import Line2D

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

NAVY = "#2E5A88"
RED = "#C0392B"
BLUE = "#1F77B4"
ORANGE = "#E67E22"
GRAY_EDGE = "#C9D2DC"

ASSETS = os.path.join(BASE, "assets")
os.makedirs(ASSETS, exist_ok=True)

# ---------------------------------------------------------------- 拓扑故障图
with open(os.path.join(ROOT, "data", "topology", "Topology_mesh12_1.json"), encoding="utf-8") as f:
    topo = json.load(f)

G = nx.Graph()
G.add_nodes_from(topo["nodes"])
G.add_edges_from([tuple(e) for e in topo["edges"]])

path = ["N4", "N3", "N1", "N2", "N7", "N9"]          # 受影响光路
cut = ("N1", "N2")                                   # 断纤跨段 L002
path_edges = list(zip(path[:-1], path[1:]))
downstream = {"N2", "N7", "N9"}                      # 下游告警网元
upstream_bdi = {"N1"}                                # 上游 BDI 回传

pos = nx.kamada_kawai_layout(G)

fig, ax = plt.subplots(figsize=(8.8, 4.35), dpi=200)
ax.axis("off")

# 普通光纤段
normal_edges = [e for e in G.edges() if e not in path_edges and (e[1], e[0]) not in path_edges]
nx.draw_networkx_edges(G, pos, edgelist=normal_edges, edge_color=GRAY_EDGE, width=1.6, ax=ax)

# 受影响光路（橙色）
nx.draw_networkx_edges(G, pos, edgelist=path_edges, edge_color=ORANGE, width=3.2, ax=ax)

# 断纤点：红色粗线 + X
x1, y1 = pos[cut[0]]
x2, y2 = pos[cut[1]]
mx, my = (x1 + x2) / 2, (y1 + y2) / 2
ax.plot([x1, x2], [y1, y2], color=RED, lw=3.2, linestyle=(0, (4, 3)), zorder=4)
ax.scatter([mx], [my], marker="x", s=260, c=RED, linewidths=3.5, zorder=6)
ax.annotate("L002 断纤（根因）", (mx, my), xytext=(mx - 0.22, my - 0.16),
            fontsize=10.5, fontweight="bold", color=RED, ha="center")

# 节点
plain = [n for n in G.nodes() if n not in downstream and n not in upstream_bdi]
nx.draw_networkx_nodes(G, pos, nodelist=plain, node_color=NAVY, node_size=430,
                       edgecolors="white", linewidths=1.5, ax=ax)
nx.draw_networkx_nodes(G, pos, nodelist=list(downstream), node_color=RED, node_size=520,
                       edgecolors="white", linewidths=1.5, ax=ax)
nx.draw_networkx_nodes(G, pos, nodelist=list(upstream_bdi), node_color=BLUE, node_size=520,
                       edgecolors="white", linewidths=1.5, ax=ax)
nx.draw_networkx_labels(G, pos, font_size=8.5, font_color="white", font_weight="bold", ax=ax)

# 告警标签（位置按布局微调）
def badge(node, text, dx, dy, color):
    x, y = pos[node]
    ax.annotate(text, (x, y), xytext=(x + dx, y + dy), fontsize=8.5, color=color,
                fontweight="bold", ha="center", va="center", zorder=7,
                bbox=dict(boxstyle="round,pad=0.28", fc="white", ec=color, lw=1.3))

badge("N2", "LOS ×2",      0.13,  0.10, RED)
badge("N7", "AIS ×9",      0.14, -0.11, RED)
badge("N9", "ODU-AIS ×8",  0.01, -0.11, RED)
badge("N1", "BDI 回传 ×4", -0.01, 0.14, BLUE)

# 信号方向箭头
sx, sy = pos["N3"]
tx, ty = pos["N1"]
ax.add_patch(FancyArrowPatch((sx + (tx - sx) * 0.30, sy + (ty - sy) * 0.30 + 0.03),
                             (sx + (tx - sx) * 0.62, sy + (ty - sy) * 0.62 + 0.03),
                             arrowstyle="-|>", mutation_scale=14, color=ORANGE, lw=2, zorder=5))
ax.text(sx + (tx - sx) * 0.26, sy + (ty - sy) * 0.26 - 0.075, "信号方向",
        fontsize=8, color=ORANGE, ha="center", fontweight="bold")

# 结论标注
ax.text(0.015, 0.985, "1 个根因 → 4 个网元 · 23 条衍生告警",
        transform=ax.transAxes, fontsize=12.5, fontweight="bold", color=RED,
        ha="left", va="top",
        bbox=dict(boxstyle="round,pad=0.4", fc="#FDECEA", ec=RED, lw=1.2))

legend = ax.legend(handles=[
    Line2D([0], [0], color=GRAY_EDGE, lw=1.6, label="普通光纤段"),
    Line2D([0], [0], color=ORANGE, lw=3, label="受影响光路"),
    Line2D([0], [0], color=RED, lw=2.5, ls="--", marker="x", markersize=8, label="断纤点"),
    Line2D([0], [0], marker="s", color="none", markerfacecolor="white",
           markeredgecolor=RED, markersize=9, label="下游告警（LOS/AIS）"),
    Line2D([0], [0], marker="s", color="none", markerfacecolor="white",
           markeredgecolor=BLUE, markersize=9, label="上游回传（BDI）"),
], loc="lower center", bbox_to_anchor=(0.62, -0.01), ncol=3, fontsize=7.5,
   framealpha=0.95, edgecolor="#D9DEEA",
   handletextpad=0.4, borderpad=0.5, labelspacing=0.4, columnspacing=0.9)

ax.margins(0.12)
fig.tight_layout(pad=0.3)
topo_png = os.path.join(ASSETS, "topo_fault.png")
fig.savefig(topo_png, bbox_inches="tight", facecolor="white")
plt.close(fig)
print("saved", topo_png)

# ---------------------------------------------------------------- 跨层穿透图
layers = ["光纤段\n(物理层)", "OMS\n复用段", "OCh\n光通道", "OTUk\n再生段", "ODUk\n通道", "客户\n业务层"]
alarms = ["LOS · 光功率↓", "OTS-AIS · OMS-AIS", "OCh-LOS · OCI",
          "LOF · OTU-AIS", "ODU-AIS · ODU-BDI", "业务中断 · SSF"]

fig, ax = plt.subplots(figsize=(12.6, 0.92), dpi=200)
ax.set_xlim(0, 12.6); ax.set_ylim(0, 0.92); ax.axis("off")

bw, bh, y0 = 1.62, 0.34, 0.44
xs = [0.25 + i * 2.06 for i in range(6)]
for i, (x, name, alm) in enumerate(zip(xs, layers, alarms)):
    first = i == 0
    box = FancyBboxPatch((x, y0), bw, bh, boxstyle="round,pad=0.03,rounding_size=0.08",
                         fc="#FDECEA" if first else "#EEF2F8",
                         ec=RED if first else NAVY, lw=1.6)
    ax.add_patch(box)
    ax.text(x + bw / 2, y0 + bh / 2, name, ha="center", va="center",
            fontsize=10, fontweight="bold", color=RED if first else NAVY)
    ax.text(x + bw / 2, 0.27, alm, ha="center", va="center", fontsize=7.8,
            color=RED, fontweight="bold")
    if i < 5:
        ax.add_patch(FancyArrowPatch((x + bw + 0.06, y0 + bh / 2), (x + 2.06 - 0.06, y0 + bh / 2),
                                     arrowstyle="-|>", mutation_scale=15, color=NAVY, lw=1.8))

# 断纤标记 + 穿透方向箭头
ax.scatter([xs[0] + bw / 2], [0.86], marker="x", s=150, c=RED, linewidths=2.8)
ax.text(xs[0] + bw / 2 + 0.32, 0.86, "断纤", fontsize=8.5, color=RED,
        fontweight="bold", va="center")
ax.add_patch(FancyArrowPatch((xs[0] + 0.2, 0.07), (xs[5] + bw - 0.2, 0.07),
                             arrowstyle="-|>", mutation_scale=18, color=RED, lw=2.6,
                             alpha=0.85))

fig.tight_layout(pad=0.15)
strip_png = os.path.join(ASSETS, "layer_strip.png")
fig.savefig(strip_png, bbox_inches="tight", facecolor="white")
plt.close(fig)
print("saved", strip_png)

# ---------------------------------------------------------------- PPTX 组装
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn

C_NAVY = RGBColor(0x1F, 0x38, 0x64)
C_RED = RGBColor(0xC0, 0x39, 0x2B)
C_GRAY = RGBColor(0x59, 0x59, 0x59)
C_CARD = RGBColor(0xF4, 0xF6, 0xFB)
C_CARD_LINE = RGBColor(0xD9, 0xDE, 0xEA)
FONT = "微软雅黑"

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
slide = prs.slides.add_slide(prs.slide_layouts[6])


def style_run(run, size, bold=False, color=C_GRAY):
    f = run.font
    f.name = FONT
    f.size = Pt(size)
    f.bold = bold
    f.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    ea = rPr.makeelement(qn("a:ea"), {"typeface": FONT})
    rPr.append(ea)


def textbox(x, y, w, h, lines, align=PP_ALIGN.LEFT):
    """lines: list of (text, size, bold, color) 或 (text, size, bold, color, space_after)"""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, item in enumerate(lines):
        text, size, bold, color = item[:4]
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        if len(item) > 4:
            p.space_after = Pt(item[4])
        style_run(p.add_run(), size, bold, color)
        p.runs[0].text = text
    return tb


def rrect(x, y, w, h, fill, line=None, radius=0.10):
    sp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                Inches(x), Inches(y), Inches(w), Inches(h))
    sp.adjustments[0] = radius
    sp.fill.solid()
    sp.fill.fore_color.rgb = fill
    if line is None:
        sp.line.fill.background()
    else:
        sp.line.color.rgb = line
        sp.line.width = Pt(1)
    sp.shadow.inherit = False
    return sp


# 标题区
bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.55), Inches(0.30),
                             Inches(0.09), Inches(0.82))
bar.fill.solid(); bar.fill.fore_color.rgb = C_RED; bar.line.fill.background()
bar.shadow.inherit = False
textbox(0.80, 0.24, 12.0, 0.55, [("光网络故障定位：为什么「找根因」这么难？", 25, True, C_NAVY)])
textbox(0.80, 0.80, 12.2, 0.4,
        [("一次断纤引发的告警风暴 —— 从海量表象反推唯一病因，本质是一个病态逆问题", 12.5, False, C_GRAY)])

# 左：真实拓扑图
textbox(0.45, 1.22, 7.2, 0.3, [("真实 Mesh 拓扑上的一次断纤（示例仿真）", 12, True, C_NAVY)])
slide.shapes.add_picture(topo_png, Inches(0.45), Inches(1.55), width=Inches(7.15))

# 右：四个难点卡片
cards = [
    ("①", "告警衍生 · 风暴效应",
     ["一个根因沿光路衍生 LOS / AIS / BDI 等数十条告警，",
      "表象远多于病因，人工排查如大海捞针。"]),
    ("②", "跨层穿透 · 规则复杂",
     ["物理层故障穿透 OMS→OCh→OTUk→ODUk 直达业务层，",
      "各层抑制 / 衍生规则不同，须逐层甄别。"]),
    ("③", "方向与拓扑强依赖",
     ["AIS 顺流、BDI 回传；同一故障在不同拓扑与保护",
      "配置下告警模式迥异，保护倒换还会遮蔽根因。"]),
    ("④", "根因标签稀缺",
     ["现网缺少「告警→根因」标注数据；时钟漂移、告警",
      "丢失与误报进一步污染样本，模型难训、难泛化。"]),
]
cx, cw, ch, gap = 7.85, 5.05, 1.04, 0.12
for i, (num, title, body) in enumerate(cards):
    y = 1.28 + i * (ch + gap)
    rrect(cx, y, cw, ch, C_CARD, C_CARD_LINE, radius=0.12)
    bd = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(cx + 0.14), Inches(y + 0.14),
                                Inches(0.34), Inches(0.34))
    bd.fill.solid(); bd.fill.fore_color.rgb = C_NAVY; bd.line.fill.background()
    bd.shadow.inherit = False
    tf = bd.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
    style_run(p.add_run(), 12, True, RGBColor(0xFF, 0xFF, 0xFF))
    p.runs[0].text = num
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    textbox(cx + 0.58, y + 0.10, cw - 0.72, 0.32, [(title, 12.5, True, C_NAVY)])
    textbox(cx + 0.58, y + 0.44, cw - 0.72, 0.56, [(line, 9.5, False, C_GRAY) for line in body])

# 底：跨层穿透条
textbox(0.45, 5.98, 12.4, 0.28,
        [("难点之二图解：故障自物理层向上穿透，告警逐层衍生", 11.5, True, C_NAVY)])
slide.shapes.add_picture(strip_png, Inches(0.45), Inches(6.28), width=Inches(12.45))

# 页脚
textbox(0.45, 7.18, 12.45, 0.25,
        [("拓扑来源：data/topology/Topology_mesh12_1.json（12 节点 / 17 链路 Mesh）｜告警数量为示例仿真，用于说明衍生规模",
          8, False, RGBColor(0x9A, 0x9A, 0x9A))])

out = os.path.join(BASE, "光网络故障定位难点.pptx")
prs.save(out)
print("saved", out)
