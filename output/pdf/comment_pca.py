"""Render the two-page Chinese summary for this sample. Requires Pycairo and Noto Sans CJK SC."""
from pathlib import Path
import xml.etree.ElementTree as ET
import cairo

here = Path(__file__).resolve().parent
pdf = cairo.PDFSurface(str(here/"comment_pca.pdf"), 595, 842)
pdf.set_metadata(cairo.PDF_METADATA_TITLE, "公共交通案件评论区的议题差异 · 四个层级的 PCA")
ctx = cairo.Context(pdf)
navy, teal, muted = "#19334a", "#007e78", "#486276"

def color(h):
    ctx.set_source_rgb(*(int(h[i:i+2],16)/255 for i in (1,3,5)))

def label(x,y,t,sz=10.6,c=navy,w=400,anchor="start"):
    ctx.select_font_face("Noto Sans CJK SC",0,1 if w>500 else 0)
    ctx.set_font_size(sz)
    width = ctx.text_extents(t).x_advance
    x -= {"start":0,"end":1,"middle":.5}[anchor]*width
    color(c)
    ctx.move_to(x,y)
    ctx.show_text(t)

def block(y,lines):
    for i,t in enumerate(lines):
        label(40,y+17*i,t)

def rectangle(x,y,w,h,c):
    color(c)
    ctx.rectangle(x,y,w,h)
    ctx.fill()

def frame(n,section,title):
    label(40,39,"应用多元统计分析    /    公共交通案件的 YouTube 评论",9.5,teal,700)
    label(555,39,section,9.5,teal,700,"end")
    rectangle(40,50,515,1.5,teal)
    label(40,87,title,20,navy,700)
    rectangle(40,792,515,1,"#cadada")
    label(40,811,"数据版本  72b38ae     /     12 案     ·     28 条案情调查视频     ·     37,297 条发言",9,muted)
    label(555,811,f"PCA     /     {n}  of  2",9,teal,700,"end")

def table(y,rows,xs):
    for i,row in enumerate(rows):
        rectangle(40,y+25*i,515,25,navy if not i else ("#eaf4f3" if i%2 else "#f6f8fa"))
        for j,(x,t) in enumerate(zip(xs,row)):
            label(x,y+25*i+16.6,t,10.2,"#ffffff" if not i else navy,600 if not i else 400,"end" if j else "start")

def heading(y,t):
    label(40,y,t,13.5,teal,700)

def chart():
    ctx.save()
    ctx.translate(33,166)
    ctx.scale(.48,.48)
    for e in ET.parse(here.parent/"tables/pca/video.svg").getroot().iter():
        kind=e.tag.split("}")[-1]
        a=e.attrib
        if kind=="text":
            label(float(a["x"]),float(a["y"]),e.text,float(a["font-size"]),a["fill"],int(a["font-weight"]),a["text-anchor"])
        if kind=="line":
            color(a["stroke"])
            ctx.set_line_width(float(a["stroke-width"]))
            ctx.move_to(float(a["x1"]),float(a["y1"]))
            ctx.line_to(float(a["x2"]),float(a["y2"]))
            ctx.stroke()
        if kind=="circle":
            ctx.arc(float(a["cx"]),float(a["cy"]),float(a["r"]),0,6.283185307)
            color("#ffffff" if a["fill"]=="white" else a["fill"])
            ctx.fill_preserve()
            color(a.get("stroke",a["fill"]))
            ctx.set_line_width(float(a.get("stroke-width","0.1")))
            ctx.stroke()
    ctx.restore()

frame(1,"01    /    视频之间","不同报道下，讨论的侧重点如何变化？")
block(115,["以视频为观测，比较八个议题的提及率。每案权重相同，同案视频平分权重。视频层的前两个",
           "主成分概括了 69.0% 的变异。沿第一主成分，一端的评论区更多提到族裔与媒体关注，另一端",
           "更多提到执法司法与政治制度。两端的议题可以在同一条评论中共存。"])
chart()
heading(485,"同案视频有多接近？")
block(506,["按视频得分做加权方差分解，PC1 变异的 94.0% 来自案件均值之间，PC2 对应 78.1%。这只",
           "描述当前样本的得分分布，无法分离媒体选片、案情、年份和标注批次的贡献。"])
block(553,["Nicola Tanzi 案（NT）的两条视频中，司法提及率分别为 43.9% 和 43.2%，族裔提及率为",
           "7.5% 和 3.1%。Michelle Go 案（MG）对应的司法提及率为 14.1% 和 14.4%，族裔提及率",
           "为 36.6% 和 31.8%。两案展示了第一轴的方向，不能代表各自的受害者族裔组。"])
heading(626,"换一种分析口径，前两维还能解释多少？")
table(642,[["视频样本与权重","视频数","协方差 PCA","相关矩阵 PCA"],
           ["主分析，案件等权","28","69.0%","54.7%"],
           ["所有视频等权","28","66.1%","53.0%"],
           ["只用顶层评论，案件等权","28","66.0%","52.2%"],
           ["至少 50 条发言，案件等权","26","71.3%","54.0%"]],[50,289,414,542])
ctx.show_page()
frame(2,"02    /    层级比较","从单条发言到案件，PCA 回答的问题不同")
block(116,["在八项均可判定的 35,982 条发言中，27.1% 未涉及八项议题，46.1% 涉及一项，26.8% 涉及",
           "至少两项。即使单条发言很少同时涉及多个议题，视频间的议题提及率依然可能一起变化。"])
heading(173,"四种观测单位下的前两维累计解释率")
table(188,[["分析单位","观测数","协方差 PCA","相关矩阵 PCA"],
           ["完整发言","35,982","45.1%","33.8%"],
           ["有回复、八项比例可算的评论串","2,772","50.3%","35.0%"],
           ["案情调查视频","28","69.0%","54.7%"],
           ["案件，案内视频等权平均","12","76.1%","65.7%"]],[50,286,414,542])
block(336,["各行先给案件同等权重，再在案内等分。协方差 PCA 保留比例原尺度，偏重百分点波动大的",
           "议题。相关矩阵 PCA 将各项标准化后再分析。不同层级的样本和方差来源不同，不能把表中",
           "的百分比当作在同一预测任务上的得分。聚合也会掩盖案内差异。"])
heading(408,"如何处理原始发言和评论串？")
block(430,["剔除情绪标签 anger，保留八项议题。每个标签单独处理不确定值，全零发言保留。发言级",
           "PCA 使用完整记录。按视频与平台根评论标识组成评论串，顶层和回复均计入比例。每项用",
           "提及该项的发言数除以该项可判定发言数。23,645 个有效串中有 2,777 个含非空回复，其中",
           "5 个串至少有一项无法计算。案件等权下，保留的 2,772 串的权重有效样本量约为 679。"])
block(514,["提高到至少 5 条回复时，相关矩阵 PCA 前两维解释 40.1%，但只剩 580 串，最少的案件只剩",
           "4 串。提高到至少 10 条回复还会失去两案。基于覆盖范围，保留至少 1 条回复作主对照。"])
heading(568,"小样本下的稳定性与局限")
block(591,["每次留出一整案，重新用其余案件拟合视频层协方差 PCA。前两维解释率为 64.8%–72.8%，",
           "第一轴与全样本方向的绝对余弦最低为 0.975，第二轴为 0.886。把留出案的视频投影到训练",
           "得到的二维平面，重构平方误差比只用训练均值降低 54.7%。结果按案件等权汇总。"])
block(657,["每组只有四案，原四案与新增八案使用不同标注模型。少数视频的比例分母很小，案件等权",
           "不能消除测量误差。视频层面只作描述，不能据此断言发言者立场、族裔效应或社会运动声量。"])
heading(715,"复现入口")
label(40,738,"在仓库根目录依次执行  python analysis/pca.py  和  python analysis/pca_plot.py。",10.4)
label(40,758,"完整系数、视频得分、逐案删除和其他口径的结果见  output/tables/pca/README.md。",10.4)
ctx.show_page()
pdf.finish()
