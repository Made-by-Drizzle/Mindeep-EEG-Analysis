"""把已完成的批次发布到固定项目首页。"""
from html import escape
from pathlib import Path
from urllib.parse import quote


def publish(root, batch):
    """只链接存在的结果，建立可离线打开的项目首页。"""
    root, batch = Path(root).resolve(), Path(batch).resolve()
    if not batch.is_relative_to(root) or not (batch/'最终图像.html').is_file():
        raise ValueError('批次结果尚未生成。')
    actual = sorted(p for p in batch.glob('EEG_*') if (p/'最终图像.html').is_file())
    reference = batch/'论文示例'
    def count(folder):
        return len({f.name[:2] for f in folder.glob('[0-9][0-9]_*')
                    if f.is_file() and f.suffix in {'.png', '.html'}})
    def href(file):
        return escape(quote(file.relative_to(root).as_posix(),safe='/'),quote=True)
    cards = []
    for folder in actual:
        label=folder.name.removeprefix('EEG_').replace('_',' · ')
        sample=sorted(folder.glob('03_*.png'))
        index=href(folder/'最终图像.html')
        preview=f'<a href="{index}"><img src="{href(sample[0])}" alt="相对频带功率对照" loading="lazy"></a>' if sample else ''
        cards.append(f'<article>{preview}<div><a href="{index}">{escape(label)}</a><small>{count(folder)} 项图像</small></div></article>')
    style='''<style>
    *{box-sizing:border-box}body{margin:0;background:#edf3f4;color:#142d3b;font:16px/1.6 "Microsoft YaHei",sans-serif}
    main{max-width:1160px;margin:auto;padding:48px clamp(16px,5vw,54px)}
    header{padding:18px 0 26px;border-bottom:1px solid #cddce0}h1{font-size:clamp(31px,6vw,56px);margin:0;line-height:1.18}
    h2{font-size:22px;margin:32px 0 12px}p{margin:9px 0 20px;color:#48626c}
    nav{display:flex;gap:12px;flex-wrap:wrap}a{color:#086057;text-decoration:none}a:hover{text-decoration:underline}
    nav a{padding:8px 14px;border:1px solid #c9dcdd;background:white;border-radius:7px}
    .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr));gap:16px}
    article{background:#fff;border:1px solid #d5e3e6;border-radius:10px;overflow:hidden}
    article img{display:block;width:100%;aspect-ratio:1500/790;object-fit:contain;background:#eaf1f4}
    article div{padding:12px 15px;display:flex;align-items:center;justify-content:space-between;gap:10px}
    article div a{font-weight:700}small{color:#48626c}footer{margin-top:30px;border-top:1px solid #cddce0;padding-top:12px}
    </style>'''
    source=href(reference/'最终图像.html')
    report=href(batch/'最终图像.html')
    total=sum(count(p) for p in actual)
    document=(f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
              f'<title>最终图像</title>{style}<main><header><h1>最终图像</h1>'
              f'<p>{len(actual)} 份记录 · {total} 项实测图像 · {count(reference)} 张论文示例</p>'
              f'<nav><a href="{source}">论文示例</a><a href="{report}">完整批次索引</a></nav></header>'
              f'<h2>实测记录</h2><div class="grid">{"".join(cards)}</div>'
              f'<footer><small>当前批次 {escape(batch.name.removeprefix("批次_")[:15])}</small></footer></main></html>')
    target=root/'最终图像.html'
    temp=target.with_suffix('.tmp')
    temp.write_text(document,encoding='utf-8')
    temp.replace(target)
    return target
