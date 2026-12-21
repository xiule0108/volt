"""Rebuild the two language editions of each standalone chart from the measured data."""
from pathlib import Path
from html import escape
import json
here=Path(__file__).resolve().parent
a=json.loads((here.parent/'evidence/summary.json').read_text())
def chart(title,subtitle):
    global s
    s=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 390" width="900" height="390" role="img">',
        '<title>'+escape(title)+'</title>',
        '<rect width="900" height="390" rx="16" fill="#f6f8fb"/>',
        '<g font-family="Inter, system-ui, PingFang SC, Microsoft YaHei, sans-serif" font-size="16" fill="#132c40">']
    text(32,44,title,25,700)
    text(32,75,subtitle,16,400,'#42596b')
def text(x,y,content,size=16,weight=500,color='#132c40',anchor='start'):
    s.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{escape(content)}</text>')
def line(x,y,xx,yy,color,width=1):
    s.append(f'<path d="M {x} {y} L {xx} {yy}" stroke="{color}" stroke-width="{width}" stroke-linecap="round"/>')
def save(name):
    (here/name).write_text('\n'.join(s+['</g></svg>'])+'\n')
for zh in (True,False):
    def label(c,en):return c if zh else en
    suffix='.zh-CN.svg' if zh else '.svg'
    chart(label('三张配电网的单次调用提速倍数','Single-call speedup across three distribution grids'),
          label('以 pandapower 为 1 倍。各段覆盖三台机器的配对中位数，每台每网 18 组。','Each interval spans three machine medians, 18 paired calls per grid per machine.'))
    def X(speed):return 207+speed*146
    for i in (0,1,2,3):
        line(X(i),113,X(i),338,'#7390a7' if i==1 else '#dce4eb',2 if i==1 else 1)
        text(X(i),362,str(i)+'×',14,400,'#406078','middle')
    for i,(key,desc) in enumerate([('simple_four_bus_system','Simple · 4'),('create_cigre_network_mv','CIGRE · 15'),('mv_oberrhein','Oberrhein · 179')]):
        y=147+i*76
        text(32,y+5,desc,16,650)
        for j,(field,color,version) in enumerate([('old','#7d5d48','RC5'),('speed','#006a69','RC6')]):
            z=[a['native'+str(h)]['feeders'][key]['original'][field] for h in (1,2,3)]
            lo,hi=min(z),max(z)
            yy=y-12+24*j
            line(X(lo),yy,X(hi),yy,color,9)
            text(X(hi)+12 if j else X(1)+10,yy+5,f'{version}  {lo:.2f}–{hi:.2f}×',15,650,color)
    save('feeders'+suffix)
    d=next(r for r in map(json.loads,(here.parent/'evidence/native3/ties.jsonl').open()) if r.get('index')==0)['pg'][125]
    assert d[0]==4231
    chart(label('同一台机组，分配规则决定出力','One generator, two dispatch conventions'),
          label('母线 4231 · 原台账第 126 行 · 无损直流调度 · MW','Bus 4231 · generator row 126 · lossless DC dispatch · MW'))
    for j,(name,k) in enumerate([(label('原输入计划','Input schedule'),1),(label('MATPOWER 原报价','Original MATPOWER'),2),('VOLT RC5',3),(label('MATPOWER 同规则','Matched MATPOWER'),4),('VOLT RC6',5)]):
        y=117+j*50
        text(32,y+6,name,16,600)
        color=('#5d7183','#9b5628','#9b5628','#006a69','#006a69')[j]
        w=520*d[k]/2800
        s.append(f'<rect x="245" y="{y-10}" width="{w}" height="20" rx="3" fill="{color}"/>')
        text(256+w,y+6,f'{d[k]:,.2f}',16,650,color)
    text(245,365,label('同规则的两次计算都以原输入计划为起点。','Both matched solves use the original input schedule as their anchor.'),14,450,'#42596b')
    save('dispatch'+suffix)
