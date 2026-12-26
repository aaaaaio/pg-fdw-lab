"""Generate the report figures from the included observations."""
import argparse
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import FancyBboxPatch
from matplotlib.font_manager import fontManager
from summarize import main_results, routes, records

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--root", type=Path, default=ROOT / "evidence")
parser.add_argument("--out", type=Path, default=ROOT / "figures")
args = parser.parse_args()
args.out.mkdir(exist_ok=True, parents=True)
font = next((f for f in ["Microsoft YaHei", "Noto Sans CJK SC", "SimHei", "PingFang SC"]
             if any(n.name == f for n in fontManager.ttflist)), None)
if not font:
    raise RuntimeError("Install Microsoft YaHei or Noto Sans CJK SC")
navy, blue, rust, green = "#244767", "#477FB0", "#BD602C", "#008270"
colors = [navy, blue, rust, green]
plt.rcParams.update({"font.family": font, "font.size": 11, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.spines.left": False,
                     "axes.edgecolor": "#BCBFC7", "axes.unicode_minus": False,
                     "text.color": "#1B3449", "xtick.color": "#334F64",
                     "ytick.color": "#334F64", "axes.labelcolor": "#334F64"})
data = {(r["groups"], r["case"]): r for r in main_results(args.root)}
hold = list(routes(args.root / "holdout" / "routes.csv"))


def finish(fig, name):
    fig.savefig(args.out / (name + ".png"), dpi=240, bbox_inches="tight", pad_inches=.06)
    plt.close(fig)


def grid(ax):
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#dfe6eb", linewidth=0.8)
    ax.tick_params(length=0, pad=6)


fig, ax = plt.subplots(figsize=(8.2, 2.2))
ax.axis("off")
ax.set(xlim=(0, 10), ylim=(0, 3))
for y, label in [(2.29, "分片 1"), (.71, "分片 2")]:
    ax.add_patch(FancyBboxPatch((.06, y-.56), 2.06, 1.12, boxstyle="round,pad=.035,rounding_size=.08",
                                fc="#e7eff5", ec="none"))
    ax.text(1.09, y+.19, label, ha="center", weight="bold")
    ax.text(1.09, y-.23, "30 万行明细", ha="center", fontsize=10)
    ax.annotate("", (5.61, y), (2.22, y), arrowprops={"arrowstyle": "-|>", "color": green, "lw": 1.6})
    ax.text(3.92, y+.18, "A：300,000 行", ha="center", fontsize=10)
    ax.text(3.92, y-.42, "D：1,000 行", ha="center", color=green, weight="bold", fontsize=10)
ax.add_patch(FancyBboxPatch((5.75,.18), 2.12, 2.64, boxstyle="round,pad=.04,rounding_size=.09",fc=navy,ec="none"))
for i, s in enumerate(["协调节点", "合并同一 SKU", "排序取前 20"]):
    ax.text(6.81, 2.14-i*.64, s, ha="center", va="center", color="white", weight="bold" if not i else "normal")
ax.annotate("", (9.76, 1.5), (7.96, 1.5), arrowprops={"arrowstyle":"-|>", "color":navy, "lw":1.6})
ax.text(8.89,1.72,"客户端",ha="center")
ax.text(8.89,1.02,"20 行",ha="center")
finish(fig, "flow")

fig, ax = plt.subplots(figsize=(8.2, 2.85))
grid(ax)
times = records(args.root / "1000" / "timings.csv")
for i, case in enumerate("ABCD"):
    values = [float(r["ms"]) for r in times if r["case"] == case]
    mid = data[1000,case]["median_ms"]
    ax.scatter([i+(j-5.5)*.043 for j in range(12)],values,c=colors[i],s=28,alpha=.76)
    ax.plot([i-.31, i+.31],[mid,mid],color=colors[i],lw=2.5)
    ax.text(i,max(values)+21,f"{mid:.2f}",ha="center",weight="bold",color=colors[i])
ax.set_xticks(range(4),["A  明细 / 100","B  明细 / 5000","C  汇总 / 100","D  汇总 / 5000"])
ax.set(ylabel="耗时（ms）",ylim=(0,555), xlim=(-.56,3.56))
finish(fig, "rounds")

fig, ax = plt.subplots(figsize=(8.2, 3.0))
grid(ax)
for i, c in enumerate("ABCD"):
    ax.bar([x+(i-1.5)*.19 for x in range(3)],
           [data[g,c]["median_ms"] for g in (1000,30000,300000)],
           width=.17, label=c, color=colors[i])
ax.legend(ncol=4, frameon=False, loc="upper left")
ax.set_xticks([0,1,2],["1,000 种（每种 300 行）","30,000 种（每种 10 行）","300,000 种（每种 1 行）"])
ax.set(ylabel="中位耗时（ms）",ylim=(0,755))
finish(fig, "scale")

fig, ax = plt.subplots(figsize=(8.2, 2.36))
grid(ax)
for k, offset, color, marker, title in [("B",-.13,blue,"s","B  明细"),("D",0,green,"o","D  汇总"),("R",.13,rust,"D","R  选路")]:
    ax.scatter([i+offset for i in range(5)], [r[k] for r in hold], label=title, color=color, s=54,marker=marker)
ax.legend(frameon=False, ncol=3,loc="upper left",bbox_to_anchor=(0,1.27))
ax.set_xticks(range(5),["1 万","7.5 万","15 万","24 万","0.1 万 / 30 万"])
ax.set(ylabel="中位耗时（ms）",ylim=(0,420), xlim=(-.5,4.5))
finish(fig, "routing")
