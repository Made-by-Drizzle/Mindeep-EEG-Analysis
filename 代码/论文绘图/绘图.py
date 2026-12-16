"""读取论文数据中的 CSV 和图表设置，输出对应编号的 PNG 与 SVG。"""
import argparse
from base64 import b64encode
from collections import defaultdict
import csv
from functools import lru_cache
from html import escape
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
SCALE = 2
TEXT = '#202830'
GRID = '#e2e8ec'
COLORS = ('#203641', '#c33732', '#326fbd', '#288275', '#ba7527', '#737775')


@lru_cache
def font(size, bold):
    name = 'msyhbd.ttc' if bold else 'msyh.ttc'
    return ImageFont.truetype(str(Path('C:/Windows/Fonts') / name), round(size*SCALE))


class Canvas:
    """同一套坐标绘制矢量图和 PNG。热图块内嵌像素。"""

    def __init__(self, w, h):
        self.parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
                      'font-family="Microsoft YaHei,Noto Sans CJK SC,sans-serif">',
                      '<rect width="100%" height="100%" fill="white"/>']
        self.image = Image.new('RGB', (w*SCALE,h*SCALE), 'white')
        self.draw = ImageDraw.Draw(self.image)

    def text(self,x,y,label,size=13,anchor='start',bold=False,vertical=False):
        if not label:
            return
        align={'start':'ls','middle':'ms','end':'rs'}[anchor]
        face=font(size,bold)
        weight=' font-weight="bold"' if bold else ''
        coords=f'transform="translate({x:g},{y:g}) rotate(-90)"' if vertical else f'x="{x:g}" y="{y:g}"'
        self.parts.append(f'<text {coords} text-anchor="{anchor}" font-size="{size}"{weight} fill="{TEXT}">{escape(str(label))}</text>')
        if vertical:
            w=round(face.getlength(label))+12
            h=round(size*SCALE*1.55)
            tile=Image.new('RGBA',(w,h))
            ImageDraw.Draw(tile).text((w/2,h/2), label, font=face, fill=TEXT, anchor='mm')
            tile=tile.rotate(90,expand=True)
            self.image.paste(tile,(round(x*SCALE-tile.width*.83),round(y*SCALE-tile.height/2)),tile)
        else:
            self.draw.text((round(x*SCALE),round(y*SCALE)),label,font=face,fill=TEXT,anchor=align)

    def rect(self,x,y,w,h,shade):
        self.parts.append(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{shade}"/>')
        self.draw.rectangle((round(x*SCALE),round(y*SCALE),round((x+w)*SCALE),round((y+h)*SCALE)),fill=shade)

    def line(self, points, shade, size=1.35, dash=False):
        if len(points) < 2:
            return
        style=' stroke-dasharray="5 4"' if dash else ''
        p=' '.join(f'{x:.2f},{y:.2f}' for x,y in points)
        self.parts.append(f'<polyline points="{p}" fill="none" stroke="{shade}" stroke-width="{size:g}"{style}/>')
        width=max(1,round(size*SCALE))
        if not dash:
            self.draw.line([(round(x*SCALE),round(y*SCALE)) for x,y in points],fill=shade,width=width)
            return
        position=0.
        for (a,b),(x,y) in zip(points,points[1:]):
            length=np.hypot(x-a,y-b)
            if length<=0:
                continue
            start=0.
            while start < length-1e-9:
                step=position%9
                visible=step<5-1e-9
                stop=min(length,start+(5-step if visible else 9-step))
                if visible:
                    ends=[((a+(x-a)*i/length)*SCALE,(b+(y-b)*i/length)*SCALE) for i in (start,stop)]
                    self.draw.line(ends,fill=shade,width=width)
                position+=stop-start
                start=stop

    def point(self,x,y,shade):
        rad=2.6
        self.parts.append(f'<circle cx="{x:g}" cy="{y:g}" r="{rad}" fill="{shade}"/>')
        self.draw.ellipse(tuple(round(z*SCALE) for z in (x-rad,y-rad,x+rad,y+rad)),fill=shade)

    def area(self, points, baseline, shade):
        if not points:
            return
        outline=[(points[0][0],baseline), *points, (points[-1][0],baseline)]
        path=' '.join(f'{x:.2f},{y:.2f}' for x,y in outline)
        self.parts.append(f'<polygon points="{path}" fill="{shade}"/>')
        self.draw.polygon([(round(x*SCALE),round(y*SCALE)) for x,y in outline], fill=shade)

    def mesh(self,x,y,w,h,z,palette,lo,hi,*,smooth=False):
        u=np.clip((z-lo)/(hi-lo),0,1)
        levels=np.linspace(0,1,len(palette))
        rgb=np.stack([np.interp(np.nan_to_num(u),levels,palette[:,i]) for i in range(3)],axis=-1)
        rgb[~np.isfinite(z)]=255
        tile=Image.fromarray(rgb.astype(np.uint8))
        with BytesIO() as buf:
            tile.save(buf,format='PNG')
            encoded=b64encode(buf.getvalue()).decode('ascii')
        svg_sampling = 'auto' if smooth else 'pixelated'
        self.parts.append(f'<image x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" preserveAspectRatio="none" '
                          f'image-rendering="{svg_sampling}" href="data:image/png;base64,{encoded}"/>')
        raster_sampling = Image.Resampling.BILINEAR if smooth else Image.Resampling.NEAREST
        tile=tile.resize((max(1,round(w*SCALE)),max(1,round(h*SCALE))),raster_sampling)
        self.image.paste(tile,(round(x*SCALE),round(y*SCALE)))

    def save(self,out,stem):
        for kind in ('SVG','单张图'):
            (out/kind).mkdir(parents=True,exist_ok=True)
        (out/'SVG'/f'{stem}.svg').write_text('\n'.join(self.parts+['</svg>']),encoding='utf-8')
        self.image.save(out/'单张图'/f'{stem}.png')


class Axes:
    """按图表设置换算坐标，并读取各面板的曲线或色值。"""

    def __init__(self, canvas, spec, box):
        self.c=canvas
        self.spec=spec
        self.left,self.top,self.width,self.height=box
        self.xr=spec['x']; self.yr=spec['y']

    def pos(self,x,y,yr=None):
        xa,xb=self.xr
        ya,yb=yr or self.yr
        return self.left+(x-xa)/(xb-xa)*self.width,self.top+self.height-(y-ya)/(yb-ya)*self.height

    def ticks(self, heat):
        s=self.spec
        c=self.c
        l,t,w,h=self.left,self.top,self.width,self.height
        if s.get('heading'):
            c.text(l+w/2,t-9,s['heading'],13,'middle')
        for axis,range_ in [('x',self.xr),('y',self.yr)]:
            marks=s.get(axis+'ticks') or [(v,f'{v:g}') for v in np.round(np.linspace(*range_,5),3)]
            for value,label in marks:
                x,y=self.pos(value,value)
                if axis=='x':
                    c.line([(x,t+h),(x,t+h+4)],TEXT,1)
                    if not heat: c.line([(x,t),(x,t+h)],GRID,1)
                    c.text(x,t+h+17,str(label),11,'middle')
                else:
                    c.line([(l-4,y),(l,y)],TEXT,1)
                    if not heat: c.line([(l,y),(l+w,y)],GRID,1)
                    c.text(l-7,y+4,str(label),11,'end')
        c.line([(l,t),(l,t+h),(l+w,t+h)],TEXT,1)
        c.text(l+w/2,t+h+35,s.get('xlabel',''),12,'middle')
        c.text(l-48,t+h/2,s.get('ylabel',''),12,'middle',vertical=True)

    def heat(self,group):
        xs=sorted({float(r['横坐标']) for r in group})
        ys=sorted({float(r['纵坐标']) for r in group}, reverse=True)
        if len(xs)*len(ys)!=len(group):
            raise ValueError('热图坐标须组成完整且无重复的矩阵。')
        mapping={(float(r['横坐标']),float(r['纵坐标'])):float(r['数值']) if r['数值'] else np.nan for r in group}
        z=np.array([[mapping[(x,y)] for x in xs] for y in ys])
        s=self.spec
        palette=np.array(s['palette'])
        lo,hi=s['scale']
        l,t,w,h=self.left,self.top,self.width,self.height
        self.c.mesh(l,t,w,h,z,palette,lo,hi)
        # 按原图轮廓的像素位置叠画差值分面的边界。
        if s.get('outline'):
            unit=s['outline_size']
            for row,start,end in s['outline']:
                self.c.rect(l+w*start/unit,t+h*row/unit,w*(end-start)/unit,h/unit,'#252523')
        self.ticks(heat=True)
        if s.get('colorbar',True):
            self.c.mesh(l+w+10,t,9,h,np.linspace(hi,lo,100)[:,None],palette,lo,hi)
            marks=s.get('cticks') or [(u,f'{u:g}') for u in np.linspace(hi,lo,5)]
            for val,label in marks:
                y=t+(hi-val)/(hi-lo)*h
                self.c.text(l+w+23,y+4,str(label),10)
            self.c.text(l+w+10,t-7,s.get('cunit',''),10)

    def lines(self, groups):
        s=self.spec
        for start,end,label in s.get('spans',[]):
            left,_=self.pos(start,0)
            right,_=self.pos(end,0)
            self.c.rect(left,self.top,right-left,self.height,'#f6f3e8')
            self.c.text((left+right)/2,self.top+15,label,11,'middle')
        self.ticks(heat=False)
        bar_names=[n for n in groups if s.get('marks',{}).get(n,s.get('mark'))=='柱']
        handles=[]
        for i,(name,rows) in enumerate(groups.items()):
            style=s.get('marks',{}).get(name,s.get('mark','线'))
            shade=s.get('colors',{}).get(name,COLORS[i%len(COLORS)])
            yr=s.get('right') if name==s.get('right_series') else None
            points=[]; data=[]
            for r in sorted(rows,key=lambda r:float(r['横坐标'])):
                x=float(r['横坐标'])
                if r['纵坐标']=='':
                    if points: self.c.line(points,shade,dash=style=='虚线')
                    points=[]
                    continue
                y=float(r['纵坐标'])
                data.append((x,y,r.get('下限'),r.get('上限')))
                points.append(self.pos(x,y,yr))
            off=0
            if style in ('线','虚线'):
                self.c.line(points,shade,dash=style=='虚线')
                if s.get('markers'):
                    for x,y in points:
                        self.c.point(x,y,shade)
            elif style=='面积':
                self.c.area(points,self.pos(0,0)[1],shade)
            elif style=='点':
                for x,y in points:
                    self.c.point(x,y,shade)
            elif style=='柱':
                width=s.get('bar_width',.76)/len(bar_names)
                off=(bar_names.index(name)-(len(bar_names)-1)/2)*width
                for x,y,_,_ in data:
                    a,base=self.pos(x+off-width*.46,0)
                    b,tip=self.pos(x+off+width*.46,y)
                    self.c.rect(a,min(base,tip),b-a,abs(base-tip),shade)
            # CSV 有误差范围时，在对应的柱或中心线上绘出上下端点。
            for x,y,lower,upper in data:
                if lower not in (None,'') and upper not in (None,''):
                    cx,high=self.pos(x+off,float(upper),yr)
                    _,low=self.pos(x+off,float(lower),yr)
                    self.c.line([(cx,high),(cx,low)],TEXT,1)
                    self.c.line([(cx-4,high),(cx+4,high)],TEXT,1)
                    if float(lower)!=y:
                        self.c.line([(cx-4,low),(cx+4,low)],TEXT,1)
            if s.get('legend') and name:
                handles.append((name,shade,style))
        for x,y,label in s.get('comparisons',[]):
            a,cy=self.pos(x-.17,y)
            b,_=self.pos(x+.17,y)
            self.c.line([(a,cy),(b,cy)],TEXT,1.4)
            self.c.text((a+b)/2,cy+1,label,15,'middle',True)
        if s.get('right'):
            for val in np.linspace(*s['right'],5):
                _,y=self.pos(0,val,s['right'])
                self.c.text(self.left+self.width+9,y+4,f'{val:g}',11)
            self.c.text(self.left+self.width+9,self.top-7,s.get('right_label','r'),11)
        for i,(name,shade,style) in enumerate(handles):
            count=min(len(handles),s.get('legend_cols',3))
            row,col=divmod(i,count)
            x=self.left+col*self.width/count
            y=self.top+self.height+55+row*18
            self.c.line([(x,y-4),(x+14,y-4)],shade,1.8,style=='虚线')
            self.c.text(x+19,y,name,11)


def draw_figure(number, data_dir, output, configs=None):
    """从数据目录读指定图号的 CSV，将图片保存到输出目录。"""
    if configs is None:
        configs=json.loads((data_dir/'图表设置.json').read_text(encoding='utf-8'))
    s=configs[f'{number:02d}']
    name=f'{number:02d}_{s["name"]}'
    entries=defaultdict(lambda:defaultdict(list))
    with (data_dir/f'{name}.csv').open(encoding='utf-8-sig',newline='') as file:
        for row in csv.DictReader(file):
            entries[row['面板']][row['曲线']].append(row)
    w=s['width']
    cols=s.get('cols',1)
    ch=s['height']
    panels=s['panels']
    rows=max(p['slot'][0] for p in panels)+1
    c=Canvas(w,66+rows*ch)
    c.text(w/2,37,s['name'],23,'middle',True)
    cell=(w-24)/cols
    for panel in panels:
        key=panel['id']
        if key not in entries:
            raise ValueError(f'图 {number:02d} 缺少面板 {key} 的数据。')
        row,col=panel['slot']
        spec={**s,**panel}
        left=64+col*cell
        top=78+row*ch
        width=cell-spec.get('reserve',114)
        height=ch-spec.get('bottom',94)
        ax=Axes(c,spec,(left,top,width,height))
        if spec.get('heat'):
            ax.heat(next(iter(entries[key].values())))
        else:
            ax.lines(entries[key])
    c.save(output,name)
    return name


def main(default=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data',type=Path,default=ROOT/'论文参考'/'论文数据',help='读取含 CSV 和图表设置的目录')
    parser.add_argument('--out',type=Path,default=ROOT/'最终结果'/'单独论文重绘',help='将 PNG 和 SVG 写入目标目录')
    parser.add_argument('--fig',type=int,nargs='+',help='仅生成指定的原资料图型编号')
    args=parser.parse_args()
    configs=json.loads((args.data/'图表设置.json').read_text(encoding='utf-8'))
    project_data = ROOT/'论文参考'/'论文数据'
    defaults = [2, 6, 7] if args.data.resolve() == project_data.resolve() else [int(k) for k in configs]
    selected = args.fig or ([default] if default else defaults)
    if any(f'{n:02}' not in configs for n in selected):
        parser.error('仅支持当前保留的 EEG 图型，见图表设置。')
    for n in selected:
        print(draw_figure(n,args.data,args.out,configs))


if __name__=='__main__':
    main()

