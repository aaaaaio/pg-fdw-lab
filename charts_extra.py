"""Additional figures for the archived, full-size experiment."""
from analysis_extra import ROOT as base, series, clients, paired, oracle
from summarize import records, main_results
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import fontManager
from matplotlib.ticker import FuncFormatter
import numpy as np

out = base.parent / "figures"
out.mkdir(exist_ok=True)
navy,blue,teal,red,grey = "#1c3d55","#376fa3","#008674","#bf552f","#afbdc6"
font = next(f for f in ("Microsoft YaHei","Noto Sans CJK SC","SimHei","PingFang SC")
            if any(z.name == f for z in fontManager.ttflist))
plt.rcParams.update({"font.family":font,"font.size":11,"axes.spines.top":False,
    "axes.spines.right":False,"axes.spines.left":False,"axes.edgecolor":grey,
    "axes.unicode_minus":False,"text.color":navy,"xtick.color":navy,"ytick.color":navy,
    "axes.labelcolor":navy,"axes.titlecolor":navy,"axes.titleweight":"bold"})

def canvas(n=1,h=3):
    fig, ax = plt.subplots(1,n,figsize=(8.55,h),layout="constrained",squeeze=False)
    for a in ax[0]:
        a.tick_params(length=0,pad=6)
        a.set_axisbelow(True)
        a.grid(axis="y", color="#e3e9ed",lw=.8)
    return (fig,*ax[0])


def save(fig,name):
    fig.savefig(out / (name+".png"),dpi=230,bbox_inches="tight",pad_inches=.06)
    plt.close(fig)


def title(ax,s):
    ax.set_title(s,loc="left",fontsize=12,pad=12)


fig,a,b=canvas(2,2.65)
for ax,g in ((a,1000),(b,300000)):
    values=oracle([g,g])
    ranks=list(range(16,22))
    delta=[x[1]-values[19][1] for x in values[-6:]]
    ax.axhline(0,c=navy,lw=1)
    ax.axvspan(20.5,21.5,color="#fceee5")
    ax.plot(ranks,delta,color=blue,lw=1.6,marker="o")
    ax.scatter(21,delta[-1],c=red,s=55,zorder=4)
    ax.set_xticks(ranks)
    ax.set_xlabel("全局名次")
    ax.set_xlim(15.6,21.5)
    title(ax,f"每片 {g:,} 种商品")
a.set_ylabel("相对第 20 名的金额差（分）")
save(fig,"cutoff")

fig,ax=canvas(1,2.8)
rs=records(base/"1000"/"samples.csv")
for i,k in enumerate("DCBA"):
    for name,color in [("Extension",red),("none",blue)]:
        x=[float(r['elapsed_ms']) for r in rs if r['case']==k and r['wait_event']==name]
        ax.scatter(x,[i]*len(x),marker='|',s=460,color=color,linewidths=2.2,
                   label=("扩展等待" if name=="Extension" else "未报告等待") if i==0 else None)
ax.legend(loc="upper right",frameon=False,ncol=2,bbox_to_anchor=(1,1.22))
ax.set_yticks(range(4),["D  汇总大批","C  汇总小批","B  明细大批","A  明细小批"])
ax.set(xlabel="相对各自采样开始的时间（ms）",ylim=(-.5,3.5))
save(fig,"trace")

fig,ax=canvas(1,3.25)
v=[x for x in main_results(base) if x["groups"]==1000]
for i,r in enumerate(v):
    ax.barh(3-i,r["scan_ms"],color=blue,height=.55,label="两次远程扫描" if not i else None)
    ax.barh(3-i,r["root_ms"]-r["scan_ms"],left=r["scan_ms"],color="#e9ad6a",height=.55,label="根节点时间减扫描时间" if not i else None)
    ax.text(r["root_ms"]+7,3-i,f"{r['root_ms']:.1f}",va="center",weight="bold")
ax.set_yticks(range(4),list("DCBA"))
ax.set(xlim=(0,530),xlabel="单次带插桩执行（ms）")
ax.legend(loc="upper right",frameon=False,ncol=2,bbox_to_anchor=(1,1.2))
save(fig,"profile")

fig,a,b=canvas(2,2.85)
for ax,field,label in ((a,"fetches","两片 FETCH 总次数"),(b,"rx","响应载荷（KiB）")):
    y=[r[field]/(1024 if field=="rx" else 1) for r in v]
    ax.bar(list("ABCD"),y,color=[navy,blue,red,teal],width=.55)
    ax.set_yscale("log")
    ax.set_ylim(.8,max(y)*4)
    for i,z in enumerate(y):
        ax.text(i,z*1.18,f"{z:,.0f}",ha="center",weight="bold")
    title(ax,label)
save(fig,"wire")

fig,ax=canvas(1,3.2)
stats=list(paired(base))
for i,(g,k,m,lo,hi,n) in enumerate(stats):
    color=teal if lo>0 else (red if hi<0 else blue)
    ax.plot([lo,hi],[8-i]*2,lw=3,c=color)
    ax.scatter(m,8-i,c=color,s=36,zorder=3)
    ax.text(485,8-i,f"{m:+.1f}",ha="right",va="center",color=color)
ax.axvline(0,c=navy,lw=1)
ax.set_yticks(range(8,-1,-1),[f"{g:>7,}   {k[0]} - D" for g,k,*_ in stats])
ax.set(xlim=(-215,505),xlabel="配对节省时间（ms），正数代表 D 更快")
ax.grid(False)
for j in (2.5,5.5): ax.axhline(j,c=grey,lw=.7)
save(fig,"uncertainty")

fig,ax=canvas(1,2.65)
for run,ls in (("extra","-"),("repeat","--")):
    arr=np.array(list(series(base/run,"batch","size","BD")))
    for j,c,name in [(1,blue,"明细"),(2,teal,"小计")]:
        ax.plot(arr[:,0],arr[:,j],ls,color=c,lw=2,marker="o" if ls=="-" else None,
                label=name+("首轮" if ls=="-" else "复跑"))
ax.set_xscale("log")
ax.set_xticks(arr[:,0],[f"{n:,.0f}" for n in arr[:,0]])
ax.set(xlabel="每次抓取行数（对数轴）",ylabel="中位数（ms）",ylim=(0,500))
ax.legend(frameon=False,ncol=2)
save(fig,"batchcurve")

fig,a,b=canvas(2,2.95)
data=list(clients(base/"extra"))
for i,c,name in [("B",blue,"B 明细"),("D",teal,"D 小计")]:
    sub=[row for row in data if row[1]==i]
    for ax,j in [(a,2),(b,3)]:
        ax.plot(range(4),[r[j] for r in sub],marker="o",c=c,lw=2.5,label=name)
        ax.set_xticks(range(4),[1,2,4,8])
        ax.set_xlabel("并发会话数")
    b.fill_between(range(4),[r[3] for r in sub],[r[4] for r in sub],alpha=.18,color=c)
a.legend(frameon=False)
a.set_ylim(0,110)
b.set_ylim(0,375)
title(a,"吞吐量（查询次数 / 秒）")
title(b,"请求耗时中位数至 P95（ms）")
save(fig,"throughput")

fig,ax=canvas(1,2.6)
for i,run in enumerate(("extra","repeat")):
    arr=np.array(list(series(base/run,"mixed","g1","BDH")))
    ax.bar(np.arange(4)+i*.35-.175,arr[:,1]-arr[:,3],.33,color=[blue,teal][i],label=["首轮","复跑"][i])
ax.axhline(0,c=navy,lw=1)
ax.set_xticks(range(4),["1,000","30,000","150,000","300,000"])
ax.set(xlabel="第一分片商品数（第二片固定 300,000）",ylabel="B 减 H（ms）",ylim=(-175,36))
ax.legend(frameon=False,loc="lower left")
save(fig,"hybrid")

fig,ax=canvas(1,2.9)
arr=records(base/"holdout"/"routes.csv")
d=[r for r in arr if r['policy']=='R' and r['round']=='1']
x=np.array([(int(r["g1"])+int(r["g2"]))/6000 for r in d])
y=np.array([float(r["estimate"])*100 for r in d])
ax.axhspan(0,31.6228,color="#e0f3ed")
ax.axhline(31.6228,ls="--",color=teal,lw=1.5)
ax.plot([0,90],[0,90],ls=":",color=grey)
ax.scatter(x,y,s=[58,58,145,58,32],c=[teal,teal,red,blue,blue],zorder=3)
for xx,yy,t,delta in zip(x,y,["1 万","7.5 万","15 万","24 万","异构"],[(8,4),(-32,-18),(-56,14),(8,-9),(19,-13)]):
    ax.annotate(t,(xx,yy),textcoords="offset points",xytext=delta)
ax.text(85,14,"选 D",ha="right",color=teal,weight="bold")
ax.text(5,77,"选 B",ha="left",color=blue,weight="bold")
ax.set(xlim=(0,92),ylim=(0,93),xlabel="实际局部回传比例（%）",ylabel="统计估计值（%）")
save(fig,"ratio")
