"""Cross-condition figures for the archived course report. No fitted timings."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt, font_manager
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from matplotlib.ticker import PercentFormatter
import numpy as np
from summarize import main_results, records, routes
from analysis_extra import clients

ROOT = Path(__file__).resolve().parent
source = ROOT / "evidence"
out = ROOT / "figures"
out.mkdir(exist_ok=True)
ink, blue, teal, red = "#1d344b", "#356a9e", "#007f72", "#b24b2c"
font = next(f for f in ("Microsoft YaHei","Noto Sans CJK SC","SimHei","PingFang SC")
            if any(z.name == f for z in font_manager.fontManager.ttflist))
plt.rcParams.update({"font.family":font,"font.size":11,"axes.spines.top":False,
    "axes.spines.right":False,"axes.spines.left":False,"axes.edgecolor":"#b2c0ca",
    "axes.unicode_minus":False,"text.color":ink,"xtick.color":ink,"ytick.color":ink,
    "axes.labelcolor":ink,"axes.titlecolor":ink,"axes.titleweight":"bold"})


def panels(n, height):
    f, axes = plt.subplots(1,n,figsize=(8.6,height),squeeze=False,layout="constrained")
    for ax in axes[0]:
        ax.tick_params(length=0,pad=6)
        ax.set_axisbelow(True)
        ax.grid(axis="y",color="#dee5ea",lw=.75)
    return f,*axes[0]


def save(fig,name):
    fig.savefig(out/(name+".png"),dpi=270,bbox_inches="tight",pad_inches=.05)
    plt.close(fig)


def heat(ax, values, rows, cols, lo, hi, fmt):
    colors = LinearSegmentedColormap.from_list("contrast",[red,"#f9d7bb","#faf9f5","#a2d7cc","#00645e"])
    norm = TwoSlopeNorm(vcenter=0, vmin=lo, vmax=hi)
    ax.grid(False)
    ax.spines["bottom"].set_visible(False)
    ax.imshow(values,aspect="auto",cmap=colors,norm=norm,interpolation="nearest")
    ax.set_xticks(range(len(cols)),cols)
    ax.set_yticks(range(len(rows)),rows)
    for (i,j),val in np.ndenumerate(values):
        ax.text(j,i,format(val,fmt),ha="center",va="center",fontsize=10.5,weight="bold",
                color="white" if norm(val)<.12 or norm(val)>.88 else ink)
    for j in np.arange(.5,len(cols)-1):
        ax.axvline(j,c="white",lw=2)
    for i in np.arange(.5,len(rows)-1):
        ax.axhline(i,c="white",lw=2)


def effects():
    groups = (1000,30000,300000)
    data = {(r["groups"],r["case"]):r for r in main_results(source)}
    pairs = ("AB","CD","AC","BD","AD")
    fig,ax=panels(1,2.85)
    gain = np.array([[100*(1-data[g,y]["median_ms"]/data[g,x]["median_ms"])
                     for g in groups] for x,y in pairs])
    heat(ax,gain,["明细增批   A → B","小计增批   C → D","小批下推   A → C","大批下推   B → D","联合调整   A → D"],
         ["1,000 种","30,000 种","300,000 种"],-60,90,"+.1f")
    ax.set_xlabel("单片商品基数")
    save(fig,"effects")

    fig,ax=panels(1,3.2)
    for k,col,marker in zip("ABCD",[ink,blue,red,teal],["o","s","^","D"]):
        pts=[data[g,k] for g in groups]
        x=[r["rx"]/1024 for r in pts]
        y=[r["median_ms"] for r in pts]
        ax.plot(x,y,ls=":",lw=1.4,c=col)
        ax.scatter(x,y,s=[40,90,155],marker=marker,c=col,alpha=.83,label=k,zorder=4,
                   edgecolors="white",linewidth=.8)
    ax.set_xscale("log")
    ax.set_xticks([50,100,500,1500,5000,15000],["50","100","500","1,500","5,000","15,000"])
    ax.set(xlim=(33,22000),ylim=(0,755),xlabel="分片响应载荷（KiB，对数轴）",ylabel="查询耗时中位数（ms）")
    ax.legend(ncol=4,loc="upper left",frameon=False)
    ax.annotate("高基数下的耗时分化",xy=(14965,675),xytext=(780,530),arrowprops=dict(arrowstyle="->",color=ink))
    save(fig,"payload")


def concurrency():
    fig,a,b = panels(2,3.0)
    for i,ax in enumerate((a,b)):
        k="BD"[i]
        for name,col,ls,label in [("extra",blue,"-","首次实验"),("repeat",red,"--","独立重复")]:
            data=records(source/name/"clients.csv")
            x=sorted(float(r["ms"]) for r in data if r["case"]==k and r["clients"]=="8")
            assert len(x)==120
            ax.step(x,np.arange(1,121)/120,where="post",label=label,color=col,ls=ls,lw=2)
        ax.set_title(["（a）明细方案 B","（b）两阶段聚合 D"][i],loc="left",pad=8)
        ax.set_ylim(0,1.03)
        ax.set_xlabel("请求时延（ms）")
        ax.yaxis.set_major_formatter(PercentFormatter(1))
        ax.legend(loc="upper left",fontsize=9,frameon=False)
    a.set_ylabel("经验累积概率")
    save(fig,"ecdf")
    fig,a,b=panels(2,2.6)
    for folder,style in [("extra","-"),("repeat","--")]:
        data=list(clients(source/folder))
        for k,col in [("B",blue),("D",teal)]:
            q=np.array([r[2] for r in data if r[1]==k])
            x=np.array([1,2,4,8])
            label = k + (" 首次" if style=="-" else " 重复")
            a.plot(range(4),q/q[0],style,color=col,marker="o",lw=1.9,label=label)
            b.plot(range(4),q/q[0]/x,style,color=col,marker="o",lw=1.9)
    a.plot(range(4),x,ls=":",c="#87939c",lw=1)
    a.legend(ncol=2,fontsize=8.4,frameon=False,loc="upper left")
    for ax,lab in [(a,"（a）吞吐量加速比"),(b,"（b）并发效率")]:
        ax.set_xticks(range(4),x)
        ax.set_xlabel("会话数")
        ax.set_title(lab,loc="left",pad=8)
    b.yaxis.set_major_formatter(PercentFormatter(1))
    b.set_ylim(.5,1.04)
    save(fig,"efficiency")


def policy():
    path = source/"holdout"/"routes.csv"
    rs=list(routes(path))
    names=["1 万","7.5 万","15 万","24 万","异构"]
    all_rows=records(path)
    data={(r["g1"],r["g2"],int(r["round"]),r["policy"]):float(r["ms"]) for r in all_rows}
    fig,ax=panels(1,2.9)
    mat=np.array([[data[r["g1"],r["g2"],i,"B"]-data[r["g1"],r["g2"],i,"D"]
                   for i in range(1,11)]for r in rs])
    heat(ax,mat,names,range(1,11),-125,200,"+.0f")
    ax.set_xlabel("交错执行轮次")
    save(fig,"policy_map")
    fig,ax=panels(1,2.7)
    for i,r in enumerate(rs):
        diff=r["R"]-min(r["B"],r["D"])
        color=red if r["chosen"]!=min("BD",key=r.get) else blue
        ax.hlines(4-i,0,diff,lw=3,color=color)
        ax.scatter(diff,4-i,c=color,s=55,zorder=3)
        ax.text(diff+.55,4-i,f"{diff:+.2f}",va="center",ha="left",color=color)
    ax.axvline(0,c=ink,lw=.9)
    ax.set_yticks(range(4,-1,-1),names)
    ax.set(xlim=(-4,27),ylim=(-.55,4.55),xlabel="选路方案 R 与较优固定方案的中位耗时差（ms）")
    save(fig,"policy_delta")


if __name__ == "__main__":
    effects()
    concurrency()
    policy()
