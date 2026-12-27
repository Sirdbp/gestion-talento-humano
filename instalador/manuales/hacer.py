import html,re,sys
from pathlib import Path
import os
os.chdir(Path(__file__).resolve().parent)
LOGO=Path('../../aplicacion/static/logo.svg').read_text()
CSS='''@page{size:Letter;margin:19mm 18mm 18mm}*{box-sizing:border-box}body{font:10.6pt/1.5 Inter,"Segoe UI",Arial,sans-serif;color:#1d1d1f;margin:0}
.tapa{height:236mm;display:flex;flex-direction:column;justify-content:center;break-after:page}.tapa svg{width:52mm;height:auto;margin-bottom:16mm}.tapa h1{font-size:33pt;line-height:1.12;margin:0 0 5mm;letter-spacing:-.02em}.tapa p{font-size:13pt;color:#515154;max-width:130mm;margin:0}.tapa .pie{margin-top:26mm;font-size:10pt}
.indice{break-after:page}.indice ol{list-style:none;padding:0;margin:0}.indice li{border-bottom:1px solid #e3e3e6;padding:3mm 0}.indice a{color:inherit;text-decoration:none;display:flex;gap:5mm}.indice b{color:#00719f;width:7mm}
h2{font-size:19pt;line-height:1.2;letter-spacing:-.015em;margin:0 0 4mm;break-after:avoid}h2 b{color:#00719f;margin-right:3mm}section{margin-top:12mm}.indice+section{margin-top:0}section.nueva{break-before:page;margin-top:0}h3{font-size:12.5pt;margin:7mm 0 2mm;break-after:avoid}
p{margin:0 0 3mm}ol.pasos{list-style:none;counter-reset:p;padding:0;margin:0 0 4mm}p,li{orphans:2;widows:2}figure{break-before:avoid}ol.pasos>li:nth-last-child(1){break-before:avoid}ol.pasos>li{counter-increment:p;position:relative;padding:.4mm 0 2.6mm 10mm;break-inside:avoid}ol.pasos>li:before{content:counter(p);position:absolute;left:0;top:.6mm;width:6.4mm;height:6.4mm;border-radius:50%;background:#00719f;color:#fff;font-weight:600;font-size:9pt;display:grid;place-items:center}
ul{margin:0 0 3mm;padding-left:5mm}li{margin-bottom:1.2mm}figure{margin:4mm 0 5mm;break-inside:avoid}figure img{max-width:100%;max-height:84mm;width:auto;border:1px solid #d2d2d7;border-radius:3mm;display:block}figcaption{font-size:9pt;color:#6e6e73;margin-top:1.5mm}.dos{display:grid;grid-template-columns:1fr 1fr;gap:6mm;break-inside:avoid}.cel img{max-height:92mm;width:auto}
.nota,.ojo{border-radius:3mm;padding:3mm 4.5mm;margin:3mm 0 4mm;break-inside:avoid;background:#e9f4f8}.ojo{background:#fdf1dc}.nota p:last-child,.ojo p:last-child{margin:0}
table{break-inside:avoid;border-collapse:collapse;width:100%;margin:2mm 0 5mm;font-size:9.8pt}th,td{text-align:left;vertical-align:top;padding:2mm 2.5mm;border-bottom:1px solid #e3e3e6}th{color:#515154;font-weight:600}tr{break-inside:avoid}thead{display:table-header-group}code{font:9.4pt Consolas,"DejaVu Sans Mono",monospace;background:#f2f2f5;border-radius:1mm;padding:.2mm 1mm;overflow-wrap:anywhere}.lista{list-style:none;padding:0}.lista li{padding-left:8mm;position:relative;margin-bottom:2.4mm;break-inside:avoid}.lista li:before{content:"";position:absolute;left:0;top:1mm;width:4mm;height:4mm;border:1.2px solid #00719f;border-radius:1mm}'''
def existe(n):return Path(f'img/{n}.png').exists()
def i(t):
    t=html.escape(t,quote=False);t=re.sub(r'\*\*(.+?)\*\*',r'<strong>\1</strong>',t);t=re.sub(r'`(.+?)`',r'<code>\1</code>',t);return re.sub(r'(https?://[^\s<]+[^\s<.,)])',r'<a href="\1">\1</a>',t) if '<code>' not in t else t
def cuerpo(t):
    o,l=[],t.strip('\n').split('\n');k=n_=0
    while k<len(l):
        s=l[k]
        def bloque(pre):
            nonlocal k;r=[]
            while k<len(l) and l[k].startswith(pre):r.append(l[k][len(pre):]);k+=1
            return r
        if s.startswith('### '):o.append(f'<h3>{i(s[4:])}</h3>');k+=1
        elif s.startswith('+ '):r=bloque('+ ');ini=n_ if o and o[-1].startswith(('<figure','<div class="dos"')) else 0;n_=ini+len(r);o.append(f'<ol class="pasos" style="counter-reset:p {ini}">'+''.join(f'<li>{i(x)}</li>' for x in r)+'</ol>')
        elif s.startswith('- '):o.append('<ul>'+''.join(f'<li>{i(x)}</li>' for x in bloque('- '))+'</ul>')
        elif s.startswith('[] '):o.append('<ul class="lista">'+''.join(f'<li>{i(x)}</li>' for x in bloque('[] '))+'</ul>')
        elif s.startswith('> '):o.append('<div class="nota">'+''.join(f'<p>{i(x)}</p>' for x in bloque('> '))+'</div>')
        elif s.startswith('! '):o.append('<div class="ojo">'+''.join(f'<p>{i(x)}</p>' for x in bloque('! '))+'</div>')
        elif s.startswith('|'):
            r=[[i(c.strip()) for c in x.strip('|').split('|')] for x in bloque('|')]
            r=[[c for c in x] for x in r];o.append('<table><thead><tr>'+''.join(f'<th>{c}</th>' for c in r[0])+'</tr></thead>'+''.join('<tr>'+''.join(f'<td>{c}</td>' for c in x)+'</tr>' for x in r[1:])+'</table>')
        elif s.startswith('@@'):
            a=[x.strip().split('|') for x in s[2:].split('&&')];a=[x for x in a if existe(x[0])];a and o.append('<div class="dos">'+''.join(f'<figure class="{"cel" if n.startswith(("cel","guia")) else ""}"><img src="img/{n}.png"><figcaption>{i(c)}</figcaption></figure>' for n,c in a)+'</div>');k+=1
        elif s.startswith('@'):
            n,c=s[1:].split('|');an=' style="max-width:%s"'%('120mm' if n.startswith('w-') else '100%');existe(n) and o.append(f'<figure><img{an} src="img/{n}.png"><figcaption>{i(c)}</figcaption></figure>');k+=1
        elif s.strip():o.append(f'<p>{i(s)}</p>');k+=1
        else:k+=1
    return '\n'.join(o)
def armar(n,titulo,sub,texto):
    ps=re.split(r'^## ',texto,flags=re.M)[1:];sec=[]
    for k,p in enumerate(ps,1):
        t,c=p.split('\n',1);sg=t.lstrip('~').startswith('=');t=t.lstrip('~=');sec.append((k,t,f'<section id="s{k}" class="{"nueva" if sg else ""}"><h2><b>{k}</b>{i(t)}</h2>{cuerpo(c)}</section>'))
    Path(n+'.html').write_text(f'<!doctype html><html lang="es"><meta charset="utf-8"><title>{titulo}. Talento Humano</title><style>{CSS}</style><div class="tapa">{LOGO}<h1>{titulo}</h1><p>{sub}</p><p class="pie">Talento Humano, versión 16. Diciembre de 2026.<br>Las imágenes usan datos ficticios.</p></div><div class="indice"><h2>Contenido</h2><ol>'+''.join(f'<li><a href="#s{k}"><b>{k}</b>{i(t)}</a></li>' for k,t,_ in sec)+'</ol></div>'+''.join(s for *_,s in sec),encoding='utf-8')
for f,t,s in (('1-instalacion','Manual de instalación','Cómo instalar el servidor en la empresa, pasar los datos y conectar los demás equipos.'),('2-superadministrador','Manual del Superadministrador','Cuentas, correos, claves, respaldos, rutinas y auditoría.'),('3-administrador','Manual del Administrador','Cómo manejar las cuentas del equipo y conectar dispositivos. También sirve para el Coordinador en el módulo de Administración.'),('4-usuario','Manual de usuario','Para el Coordinador de Recursos Humanos, el Gerente de Talento Humano y los Analistas.')):
    armar(f,t,s,Path(f+'.txt').read_text(encoding='utf-8'))
