"""重绘 EEG 论文示例与实测图像。"""
import argparse
import csv
from datetime import datetime
from html import escape
from pathlib import Path
import sys
import webbrowser

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from 实测分析 import BANDS, adc_uv_scale, preprocess_paper, read_recording, relative_bands, welch_relative
from 项目首页 import publish
from 连续脑电分析 import write_spectrograms
OWN_CHANNELS = ('CH1', 'CH2')  # 本项目只使用前两个有意义的脑电通道

sys.path.insert(0,str(Path(__file__).resolve().parent/'论文绘图'))
from 绘图 import Canvas, draw_figure
import json

ROOT=Path(__file__).resolve().parent.parent
PAPER=ROOT/'论文参考'
INK='#183549'
COLORS=('#2163ad','#be4246','#17796c','#815ca6')
WAVELET_FIGURE='04_事件锁定时频图_论文原图.png'
WAVELET_PREVIEW='参考图/图9a_事件锁定时频图.png'


def rows(file):
    with file.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def plot(title,panels,xrange,xlabel,ylabel,bars=False,labels=(),legend=()):
    height=200 if len(panels)>1 else 335
    fig=Canvas(830,92+height*len(panels))
    fig.text(28,31,title,21,bold=True)
    all_values=np.concatenate([v for _,curves in panels for _,v in curves])
    low,high=(0,1) if bars else (float(all_values.min()),float(all_values.max()))
    if not bars:
        pad=max(.01,(high-low)*.07)
        low,high=low-pad,high+pad
    for i,(heading,curves) in enumerate(panels):
        xx,yy,w,h=92,64+i*height,685,height-58
        a,b=xrange
        sx=lambda x:xx+(np.asarray(x)-a)*w/(b-a)
        sy=lambda y:yy+h-(np.asarray(y)-low)*h/(high-low)
        for n in np.linspace(low,high,5):
            fig.line([(xx,float(sy(n))),(xx+w,float(sy(n)))],'#e0e9ed',1)
            fig.text(xx-8,float(sy(n))+4,f'{n:.3g}',11,'end')
        ticks=list(enumerate(labels,1)) if bars else [(x,f'{x:g}') for x in np.linspace(a,b,6)]
        for x,label in ticks:
            fig.text(float(sx(x)),yy+h+17,label,11,'middle')
        fig.line([(xx,yy),(xx,yy+h),(xx+w,yy+h)],'#647a89',1)
        fig.text(xx,yy-9,heading,13)
        fig.text(31,yy+h/2,ylabel,12,'middle',vertical=True)
        fig.text(xx+w/2,yy+h+35,xlabel,12,'middle')
        for j,(x,y) in enumerate(curves):
            if bars:
                for cx,top in zip(x+(j-(len(curves)-1)/2)*.28,y):
                    left,right=float(sx(cx-.12)),float(sx(cx+.12))
                    tip=float(sy(top))
                    fig.rect(left,tip,right-left,float(sy(0))-tip,COLORS[j])
            else:
                good=np.isfinite(y)
                boundaries=np.flatnonzero(np.diff(np.r_[False,good,False]))
                for first,last in boundaries.reshape(-1,2):
                    fig.line(list(zip(sx(x[first:last]),sy(y[first:last]))),COLORS[j],1.5)
        if i==len(panels)-1 and legend:
            for j in range(len(curves)):
                fig.text(xx+j*115,yy+h+57,legend[j],12,bold=True)
                fig.line([(xx+j*115+55,yy+h+53),(xx+j*115+75,yy+h+53)],COLORS[j],2)
    return fig.image


def psd_plot(curves):
    """把 CH1/CH2 的闭眼、睁眼相对功率谱画在同一坐标系中。"""
    fig=Canvas(830,540)
    fig.text(28,31,'闭眼与睁眼 · CH1/CH2 相对功率谱密度',21,bold=True)
    values=np.concatenate([y for _,_,y,_,_ in curves])
    low,high=float(values.min()),float(values.max())
    pad=max(.01,(high-low)*.07)
    low,high=low-pad,high+pad
    xx,yy,w,h=92,64,685,350
    for n in np.linspace(low,high,5):
        fig.line([(xx,float(yy+h-(n-low)*h/(high-low))),(xx+w,float(yy+h-(n-low)*h/(high-low)))],'#e0e9ed',1)
        fig.text(xx-8,float(yy+h-(n-low)*h/(high-low))+4,f'{n:.3g}',11,'end')
    for x in np.linspace(0,45,6):
        fig.text(xx+x*w/45,yy+h+17,f'{x:g}',11,'middle')
    fig.line([(xx,yy),(xx,yy+h),(xx+w,yy+h)],'#647a89',1)
    fig.text(31,yy+h/2,'10×log(相对 PSD)（dB）',12,'middle',vertical=True)
    fig.text(xx+w/2,yy+h+35,'频率（Hz）',12,'middle')
    for label,x,y,color,dash in curves:
        good=np.isfinite(y)
        boundaries=np.flatnonzero(np.diff(np.r_[False,good,False]))
        for first,last in boundaries.reshape(-1,2):
            fig.line(list(zip(xx+np.asarray(x[first:last])*w/45,
                              yy+h-(np.asarray(y[first:last])-low)*h/(high-low))),color,1.5,dash=dash)
    for k,(label,_,_,color,dash) in enumerate(curves):
        lx=xx+(k%2)*310
        ly=yy+h+80+(k//2)*24
        fig.line([(lx,ly-4),(lx+28,ly-4)],color,2,dash=dash)
        fig.text(lx+34,ly,label,11)
    return fig.image


def read_image(path):
    with Image.open(path) as im:
        return im.convert('RGB')


def paper_panel(path):
    """新版附件自带左右对照，这里截取左侧原图卡片。"""
    source=read_image(path)
    return source.crop((34,128,880,source.height-32))


def compose(out,title,left,left_caption,right,right_caption,notes):
    height=1050 if right.height>right.width*.75 or left.height>left.width*.95 else 790
    panel_h=height-290
    canvas=Image.new('RGB',(1500,height),'#edf4f6')
    paint=ImageDraw.Draw(canvas)
    def say(at,msg,size):
        font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',size)
        paint.text(at,msg,fill=INK,font=font)
    say((24,18),title,30)
    for x,w,img,caption in [(24,570,left,left_caption),(617,860,right,right_caption)]:
        say((x,69),caption,21)
        tile=ImageOps.pad(img,(w,panel_h),color='white')
        canvas.paste(tile,(x,108))
    for i,line in enumerate(notes):
        say((25,131+panel_h+i*34),line,19)
    canvas.save(out)


def page(folder,title,links,note='',back=False):
    parts=[f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{escape(title)}</title>',
           '<style>body{margin:36px auto;padding:0 18px;max-width:950px;background:#edf4f6;color:#173649;font:17px/1.7 "Microsoft YaHei",sans-serif}main{background:white;border-radius:14px;padding:22px 30px}a{color:#0b665d}li{margin:8px 0}</style>',
           f'<main><h1>最终图像</h1><h2>{escape(title)}</h2><p>{escape(note)}</p>']
    if back:
        parts.append('<p><a href="../最终图像.html">返回总目录</a></p>')
    parts.append('<ul>')
    parts.extend(f'<li><a href="{escape(url,quote=True)}">{escape(label)}</a></li>' for url,label in links)
    (folder/'最终图像.html').write_text(''.join(parts)+'</ul></main>',encoding='utf8')


def archive_redraw(examples,name,stem):
    """把论文重绘的 PNG 和 SVG 保存为与界面图号一致的素材。"""
    for old_dir,suffix in [('SVG','.svg'),('单张图','.png')]:
        ordered=examples/'重绘素材'/old_dir
        ordered.mkdir(parents=True,exist_ok=True)
        (examples/old_dir/(name+suffix)).replace(ordered/(stem+suffix))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-open',action='store_true')
    parser.add_argument('--out',type=Path,help='指定同批次结果目录')
    args=parser.parse_args()
    raw_data=ROOT/'数据导入'
    out=args.out.resolve() if args.out else ROOT/'最终结果'/datetime.now().strftime('批次_%Y%m%d_%H%M%S_%f')
    examples=out/'论文示例'
    examples.mkdir(parents=True,exist_ok=True)
    dat=PAPER/'论文数据'
    config=json.loads((dat/'图表设置.json').read_text(encoding='utf-8-sig'))
    sources={int(row['编号']):row for row in rows(dat/'来源.csv')}
    original={int(img.name[:2]):img for img in sorted(list((PAPER/'原图裁切').glob('*.png')) + list((PAPER/'原图裁切').glob('*.webp')))}
    # 图 6a 单独裁切，图 9 保持原有色标。
    psd_original=read_image(original[6]).crop((52,143,678,812))
    wavelet=read_image(original[17])
    wavelet.crop((49,146,952,1646)).save(examples/WAVELET_FIGURE)
    (examples/WAVELET_PREVIEW).parent.mkdir(exist_ok=True)
    wavelet.crop((198,146,782,641)).save(examples/WAVELET_PREVIEW)
    wavelet_paths=tuple(f'../论文示例/{path}' for path in (WAVELET_PREVIEW,WAVELET_FIGURE))

    names={}
    links=[]
    eeg_figures=(6,2,7)
    for count,n in enumerate(eeg_figures,1):
        name=draw_figure(n,dat,examples,config)
        names[n]=name
        src=sources[n]
        label=f'{count:02d} {name[3:]}'
        fname=label.replace(' ','_',1)+'.png'
        reference=psd_original if n==6 else paper_panel(original[n])
        compose(examples/fname,label,reference,f"论文原图 · {src['论文']} 图 {src['原图号']}",
                read_image(examples/'单张图'/(name+'.png')),'论文数据重绘',
                ['原图与重绘均对应同一论文分面。重绘数据的来源与限制见论文参考中的来源表。'])
        archive_redraw(examples,name,Path(fname).stem)
        links.append((fname,label))
    links.append((WAVELET_FIGURE,'04 事件锁定时频图（论文图 9 原图）'))
    for staging in ('SVG','单张图'):
        path=examples/staging
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    page(examples,'论文示例',links,'01–03 含论文原图与重绘，04 为论文图 9 原图。',True)
    index=[('论文示例/最终图像.html',f'论文示例 · {len(links)} 张')]
    phase=100*np.array([float(r['纵坐标']) for r in rows(dat/(names[7]+'.csv')) if r['面板']=='b' and float(r['横坐标'])==2])
    settings=json.loads((raw_data/'adc配置.json').read_text(encoding='utf-8-sig'))
    scale=adc_uv_scale(settings)
    protocol=json.loads((raw_data/'睁闭眼协议.json').read_text(encoding='utf-8-sig'))
    duration=float(protocol['segment_seconds'])
    offset=float(protocol['offset_seconds'])
    order=protocol['conditions']
    if duration<=0 or offset<0 or set(order)!={'闭眼','睁眼'}:
        raise ValueError('请核对睁闭眼协议中的时长、起点和条件。')
    states=('闭眼','睁眼')
    audit=[]
    block_audit=[]
    summary=[]
    for file in sorted(raw_data.glob('EEG_*.csv')):
        t,uv_all,labels_all,metadata,rails=read_recording(file,settings)
        # 导出第一采样点的原始码与实际绘图输入，方便逐通道复核。
        with file.open(encoding='utf-8-sig',newline='') as source:
            body=csv.DictReader(line for line in source if line.strip() and not line.startswith('#'))
            first=next(body)
        keep=[i for i,label in enumerate(labels_all) if label in OWN_CHANNELS]
        if not keep:
            raise ValueError(f'{file.name} 中没有 CH1/CH2 通道。')
        labels=[labels_all[i] for i in keep]
        uv_raw=uv_all[:,keep]
        for i,label in enumerate(labels):
            raw=int(first[f'{label.lower()}_raw'])
            audit.append((file.name,label,metadata['SampleRate'],len(t),settings['encoding'],settings['adc_ref_uv'],
                          settings['adc_offset_raw'],settings['ks1092_gain'],raw,raw>>2,scale,uv_raw[0,i],rails))
        folder=out/file.stem
        folder.mkdir(exist_ok=True)
        t=t-t[0]
        span=duration*len(order)
        fs=float(metadata['SampleRate'])
        # 论文 3.1：整段信号先完成去增益、50 Hz 陷波、0.3–45 Hz 滤波与 DWT 去眼动，再进入分段。
        uv=np.column_stack([preprocess_paper(uv_raw[:,j],fs)[0] for j in range(len(labels))])
        if t[-1]+1/fs+1e-8<offset+span:
            raise ValueError(f'{file.name} 不足以覆盖完整的睁闭眼协议。')
        blocks=[]
        for n,state in enumerate(order):
            start=offset+n*duration
            stop=start+duration
            mask=(t>=start)&(t<stop)
            blocks.append((state,start,t[mask],uv[mask]))
            block_audit.append((file.name,n+1,state,start,stop,int(mask.sum()),'纳入'))
        tail=(t>=offset+span)
        if tail.any():
            block_audit.append((file.name,'','协议后尾段',offset+span,t[-1]+1/fs,int(tail.sum()),'排除'))
        if offset>0:
            block_audit.append((file.name,'','协议前片段',0,offset,int((t<offset).sum()),'排除'))
        wave_panels=[]
        for state in states:
            _,start,bt,by=next(block for block in blocks if block[0]==state)
            view_start=start+min(10,max(0,duration-5))
            window=(bt>=view_start)&(bt<view_start+5)
            wave_panels.append((f'{state} · 记录第 {view_start:g}–{view_start+5:g} 秒',
                                [(bt[window]-view_start,y[window]) for y in by.T]))
        wave=plot('睁闭眼脑电 · CH1/CH2 代表波形',wave_panels,(0,5),'片段内时间（秒）','振幅（微伏）',
                  legend=[f'通道 {j+1}' for j in range(len(labels))])
        psd_curves=[]
        bp_panels=[]
        alpha_by_state={state:[] for state in states}
        for j,label in enumerate(labels):
            band_curves=[]
            for state in states:
                period_psd=[]
                for kind,_,bt,by in blocks:
                    if kind!=state:
                        continue
                    freq,rel,_=welch_relative(by[:,j],fs)
                    period_psd.append(rel)
                relative=np.mean(period_psd,axis=0)
                use=(freq>=.3)&(freq<=45+1e-8)
                bands=relative_bands(freq,relative)
                psd_curves.append((f'{label} {state}',freq[use],10*np.log10(np.maximum(relative[use],1e-15)),
                                   '#111111' if j==0 else '#be4246',state=='睁眼'))
                band_curves.append((np.arange(1,6),bands))
                alpha_by_state[state].append(100*bands[2])
                summary.append((file.name,label,state,len(period_psd),*(100*bands)))
            bp_panels.append((f'通道 {j+1}',band_curves))
        ec,eo=map(np.asarray,(alpha_by_state[state] for state in states))
        ps=psd_plot(psd_curves)
        ps.save(folder/'01_相对功率谱密度_曲线.png')
        bp=plot('闭眼与睁眼 · 五频带相对功率',bp_panels,(.5,5.5),'频带','功率比例',True,[b[0] for b in BANDS],states)
        diff=ec-eo
        outlinks=[('01_相对功率谱密度_曲线.png','01 相对功率谱密度（核心曲线）')]
        for number,(n,image,notes) in enumerate([
            (6,ps,['每状态的三个 60 秒段分别计算 Welch 功率谱，等权平均后归一到 0.3–45 赫兹。','预处理按论文 3.1：去增益后 50 Hz 陷波、0.3 Hz 高通、45 Hz 低通、DWT 去眼动；频谱窗口不跨越闭睁眼边界。实测不使用协议结束后的尾段。']),
            (2,wave,['右图取第一个闭眼段和第一个睁眼段内各五秒，使用相同纵轴。']),
            (7,bp,[f'α 波：实测闭眼 {ec.min():.1f}%–{ec.max():.1f}%，睁眼 {eo.min():.1f}%–{eo.max():.1f}%；论文设备约 {phase.max():.1f}% 和 {phase.min():.1f}%。',
                    f'逐通道闭眼减睁眼：{diff.min():+.1f} 至 {diff.max():+.1f} 个百分点。结果为描述性对照。']),
        ],1):
            label=f'{number:02d} {names[n][3:]}'
            fname=label.replace(' ','_',1)+'.png'
            src=sources[n]
            reference=psd_original if n==6 else paper_panel(original[n])
            compose(folder/fname,label+' · '+file.stem,reference,f"论文原图 · {src['论文']} 图 {src['原图号']}",
                    image,'本份记录 · CH1/CH2 实测',notes)
            outlinks.append((fname,label))
        tf_page=write_spectrograms(Canvas,folder,file.stem,labels,blocks,duration,wavelet_paths)
        outlinks.append((tf_page,'04 睁闭眼连续时频图'))
        page(folder,file.stem,outlinks,'去增益后按论文 3.1 预处理，再按六段睁闭眼协议分析；仅使用 CH1/CH2。',True)
        index.append((file.stem+'/最终图像.html',file.stem+f' · {len(outlinks)} 项实测图'))
    with (out/'ADC换算核验.csv').open('w',encoding='utf-8-sig',newline='') as file:
        writer=csv.writer(file)
        writer.writerow(('记录','通道','采样率_Hz','每通道样本数','计数编码','参考电压_µV','偏置码',
                         '前置增益','首样本_存储计数','首样本_去偏计数','每去偏计数_µV','首样本_绘图电压_µV','整份记录近量程样本数'))
        writer.writerows(audit)
    for filename,header,values in [
        ('睁闭眼分段核验.csv',('记录','区段','条件','起点秒','终点秒','每通道采样点','处理'),block_audit),
        ('闭睁眼频带结果.csv',('记录','通道','条件','区段数','δ_%','θ_%','α_%','β_%','γ_%'),summary),
    ]:
        with (out/filename).open('w',encoding='utf-8-sig',newline='') as file:
            writer=csv.writer(file)
            writer.writerow(header)
            writer.writerows(values)
        index.append((filename,filename.removesuffix('.csv')))
    index.append(('ADC换算核验.csv','ADC 换算核验'))
    page(out,'脑电图型中文版对照',index,'按论文示例或实测记录打开。')
    home=publish(ROOT,out) if out.is_relative_to(ROOT) else out/'最终图像.html'
    print(home)
    if not args.no_open:
        webbrowser.open(home.as_uri())


if __name__=='__main__':
    main()


