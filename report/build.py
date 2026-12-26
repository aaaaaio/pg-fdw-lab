"""Typeset the archived experiment. Override personal fields only for private submission."""
import argparse
import ast
from textwrap import dedent
from matplotlib import font_manager
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from datetime import datetime, timezone
import re
from pathlib import Path
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT

from docx.enum.text import WD_TAB_ALIGNMENT

root = Path(__file__).resolve().parent.parent
cli = argparse.ArgumentParser()
cli.add_argument("--name", default="____________")
cli.add_argument("--sid", default="________________")
cli.add_argument("--repo", default="__________________________")
cli.add_argument("--out", type=Path, default=root / "report" / "report-v7.docx")
a = cli.parse_args()
doc = Document()
sec = doc.sections[0]
sec.different_first_page_header_footer=True
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.top_margin, sec.bottom_margin = Cm(2.50), Cm(2.25)
sec.left_margin = sec.right_margin = Cm(2.15)
sec.header_distance,sec.footer_distance=Cm(1.26),Cm(1.18)
ink = "000000"

def elem(tag, **attrs):
    e = OxmlElement("w:" + tag)
    for k, v in attrs.items():
        e.set(qn("w:" + k), str(v))
    return e


def font(obj, size, cn="宋体", en="Times New Roman", bold=False, color=ink):
    obj.font.name, obj.font.size, obj.font.bold = en, Pt(size), bold
    obj.font.color.rgb = RGBColor.from_string(color)
    f = obj._element.get_or_add_rPr().rFonts
    for key in list(f.attrib):
        if "theme" in key.lower():
            del f.attrib[key]
    f.set(qn("w:eastAsia"), cn)
    return obj

for name, size, height in [("Normal",12,19.8),("Title",18,27),("Heading 1",16,24),
                           ("Heading 2",13,20),("Caption",10.5,16),("Header",9,13),("Footer",10,14)]:
    st = doc.styles[name]
    font(st,size,"宋体",bold=name in ("Title","Heading 1","Heading 2"))
    st.font.italic = False
    fmt = st.paragraph_format
    fmt.space_before,fmt.space_after = Pt(0), Pt(4 if name == "Normal" else 0)
    fmt.line_spacing = Pt(height)
    for border in st.element.xpath("./w:pPr/w:pBdr"):
        border.getparent().remove(border)
    st.element.get_or_add_pPr().append(elem("snapToGrid",val=0))

header = sec.header.paragraphs[0]
header.style = "Normal"
header.paragraph_format.tab_stops.add_tab_stop(Cm(16.68), WD_TAB_ALIGNMENT.RIGHT)
header.paragraph_format.line_spacing = Pt(14)
header.paragraph_format.space_after = Pt(0)
font(header.add_run("分布式数据库课程报告\tPostgreSQL 跨分片聚合查询优化"),9.5)
rule = elem("pBdr")
rule.append(elem("bottom",val="single",sz=5,space=2,color=ink))
header._p.get_or_add_pPr().append(rule)
footer=sec.footer.paragraphs[0]
footer.alignment=1
footer._p.append(elem("fldSimple",instr="PAGE"))

# Bracketed citations refer to the single bibliography at the end.
cited = []

def equation(number, expression):
    """Use editable Office Math with a centered expression and a right-aligned number."""
    p=doc.add_paragraph()
    pf=p.paragraph_format
    pf.tab_stops.add_tab_stop(Cm(8.35),WD_TAB_ALIGNMENT.CENTER)
    pf.tab_stops.add_tab_stop(Cm(16.65),WD_TAB_ALIGNMENT.RIGHT)
    pf.line_spacing=Pt(20)
    pf.space_after=Pt(2)
    p.add_run("\t")
    math=OxmlElement("m:oMath")
    for token in re.findall(r"mod|[a-zA-Z]|[^A-Za-z]+",expression):
        run=OxmlElement("m:r")
        if token=="mod":
            pr=OxmlElement("m:rPr")
            sty=OxmlElement("m:sty")
            sty.set(qn("m:val"),"p")
            pr.append(sty)
            run.append(pr)
        t=OxmlElement("m:t")
        t.set(qn("xml:space"),"preserve")
        t.text=token
        run.append(t)
        math.append(run)
    p._p.append(math)
    font(p.add_run(f"\t({number})"),11)


def para(s,indent=True):
    p=doc.add_paragraph()
    p.alignment=3
    if indent:
        p.paragraph_format.first_line_indent=Pt(24)
    for i,part in enumerate(re.split(r"\{([^{}]+)\}",s)):
        if i%2:
            cited.append(int(part))
            font(p.add_run(f"[{part}]"),12).font.superscript=True
        else:
            font(p.add_run(part),12)
    return p


def small(s, center=False):
    p=doc.add_paragraph(style="Caption")
    p.alignment=int(center)
    p.paragraph_format.space_before=Pt(3)
    p.paragraph_format.space_after=Pt(4)
    p.paragraph_format.keep_with_next=s.startswith(("表","清单"))
    font(p.add_run(s),10.5)
    return p


def heading(s,level=1,new=True):
    p=doc.add_paragraph(style=f"Heading {level}")
    p.paragraph_format.page_break_before=new
    p.paragraph_format.space_before=Pt(0 if new else 5)
    p.paragraph_format.space_after=Pt(7 if level==1 else 4)
    p.alignment=1 if level==1 else 0
    font(p.add_run(s),16 if level==1 else 13,"宋体",bold=True)


def h(title):
    heading(title,2,False)


def pic(name,label,width=15.6):
    p=doc.add_paragraph()
    p.alignment=1
    pf=p.paragraph_format
    pf.line_spacing=1.0
    pf.keep_with_next=True
    pf.space_before=Pt(3)
    pf.space_after=Pt(0)
    folder=root/"evidence"/"extra" if name.startswith("@") else root/"figures"
    p.add_run().add_picture(str(folder/(name.lstrip("@")+".png")),width=Cm(width))
    small(label,True)


def table(rows,widths,right=()):
    t=doc.add_table(rows=0,cols=len(widths))
    t.autofit=False
    t.alignment=1
    widths=[w*16.65/sum(widths) for w in widths]
    for col,w in zip(t.columns,widths):
        col.width=Cm(w)
    borders=elem("tblBorders")
    for edge in ("top","bottom"):
        borders.append(elem(edge,val="single",sz=10,color=ink))
    t._tbl.tblPr.append(borders)
    for i,row in enumerate(rows):
        line=t.add_row()
        line._tr.get_or_add_trPr().append(elem("cantSplit"))
        if not i:
            line._tr.get_or_add_trPr().append(elem("tblHeader"))
        for j,(cell,w,value) in enumerate(zip(line.cells,widths,row)):
            cell.width=Cm(w)
            if not i:
                edge=elem("tcBorders")
                edge.append(elem("bottom",val="single",sz=5,color=ink))
                cell._tc.get_or_add_tcPr().append(edge)
            p=cell.paragraphs[0]
            p.alignment=1 if j in right or j==0 else 0
            pf=p.paragraph_format
            pf.line_spacing,pf.space_before,pf.space_after=Pt(15),Pt(3.2),Pt(3.2)
            font(p.add_run(value),10.5,bold=not i)



def listing(number, path):
    """Render source as a numbered editor listing, preserving the original code."""
    source=(root/path).read_text(encoding="utf-8").strip()
    if path=="route.py":
        fn=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=="choose")
        loop=next(n for n in fn.body if isinstance(n,ast.For))
        source=dedent("\n".join(source.splitlines()[loop.body[0].lineno-1:loop.end_lineno]))
    lines=source.splitlines()
    start=loop.body[0].lineno if path=="route.py" else 1
    width=16.4/2.54
    height=(13.4*len(lines)+14)/72
    fig=Figure(figsize=(width,height),dpi=360,facecolor="#EDF2F7")
    canvas=FigureCanvasAgg(fig)
    from matplotlib.patches import Rectangle
    fig.add_artist(Rectangle((0,0),.067,1,transform=fig.transFigure,
                             color="#DCE5EE",linewidth=0))
    prop=font_manager.FontProperties(family=["Consolas","DejaVu Sans Mono"],size=10.5)
    for i,line in enumerate(lines):
        y=1-(16+13.4*i)/(72*height)
        fig.text(.049,y,str(start+i),fontproperties=prop,fontsize=9.2,
                 color="#435566",ha="right")
        fig.text(.087,y,line,fontproperties=prop,color="#000000")
    canvas.draw()
    if any(t.get_window_extent().x1>fig.bbox.width for t in fig.texts):
        raise ValueError("Code listing exceeds page width: "+path)
    output=root/"report"/"listings"/f"listing-{number}.png"
    output.parent.mkdir(exist_ok=True)
    canvas.print_png(output)
    p=doc.add_paragraph()
    p.alignment=1
    p.paragraph_format.line_spacing=1.0
    p.paragraph_format.space_after=Pt(4)
    shape=p.add_run().add_picture(str(output),width=Cm(16.4))
    shape._inline.docPr.set("descr",path+"\n"+source)


def link(p,text,url):
    el=OxmlElement("w:hyperlink")
    el.set(qn("r:id"),p.part.relate_to(url,RT.HYPERLINK,is_external=True))
    el.append(font(p.add_run(text),11)._r)
    p._p.append(el)


doc.core_properties.title = "PostgreSQL 跨分片聚合查询的通信开销与执行策略优化"
doc.core_properties.author = "" if a.name.startswith("_") else a.name
doc.core_properties.comments = "数据与执行计划归档于 evidence/。"
doc.core_properties.created = doc.core_properties.modified = datetime.now(timezone.utc)

title=doc.add_paragraph(style="Title")
title.alignment=1
title.paragraph_format.space_before=Pt(23)
title.paragraph_format.space_after=Pt(22)
title.paragraph_format.line_spacing=Pt(31)
font(title.add_run("PostgreSQL 跨分片聚合查询的通信开销\n与执行策略优化"),19,bold=True)
p=doc.add_paragraph()
p.alignment=1
font(p.add_run(f"姓名：{a.name}          学号：{a.sid}"),12)
p=doc.add_paragraph()
p.alignment=1
p.paragraph_format.space_before=Pt(21)
p.paragraph_format.space_after=Pt(12)
font(p.add_run("摘  要"),15,bold=True)
para("零售企业按地区分别保存交易记录时，总部需要将同一商品在各地的销售额相加，才能确定总销售额最高的 20 种商品。本文以两个地区的销售统计为例，研究如何在保证排名准确的前提下缩短查询时间。")
para("实验在同一台主机上部署三个 PostgreSQL 16.4 数据库实例。其中两个实例各保存一个地区的 30 万笔模拟交易，称为分片；第三个实例负责接收查询、汇总两地数据并返回排名，称为协调节点。原查询先将 60 万笔交易全部读到协调节点，再按商品累加销售额。分析执行计划发现，从两个分片读取数据占该次查询执行时间的 82.9%。")
para("针对这一开销，本文分别调整每次读取的记录数和计算销售额的位置。一种方法是增大每批读取的交易笔数，减少往返次数；另一种方法是由各地区先算出每种商品的销售额，协调节点只需合并两地的小计。实验固定交易总数，改变每个地区的商品种类数，比较两种方法单独使用和同时使用时的效果。")
para("每个地区销售 1,000 种商品时，分片先求和可将传输量从 60 万条明细减至 2,000 条小计。再将每批读取量从 100 行增至 5,000 行，两项调整合计使查询时延中位数由 423.75 ms 降至 52.82 ms。若每个地区的 30 万笔交易均对应不同商品，求和后仍需传输 60 万行。在每批同为 5,000 行的条件下，先求和反而比直接传输明细慢 57.2%。")
para("本文利用数据库统计信息估计两地小计条数之和占交易总笔数的比例，据此决定是否先在分片内求和。在另外五组数据中，该方法有四组选择了耗时较短的方案。其中两组数据传输行数接近，耗时较短的方案却不同，说明仅凭传输行数还不足以选出更快的方案。")
p=doc.add_paragraph()
p.paragraph_format.space_before=Pt(13)
font(p.add_run("关键词："),11,bold=True)
font(p.add_run("分布式查询优化；PostgreSQL；聚合下推；分组基数；通信开销"),11)
p=doc.add_paragraph()
p.paragraph_format.space_before=Pt(15)
font(p.add_run("GitHub 仓库链接："),11,bold=True)
if a.repo.startswith("https://"):
    link(p,a.repo,a.repo)
else:
    font(p.add_run(a.repo),11)

heading("1   研究任务与实验数据")
h("1.1   查询目标与评价指标")
para("某商品在甲地区售出两笔，分别为 30 元和 50 元，在乙地区售出一笔 40 元。总部既可将三笔相加，也可只取两地小计 80 元和 40 元，两者均得 120 元。")
para("实验按地区将交易分成两个分片，各存入一个数据库。第三个数据库负责合并销售额并取前 20 名，称为协调节点。计算位置会影响节点间的传输量{1}，因此除查询耗时外，实验还记录传输行数、字节数和读取次数。")
h("1.2   实验环境与数据构造")
para("协调节点通过 postgres_fdw 将两地销售表映射为外部表{2}。三个数据库各有独立的数据目录和缓冲区，使用本机回环连接，不模拟广域网延迟。")
small("表 1   实验平台与主要参数",True)
table([["项目","实际设置"],["主机","Windows 11，AMD Ryzen 9 8945HX，16 核 32 线程"],
       ["数据库","PostgreSQL 16.4；协调节点 55420，分片 55421、55422"],
       ["客户端","Python 3.12.16，psycopg 3.2.9；主实验单会话，复用连接"],
       ["内存","每个实例 shared_buffers = 128 MB；work_mem = 64 MB"],
       ["执行条件","关闭 JIT 和查询内并行；装载后执行 VACUUM ANALYZE"]], [3.15,12.85])
para("每片生成 30 万笔交易。设 s 为地区编号（1 或 2），i 为从 1 开始的交易序号，G 为地区内商品种类数。下式中 k 为商品编号，c 为金额（分），mod 表示取余。")
equation(1,"k(i) = 1 + ((i − 1) mod G)")
equation(2,"c(i, s) = 100 + ((7919i + 104729s) mod 99991)")
para("式（1）循环分配商品编号。G 取 1,000、30,000 和 300,000 时，每种商品分别出现 300、10 和 1 次。式（2）用地区编号错开金额序列，便于重复生成相同数据。")
pic("@nodes","图 1   每片 1,000 种商品时的数据库实例、交易笔数及金额核验",12.2)

heading("2   对照实验与瓶颈定位")
h("2.1   跨分片销售额排名")
para("清单 1 中的 sales_1 和 sales_2 分别代表甲、乙两地的销售表。sku 和 cents 对应式（1）的商品编号和式（2）的交易金额。即使两笔交易的编号和金额恰好相同，UNION ALL 也会保留两条记录。协调节点按商品求和，再按销售额降序排列；总额相同时，编号较小的商品排在前面。")
small("清单 1   明细传输与协调端聚合查询",True)
listing(1,"sql/detail.sql")
h("2.2   控制变量与计时方法")
para("协调节点分批向分片取数，每批最多读取的行数由 fetch_size 设置。实验将每批行数设为 100 或 5,000，再分别搭配传输明细和传输小计两种做法，得到表 2 的四种配置。下文用 A 至 D 指代这四种方案。")
small("表 2   查询配置及对照关系",True)
table([["方案","回传内容","每批行数","对照目的"],["A","交易明细","100","基线测量"],
       ["B","交易明细","5,000","与 A 比较，考察增大批量的效果"],
       ["C","商品小计","100","与 A 比较，考察分片求和的效果"],
       ["D","商品小计","5,000","与 B 比较，考察大批量下的分片求和"]],[1.8,3.3,2.7,8.2],(2,))
para("每组先将四种配置各执行一次作为预热，再测量 12 轮，每轮随机排列四种配置，三组共计 144 次。计时从调用 execute 前开始，到 fetchall 返回结束，不含建连、切换配置和核对结果的时间。统计时保留全部观测值。")
h("2.3   有序结果的独立校验")
para("另用 Python 按生成规则逐笔累加销售额，并保留第 21 名以核对排名边界。在每片 30 万种商品的实验中，第 20、21 名同为 195,430 分。按编号排序后，商品 108,778 入榜，208,769 落在榜外。主实验和第 7 章共八组数据的前 20 名均与独立计算结果一致。")

heading("2.4   基线执行计划与远程扫描开销",2)
para("数据库的执行计划记录了查询的各个步骤、输出行数与耗时{3}。表 3 取自每片 1,000 种商品时方案 A 的一次实际执行，阅读时可从下往上看。两个远程扫描步骤（Foreign Scan）各读入 30 万行，协调节点合并后才将 60 万行汇总成 1,000 行，最后选出前 20 名。两次扫描合计 380.892 ms，占本次执行时间的 82.9%。")
small("表 3   方案 A 的算子级执行统计",True)
table([["节点","实际输出行","累计时间 / ms","作用"],["Limit","20","459.474","返回最终榜单"],
       ["Sort","20","459.472","保留前 20 项"],["Aggregate","1,000","459.432","协调节点求和"],
       ["Append","600,000","404.841","串接分片结果"],["Foreign Scan 1","300,000","191.774","读取第一个分片"],
       ["Foreign Scan 2","300,000","189.118","读取第二个分片"]],[4.1,3.2,3.6,5.1],(1,2))
small("注：父节点耗时包含子节点耗时。两次扫描在此计划中串行执行，其耗时包括分片计算、等待与解码。")
h("2.5   后端等待事件采样")
para("远程扫描不仅要处理数据，还可能需要等待分片响应。为观察协调节点在执行期间的状态，实验另开连接，按进程号查询 pg_stat_activity 视图{4}。每次采样后暂停约 1 ms，连续观测三次查询。图 2 的每条竖线表示一次采样。")
pic("trace","图 2   各配置下协调节点的等待事件时间分布",14.8)
para("当协调节点在执行查询时等待扩展模块完成操作，系统会记录 Extension 等待。A 的 87 次活跃采样中有 38 次处于此状态，D 则为 11 次中的 10 次。D 的等待占比虽高，查询本身却结束得更早。由于两者的观测时长不同，不能把占比上升理解为等待时间延长。")

heading("3   两阶段聚合的设计与实现")
h("3.1   查询等价变换")
para("将原本由协调节点完成的分组求和移到分片执行，称为聚合下推{5}。清单 2 用两次求和替换清单 1 的一次求和：两个内层查询分别计算各地区每种商品的销售额，外层查询再按商品编号相加。同一笔交易只计入一份小计，因此两种写法得到的销售总额相同。")
small("清单 2   分片局部求和与全局合并",True)
listing(2,"sql/partial.sql")
para("求和可以提前，截取前 20 名却不能提前。假设商品 X 在两地各售出 60 元，每个区域另有 20 种商品各售出 61 元，且这 40 种商品互不重合。X 在两地均排第 21 名，合计 120 元却是全局第一。若各片只返回前 20 名，X 就会被遗漏。")
h("3.2   聚合下推的执行位置验证")
para("即使 SQL 写了分组，也可能是协调节点取回全部明细后才执行分组。为此，实验检查执行计划中实际发给分片的语句（Remote SQL）。图 3 显示，B 从每片读取 30 万行；D 发往两个分片的语句均含 GROUP BY，每片只返回 1,000 行。")
pic("@plans","图 3   远程 SQL 与实际输出行数的实机记录",15.2)
para("分片本身为此付出了额外的计算成本。在分片 1 单独执行上述两种查询，访问的缓冲块均为 1,664 个。增加分组求和后，执行时间由 19.58 ms 增至 37.46 ms，返回行数减少 299,000。能否缩短整条查询的时间，取决于节省的传输与合并时间能否抵消这部分成本。")

heading("4   查询性能与通信开销分析")
h("4.1   每片 1,000 种商品时的查询时延")
para("本组数据中，每种商品在一个地区有 300 笔交易。图 4 记录协调节点直接连接分片时的查询耗时。为统计实际传输量，另一次运行在两者之间加入转发程序，记录请求次数和响应字节数。表 4 将两次测量并列，计时结果不含转发开销。")
pic("rounds","图 4   四种查询配置的逐轮时延及中位数",15.1)
small("表 4   时延分布与两条分片连接的合计读数",True)
table([["方案","中位数 / ms","四分位区间 / ms","回传行数","FETCH 次数","回传字节"],
       ["A","423.75","420.32 至 432.18","600,000","6,002","14,115,910"],
       ["B","221.93","217.35 至 226.59","600,000","122","13,680,910"],
       ["C","53.59","52.68 至 55.06","2,000","22","53,590"],
       ["D","52.82","52.25 至 53.38","2,000","2","52,156"]],
      [1.3,2.65,3.7,2.55,2.8,3.0],(1,2,3,4,5))
small("注：响应载荷为分片至协调端的 TCP 有效载荷，含数据库协议开销，不含 TCP/IP 首部。")
h("4.2   抓取次数与传输规模")
para("协调节点每发送一条 FETCH 命令，就向分片请求下一批记录。方案 A 每批取 100 行，一个分片的 30 万行恰好取满 3,000 批。由于最后一批仍有 100 行，协调节点还要再取一次，收到空结果才知道数据已读完。因此两片共需 6,002 次，与表 4 的记录一致。")
para("从 A 到 B，分片仍返回 60 万行，响应字节仅减少 3.08%，但少执行了 5,880 次抓取，时延下降 47.6%。从 A 到 C，批量保持不变，每片却只需返回 1,000 条小计。两项调整同时采用时，回传字节减少 99.63%，时延中位数降至基线的约八分之一。")

heading("4.3   配对时延差与测量波动",2)
para("为减小不同轮次间系统负载变化的影响，图 5 比较同一轮中两种方案耗时相差多少。以 C 和 D 为例，用 C 的耗时减去 D 的耗时，正值表示 D 更快。对 12 轮差值进行有放回抽样，每次抽 12 个数并计算中位数，重复 10,000 次。图中的线段覆盖这些中位数中间的 95%，用于观察差异是否稳定{6}。")
pic("uncertainty","图 5   不同分组基数下的配对时延差与重抽样区间",15.4)
para("每片 1,000 种商品时，D 在全部 12 轮中均快于 A，但有 4 轮慢于 C。C 与 D 的配对差中位数为 1.26 ms，重抽样区间为 −1.26 至 4.46 ms，包含零点。因此，在分片已经求和的条件下，本组实验不足以证明继续增大批量会稳定缩短时延。")
h("4.4   抓取批量的敏感性分析")
para("为判断每批 5,000 行是否合适，实验在每片 1,000 种商品的条件下，将批量从 100 行依次增至 25,000 行，共设八档。每档的两种查询预热后随机交错执行六轮，随后重新建库，重复相同过程。")
pic("batchcurve","图 6   抓取批量与查询时延中位数的关系",15.5)
para("明细方案从每批 100 行增至 250 行，时延下降约 155 ms；从 5,000 行增至 25,000 行，只再下降约 8 ms。小计方案的八个中位数则均在 51 至 54 ms 之间。每片只有 1,000 条小计，批量超过这一规模后，一次抓取已经足够。")

heading("5   并发查询性能与扩展效率")
h("5.1   并发请求的生成与计量")
para("用一个独立的数据库连接模拟一个用户，称为一个会话。实验同时开启 1、2、4 或 8 个会话，每个会话收到结果后立即发起下一次查询，共查三次。每片仍有 1,000 种商品，B 和 D 均按每批 5,000 行读取，每种配置测量五轮。")
pic("@clients","图 7   不同会话数下的吞吐量实机记录",14.8)
h("5.2   吞吐量与请求时延")
para("吞吐量表示系统每秒完成的查询数。以八会话为例，每轮完成 24 次查询，用 24 除以本轮用时（秒）即得该轮吞吐量。表 5 取五轮吞吐量的中位数。单次请求的时延另行统计，其中 P95 表示约 95% 的请求能在这一时间内完成。")
small("表 5   不同会话数下的吞吐量与请求时延",True)
table([["会话数","B 吞吐量","D 吞吐量","B 中位数","D 中位数","B P95","D P95"],
       ["1","4.33","19.07","224.03","52.31","249.06","54.97"],
       ["2","6.75","30.81","295.32","66.83","307.75","82.46"],
       ["4","12.68","54.25","311.90","69.92","322.89","83.53"],
       ["8","23.73","97.55","335.13","79.29","342.82","86.60"]],
       [1.8,2.5,2.5,2.6,2.6,2,2],tuple(range(7)))
small("注：吞吐量单位为次/秒，时延单位为 ms。表中各项取自首次并发实验。")
para("八会话时，D 每秒完成 97.55 次查询，是 B 的 4.11 倍。重新建库后，两者分别为每秒 98.37 次和 23.48 次。对单个请求而言，并发度提高仍会增加等待：从单会话到八会话，D 的 P95 由 54.97 ms 增至 86.60 ms。")

heading("5.3   八会话负载下的请求时延分布",2)
para("八会话下，每种方案每次实验产生 120 条请求记录。图 8 中，给定横轴上的时延值，纵轴表示在此时间内完成的请求比例。两图横轴的范围不同，分别用于比较同一方案在两次实验中的表现。")
pic("ecdf","图 8   八会话负载下请求时延的经验累积分布",15.9)
para("以 80 ms 为界，D 在首次实验中有 64 条请求在此时间内完成，重复实验中有 75 条。若将界限放宽到 100 ms，D 的两次实验均有 120 条请求满足条件，而 B 的最短时延也超过 320 ms。这里的 100 ms 仅用于比较，不能作为线上时延保证。")
h("5.4   并发扩展效率")
para("若会话数增加到原来的 8 倍，吞吐量也增加到 8 倍，则并发效率为 100%。图 9 先用多会话吞吐量除以单会话吞吐量，得到加速比；再将加速比除以会话数，得到并发效率。")
pic("efficiency","图 9   吞吐量加速比与并发效率，左图点线表示理想线性增长",15.9)
para("会话数从 1 增至 8 时，B 的吞吐量约为原来的 5.47 倍，D 约为 5.12 倍，对应的并发效率分别是 68.4% 和 64.0%。尽管 D 在各档并发度下都能完成更多查询，其相对于单会话的增长幅度略小。仅凭这些数据不能确定是哪项主机资源限制了增长。")

heading("6   商品种类数与地区间分布差异的影响")
h("6.1   分组基数对下推收益的影响")
para("按商品编号分组时，分组基数就是一张表中不同商品的数量。每片交易笔数固定为 30 万，商品种类越多，每种商品能合并的交易就越少。表 6 比较三种商品数量下的时延。要单独考察分片求和的效果，应比较每批同为 5,000 行的 B 和 D。")
small("表 6   不同商品基数下的时延中位数与回传行数",True)
table([["每片商品数","A / ms","B / ms","C / ms","D / ms","B 回传行","D 回传行"],
       ["1,000","423.75","221.93","53.59","52.82","600,000","2,000"],
       ["30,000","462.29","244.21","119.19","91.03","600,000","60,000"],
       ["300,000","532.08","301.03","681.30","473.35","600,000","600,000"]],
      [2.8,2,2,2,2,2.6,2.6],tuple(range(7)))
pic("effects","图 10   配置变更后的时延降幅（%），负值表示时延增加",15.1)
para("以每片 30 万种商品为例，比较基准会影响结论。若以 A 为基线，D 的时延仍降低 11.0%；若以批量相同的 B 为基线，D 却慢了 57.2%。这组实验中，时延的改善来自减少抓取次数。将两项调整合并评价，会掩盖局部聚合增加的开销。")
h("6.2   协调节点的聚合开销")
para("在每片 30 万个分组的条件下，B 和 D 均发出 122 次 FETCH，回传字节数仅相差 244。D 要在两片分别求和，协调节点还得处理相同数量的记录。执行计划中，两次远程扫描的累计时间从 188.13 ms 增至 328.59 ms。")
para("协调节点用于分组求和的峰值内存从 32,801 KiB 增至 122,913 KiB。两种方案的金额类型不同：B 将整数相加得到长整数（bigint），D 将长整数小计再次求和时使用精确数值类型（numeric）{7}。两次查询均未将中间结果写入磁盘，尚不能把内存差异全部归因于类型变化。")

heading("6.3   非对称分片的选择性聚合下推",2)
para("前面的对照假定两个区域销售的商品种类数相同。现在将分片 2 固定为 30 万种，只改变分片 1 的商品数。新增的 H 方案在分片 1 求和，从分片 2 读取明细。每批仍取 5,000 行，B、D、H 交错执行八轮。")
small("清单 3   混合方案的查询实现",True)
listing(3,"sql/hybrid.sql")
pic("@mixed","图 11   非对称分片下三种方案的实机计时结果",14.8)
h("6.4   方案稳定性与适用条件")
small("表 7   两次独立部署的时延中位数（ms）",True)
table([["第一片商品数","首轮 B","首轮 D","首轮 H","重复 B","重复 D","重复 H"],
       ["1,000","298.71","294.80","292.12","303.14","305.33","286.38"],
       ["30,000","306.73","319.39","309.60","317.43","323.33","307.41"],
       ["150,000","308.59","397.93","387.27","303.09","393.39","375.02"],
       ["300,000","315.19","483.07","467.26","328.17","471.48","473.13"]],
      [3.4,2.1,2.1,2.1,2.1,2.1,2.1],tuple(range(7)))
para("第一片仅有 1,000 种商品时，H 比 B 少传 299,000 行，首次实验却只快了 6.59 ms。第二片仍有 30 万种商品，协调节点依然要维护 30 万个分组，聚合峰值内存与 D 相同。")
para("第一片增至 3 万种商品时，H 首次比 B 慢 2.87 ms，第二次却快 10.02 ms。增至 15 万种后，H 两次均慢 70 ms 以上。考虑到 H 的优势只在少数组合中出现，下一章只在 B 和 D 之间选择。")

heading("7   基于分片统计量的执行策略选择")
h("7.1   回传比例估计与决策规则")
para("判断是否值得先求和，需要知道每个地区大约有多少种商品。若为此先遍历销售表，选择方案本身就要多读一遍数据。程序改为查询 PostgreSQL 已保存的统计信息：从 pg_class 的 reltuples 读取交易笔数估计值{8}，从 pg_stats 的 n_distinct 读取商品种类数估计值{9}。后者若为负数，其绝对值表示不同商品数占交易笔数的比例。")
para("两地预计返回的小计条数之和除以交易总笔数，记为回传比例 r。例如每片有 3 万种商品时，两片共返回 6 万条小计，r 为 10%。表 6 显示，r 为 10% 时 D 较快，为 100% 时 B 较快。实验暂取两者的几何平均值 31.62% 为分界：不超过该值时选 D，否则选 B。")
small("清单 4   从分片统计信息估算交易笔数和商品种类数",True)
listing(4,"route.py")





h("7.2   在五组新数据上验证选择规则")
para("将按上述规则自动选择 SQL 的程序记为 R。确定分界值后，另选五组数据，将固定执行 B、固定执行 D 和运行 R 各测量 10 次。R 的耗时包含读取统计信息的时间。若统计信息缺失或为零，程序默认执行 B。")
small("表 8   五组新数据的策略选择与时延中位数（ms）",True)
table([["每片商品数","估计 r","R 选用","固定 B","固定 D","自动 R"],
       ["10,000","3.34%","D","229.24","65.45","67.67"],
       ["75,000","25.11%","D","247.74","155.99","161.03"],
       ["150,000","49.37%","B","268.49","252.62","274.60"],
       ["240,000","72.40%","B","292.06","379.46","289.79"],
       ["1,000 / 300,000","50.17%","B","283.62","290.56","286.13"]],
      [3.8,2.2,2.2,2.6,2.6,2.6],(1,3,4,5))
small("注：前四组两片商品数相同；最后一组按分片 1、分片 2 的顺序列出。")
para("五组中有四组选择了中位时延较低的固定方案。各组等权计算时，B、D、R 的平均中位时延依次为 264.23、228.81 和 215.85 ms。R 比固定使用 D 降低 5.67%。若请求始终来自第一组，直接使用 D 则更快。")

heading("7.3   逐轮时延差与策略误选分析",2)
para("表 8 中，规则仅在每片 15 万种商品时选错方案。为判断误选是否由少数异常轮次造成，图 12 列出每一轮 B 的时延减去 D 的时延，正值表示 D 较快。")
pic("policy_map","图 12   五组留出分布下 B 与 D 的逐轮时延差（ms）",15.6)
para("这一组有 9 轮是 D 更快，但规则选择了 B。该组的回传比例估计为 49.37%，真实值为 50%，两者都高于 31.62% 的阈值。即使把估计值换成真实值，规则仍然会选 B。因此，只提高统计量的精度不能纠正这次误选。")
h("7.4   决策代价及其来源")
pic("policy_delta","图 13   动态策略与同组较优固定方案的时延中位数之差",15.6)
para("在误选的这一组，R 的时延中位数比 D 高出 21.98 ms。每片 24 万种商品时，差值为负。由于三种策略分别计时，差值也包含运行波动。单独统计 50 次读取分片目录的时间，中位数为 1.54 ms。")
para("比较表 8 的第三组和最后一组即可看出，传输行数相近不代表合并成本相同。第三组两地销售相同的 15 万种商品，30 万条小计最终合为 15 万组。最后一组回传 30.1 万条小计，但第一片的 1,000 种商品全部包含在第二片的 30 万种商品中，合并后仍有 30 万组。前者适合先求和，后者直接传明细更快。")

heading("8   总结与开源说明")
h("8.1   实验结论与适用范围")
para("这条排名查询的瓶颈出现在排序之前。基线计划中，两个远程扫描占根节点耗时的 82.9%。把每批读取量从 100 行增至 5,000 行后，明细仍有 60 万行，但抓取命令由 6,002 次减至 122 次。要继续减少传输量，就要看每个商品能在分片内合并多少笔交易。")
para("每片仅有 1,000 种商品时，两项调整使单会话查询耗时降至原来的约八分之一。在相同的大批量配置下，八会话的两阶段聚合吞吐量是明细方案的 4.11 倍。若每笔交易对应不同商品，局部求和没有减少回传行数，此时传输明细更快。")
para("实验使用静态数据和同机回环连接。实际部署时，可先从执行计划读取两个分片的输出行数，再以同一批量比较两种 SQL。对跨主机查询，还需在实际网络时延和商品分布下重新确定切换条件，不能直接沿用本实验的 31.62%。")
h("8.2   开源项目与数据归档")
para("项目 pg-fdw-lab 的 sql 目录收录明细查询、分片求和及混合查询。run.py 运行主实验，observe.py 采集等待事件并统计传输量，route.py 实现第 7 章的选择规则。批量、并发和混合查询实验由 extend.py 完成，测量记录见 evidence 目录。")
small("表 9   正式查询记录与数据文件索引",True)
table([["阶段","正式查询数","组成","原始文件"],["主实验","144","3 组 × 4 方案 × 12 轮","各组 timings.csv"],
      ["策略验证","150","5 组 × 3 策略 × 10 轮","holdout/routes.csv"],
      ["批次扫描","96","8 档 × 2 路径 × 6 轮","batch.csv"],
      ["并发查询","450","(1+2+4+8) × 3 次 × 2 方案 × 5 轮","clients.csv"],
      ["混合下推","96","4 组 × 3 路径 × 8 轮","mixed.csv"]],[2.5,2.4,6.8,4.3],(1,))
small("注：后三项各独立运行两次，结果分别存放于 evidence/extra 和 evidence/repeat，共计 1,578 条正式查询记录（含主实验及留出实验）。")
h("8.3   复现与结果复核")
para("在项目根目录用 Python 3.12 运行 python summarize.py，可由逐轮计时记录重新计算表 4 和表 6 的中位数。运行 python analysis_extra.py，可核对各组排名、配对差值和并发吞吐量。这两步只读取已归档数据，无需启动数据库。重新建库与采集数据的步骤见 README.md。")


# Leave the bibliography outside the eight numbered sections.
p=doc.add_paragraph()
p.alignment=1
p.paragraph_format.page_break_before=True
p.paragraph_format.space_after=Pt(15)
font(p.add_run("参考文献"),16,bold=True)
manual="https://www.postgresql.org/docs/16/"
refs=[
    ("KOSSMANN D. The state of the art in distributed query processing[J]. ACM Computing Surveys, 2000, 32(4): 422–469.", "https://doi.org/10.1145/371578.371598"),
    ("PostgreSQL Global Development Group. PostgreSQL 16 Documentation: postgres_fdw. Foreign data wrappers and fetch_size[EB/OL].",manual+"postgres-fdw.html"),
    ("PostgreSQL Global Development Group. PostgreSQL 16 Documentation: EXPLAIN[EB/OL].",manual+"sql-explain.html"),
    ("PostgreSQL Global Development Group. PostgreSQL 16 Documentation: The Cumulative Statistics System. Viewing statistics and wait events[EB/OL].",manual+"monitoring-stats.html"),
    ("CHAUDHURI S, SHIM K. Including Group-By in Query Optimization[C]//Proceedings of the 20th International Conference on Very Large Data Bases. 1994: 354–366.", "https://www.vldb.org/dblp/db/conf/vldb/vldb94-354.html"),
    ("EFRON B. Bootstrap methods: Another look at the jackknife[J]. The Annals of Statistics, 1979, 7(1): 1–26.", "https://doi.org/10.1214/aos/1176344552"),
    ("PostgreSQL Global Development Group. PostgreSQL 16 Documentation: Aggregate Functions. Return types of sum[EB/OL].",manual+"functions-aggregate.html"),
    ("PostgreSQL Global Development Group. PostgreSQL 16 Documentation: pg_class. Row count estimates in reltuples[EB/OL].",manual+"catalog-pg-class.html"),
    ("PostgreSQL Global Development Group. PostgreSQL 16 Documentation: pg_stats. Estimates of distinct values[EB/OL].",manual+"view-pg-stats.html"),
]
assert list(dict.fromkeys(cited)) == list(range(1,len(refs)+1))
for number,(entry,url) in enumerate(refs,1):
    p=doc.add_paragraph()
    pf=p.paragraph_format
    pf.left_indent=Pt(22)
    pf.first_line_indent=Pt(-22)
    pf.line_spacing=Pt(17)
    pf.space_after=Pt(10)
    pf.keep_together=True
    font(p.add_run(f"[{number}]  "+entry+"\n"),11)
    link(p,url,url)
doc.save(a.out)
