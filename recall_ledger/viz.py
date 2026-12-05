"""A dependency-free HTML view of the ledger graph (force layout in plain JS, works offline)."""

from __future__ import annotations

import html
import json

COLORS = {
    "Memory": "#8b8f98", "MemoryVersion": "#3a7bd5", "Scope": "#2e9d6a", "Source": "#d58a1f",
    "Episode": "#8a5cc7", "Task": "#5f6b7a", "Action": "#9aa3ad", "Receipt": "#c8413b",
}

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Recall Ledger — __TITLE__</title>
<style>
 body{margin:0;font:13px/1.4 system-ui,sans-serif;background:#fbfbfa;color:#1d1f23}
 header{padding:10px 16px;border-bottom:1px solid #e4e4e1;display:flex;gap:16px;align-items:center;flex-wrap:wrap}
 header b{font-size:14px} .k{display:inline-flex;align-items:center;gap:5px;color:#555}
 .k i{width:10px;height:10px;border-radius:50%;display:inline-block}
 svg{width:100vw;height:calc(100vh - 46px);display:block;cursor:grab}
 text{font-size:10px;fill:#333;pointer-events:none}
 #tip{position:fixed;max-width:340px;background:#fff;border:1px solid #ddd;padding:8px 10px;border-radius:6px;
      box-shadow:0 2px 8px rgba(0,0,0,.08);display:none;pointer-events:none}
</style></head><body>
<header><b>Recall Ledger</b><span style="color:#777">__TITLE__</span>__LEGEND__
<span class="k"><i style="border:2px dashed #c8413b;background:none"></i>tombstoned</span>
<span class="k"><i style="opacity:.35;background:#3a7bd5"></i>superseded</span></header>
<svg id="g"></svg><div id="tip"></div>
<script>
const data = __DATA__, colors = __COLORS__;
const svg = document.getElementById('g'), tip = document.getElementById('tip'), NS='http://www.w3.org/2000/svg';
const W = svg.clientWidth, H = svg.clientHeight;
const nodes = data.nodes.map((n,i)=>({...n, x:W/2+Math.cos(i)*200*Math.random(), y:H/2+Math.sin(i)*200*Math.random(), vx:0, vy:0}));
const idx = Object.fromEntries(nodes.map((n,i)=>[n.id,i]));
const links = data.links.map(l=>({...l, s:nodes[idx[l.src]], t:nodes[idx[l.dst]]}));
const gl = document.createElementNS(NS,'g'), gn = document.createElementNS(NS,'g'); svg.append(gl, gn);
const lineEls = links.map(l=>{const e=document.createElementNS(NS,'line'); e.setAttribute('stroke', l.rel==='SUPERSEDES'?'#e0a030':l.rel==='REMOVED'?'#c8413b':'#c9ccd1'); e.setAttribute('stroke-width', l.rel==='SUPERSEDES'||l.rel==='REMOVED'?2:1); gl.append(e); return e;});
const nodeEls = nodes.map(n=>{
  const g=document.createElementNS(NS,'g'), c=document.createElementNS(NS,'circle'), t=document.createElementNS(NS,'text');
  const r = n.label==='MemoryVersion'?9:n.label==='Memory'||n.label==='Action'?5:7; c.setAttribute('r', r);
  if (n.status==='tombstoned'){c.setAttribute('fill','#fff');c.setAttribute('stroke','#c8413b');c.setAttribute('stroke-dasharray','3 2');c.setAttribute('stroke-width',2);}
  else {c.setAttribute('fill', colors[n.label]||'#999'); if(n.status==='superseded') c.setAttribute('opacity',.35);}
  t.setAttribute('x', r+3); t.setAttribute('y', 3); t.textContent = n.id;
  g.append(c,t); gn.append(g);
  g.addEventListener('mousemove', ev=>{tip.style.display='block'; tip.style.left=ev.clientX+12+'px'; tip.style.top=ev.clientY+12+'px';
    tip.innerHTML='<b>'+n.label+'</b> '+n.id+(n.status?' · '+n.status:'')+(n.text?'<br>'+n.text.replace(/</g,'&lt;'):'');});
  g.addEventListener('mouseleave', ()=>tip.style.display='none');
  g.addEventListener('mousedown', ev=>{drag=n; ev.stopPropagation();});
  return g;});
let drag=null, alpha=1;
svg.addEventListener('mousemove', ev=>{ if(drag){const b=svg.getBoundingClientRect(); drag.x=ev.clientX-b.left; drag.y=ev.clientY-b.top; alpha=Math.max(alpha,.3);} });
window.addEventListener('mouseup', ()=>drag=null);
function tick(){
  for (let i=0;i<nodes.length;i++) for (let j=i+1;j<nodes.length;j++){
    const a=nodes[i], b=nodes[j]; let dx=a.x-b.x, dy=a.y-b.y, d2=dx*dx+dy*dy+.01; const f=900/d2*alpha;
    a.vx+=dx*f; a.vy+=dy*f; b.vx-=dx*f; b.vy-=dy*f; }
  for (const l of links){ const dx=l.t.x-l.s.x, dy=l.t.y-l.s.y, d=Math.sqrt(dx*dx+dy*dy)||1, f=(d-70)*.02*alpha;
    l.s.vx+=dx/d*f; l.s.vy+=dy/d*f; l.t.vx-=dx/d*f; l.t.vy-=dy/d*f; }
  for (const n of nodes){ if(n===drag) continue; n.vx+=(W/2-n.x)*.002*alpha; n.vy+=(H/2-n.y)*.002*alpha;
    n.vx*=.6; n.vy*=.6; n.x+=n.vx; n.y+=n.vy; n.x=Math.max(10,Math.min(W-60,n.x)); n.y=Math.max(10,Math.min(H-10,n.y)); }
  links.forEach((l,i)=>{const e=lineEls[i]; e.setAttribute('x1',l.s.x); e.setAttribute('y1',l.s.y); e.setAttribute('x2',l.t.x); e.setAttribute('y2',l.t.y);});
  nodes.forEach((n,i)=>nodeEls[i].setAttribute('transform',`translate(${n.x},${n.y})`));
  alpha=Math.max(alpha*.985,.02); requestAnimationFrame(tick);
}
tick();
</script></body></html>
"""


def write_html(edges: list[dict], path: str, title: str = "ledger") -> None:
    nodes: dict[str, dict] = {}
    links = []
    for e in edges:
        for side in ("src", "dst"):
            nid = e[side]
            if nid is None:
                continue
            nodes.setdefault(nid, {"id": nid, "label": e[f"{side}_label"],
                                   "text": e[f"{side}_text"] if e[f"{side}_label"] == "MemoryVersion" else "",
                                   "status": e[f"{side}_status"]})
        if e["src"] is not None and e["dst"] is not None:
            links.append({"src": e["src"], "dst": e["dst"], "rel": e["rel"]})
    legend = "".join(f'<span class="k"><i style="background:{c}"></i>{k}</span>' for k, c in COLORS.items())
    page = (PAGE.replace("__TITLE__", html.escape(title)).replace("__LEGEND__", legend)
            .replace("__COLORS__", json.dumps(COLORS))
            .replace("__DATA__", json.dumps({"nodes": list(nodes.values()), "links": links}).replace("</", "<\\/")))
    with open(path, "w") as f:
        f.write(page)
