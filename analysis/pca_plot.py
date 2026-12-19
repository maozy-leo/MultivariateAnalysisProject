"""Create a self-contained SVG from the aggregate PCA tables."""
from pathlib import Path
import argparse
import pandas as pd

def draw(folder):
    d = pd.read_csv(folder/"video_covariance.csv")
    axes = pd.read_csv(folder/"axes.csv")
    pc = axes[(axes["sample"]=="video") & (axes.matrix=="covariance")].iloc[:2]
    ink, sub, teal, ochre = "#19334a","#526777","#007e78","#b0542d"
    pieces = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 615" width="1100" height="615">',
              '<rect width="1100" height="615" fill="#fff"/>',
              '<g font-family="Noto Sans CJK SC,Microsoft YaHei,sans-serif">']
    def text(x,y,t,size=14,c=ink,a="start",w=400):
        pieces.append(f'<text x="{x}" y="{y}" fill="{c}" text-anchor="{a}" font-weight="{w}" font-size="{size}">{t}</text>')
    def line(x,y,u,v,c="#e2ebec",w=1):
        pieces.append(f'<line x1="{x}" y1="{y}" x2="{u}" y2="{v}" stroke="{c}" stroke-width="{w}"/>')
    text(38,44,"同案视频的议题分布有多相似？",26,ink,w=700)
    text(38,76,f'12 起案件   /   28 条案情调查视频   /   案件等权，协方差 PCA   /   前两维解释 {100*pc.share.sum():.1f}% 的视频间变异',15,sub)
    text(61,118,f"PC2  ·  {100*pc.share.iloc[1]:.1f}%",15,ink,w=700)
    X = lambda u:round(390+u*810,1)
    Y = lambda v:round(280-v*748,1)
    for k in range(-4,5):
        line(X(k/10),142,X(k/10),506,"#a4b7c2" if k==0 else "#e3ebee")
        text(X(k/10),528,str(k*10),12,sub,"middle")
    for k in range(-3,2):
        line(66,Y(k/10),714,Y(k/10),"#a4b7c2" if k==0 else "#e3ebee")
        text(54,Y(k/10)+4,str(k*10),12,sub,"end")
    offs={"JV":(-8,-25),"TB":(-26,-8),"TH":(13,20),"MG":(-12,-13),"RH":(11,3),
          "NT":(-12,-12),"RY":(-18,-11),"NW":(10,-2),"JL":(-34,4),"JN":(-24,21),
          "IZ":(12,-8),"CW":(4,31)}
    for cid,g in d.groupby("cid"):
        x,y=X(g.PC1.mean()),Y(g.PC2.mean())
        for row in g.itertuples():
            u,v=X(row.PC1),Y(row.PC2)
            line(x,y,u,v,"#85bcb9",2)
            pieces.append(f'<circle cx="{u}" cy="{v}" r="5" stroke="{teal}" stroke-width="2" fill="white"/>')
        pieces.append(f'<circle cx="{x}" cy="{y}" r="4" fill="{ink}"/>')
        dx,dy=offs[cid]
        text(x+dx,y+dy,cid,13,ink,w=700)
    text(390,553,f"PC1  ·  {100*pc.share.iloc[0]:.1f}%",15,ink,"middle",700)
    text(775,119,"各议题与 PC1 的相关系数",16,ink,w=700)
    line(944,141,944,479,"#b0bdc3")
    terms={"identity":"族裔议题","attention":"媒体关注","care":"关怀","mobilization":"集体行动",
           "victim_scrutiny":"责任审视","safety":"公共安全","politics":"政治制度","justice":"执法司法"}
    for i,(k,title) in enumerate(terms.items()):
        y=161+43*i
        r=pc.iloc[0]["r_"+k]
        color=teal if r>=0 else ochre
        text(837,y+4,title,14,ink,"end")
        line(944,y,round(944+112*r,1),y,color,13)
        text(1080,y+4,f"{r:+.2f}",13,color,"end",600)
    text(774,512,"正负号表示沿主轴的相对方向，",13,sub)
    text(774,535,"不能据此推断个人立场。",13,sub)
    line(37,568,1060,568)
    text(38,594,"空心点代表视频，实心点为同案均值。连线只表示案件归属。坐标按百分点计算，发言最少的两条视频仅有 17 和 28 条。",14,sub)
    pieces.append("</g></svg>")
    (folder/"video.svg").write_text("\n".join(pieces)+"\n",encoding="utf-8")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--tables", type=Path, default=Path(__file__).resolve().parents[1]/"output/tables/pca")
    draw(p.parse_args().tables)
