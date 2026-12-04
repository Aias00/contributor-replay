(async () => {
  "use strict";
  if (document.getElementById("builder").hidden) return;
  const canvas=document.getElementById("preview"), g=canvas.getContext("2d");
  const reduced=matchMedia("(prefers-reduced-motion: reduce)");
  const buttons=[...document.querySelectorAll("[data-view]")], demo=document.getElementById("demo");
  const links={avatar:"index.html",ecg:"ecg/index.html",constellation:"constellation/index.html"};
  let view="constellation", frame=0, visible=true, t=0, before=0;
  let data;
  try { const res=await fetch("preview-data.json"); if (!res.ok) return; data=await res.json(); } catch {return;}
  const base="works/"+data.id+"/";
  const nodes=data.nodes.map(([name,count,path],i)=>{
    const angle=i*2.39996, radial=Math.sqrt((i+.4)/data.nodes.length);
    const p={name,count,x:radial*Math.cos(angle),y:radial*Math.sin(angle)*.79,z:Math.sin(i*4.1)*.44};
    if(path){p.img=new Image(); p.img.onload=wake; p.img.src=base+path;}
    return p;
  });
  const mark=new Image(), cells=[];
  mark.onload=()=>{
    const c=document.createElement("canvas");c.width=c.height=60;
    const m=c.getContext("2d");m.drawImage(mark,0,0,60,60);
    const pixels=m.getImageData(0,0,60,60).data;
    for(let y=1;y<60;y+=3)for(let x=1+(y%2);x<60;x+=3)if(pixels[(y*60+x)*4+3]>120)cells.push([x,y]);
    wake();
  };
  mark.src=data.mark;
  function wake(){if(!frame && visible && !document.hidden) frame=requestAnimationFrame(draw);}
  function dot(x,y,r,color){g.fillStyle=color;g.beginPath();g.arc(x,y,r,0,Math.PI*2);g.fill();}
  function portrait(p,x,y,r){
    if(p.img?.complete && p.img.naturalWidth){
      g.save();g.beginPath();g.arc(x,y,r,0,Math.PI*2);g.clip();g.drawImage(p.img,x-r,y-r,r*2,r*2);g.restore();
    }else dot(x,y,r,"#9cacf5");
  }
  function draw(now){
    frame=0;if(!visible || document.hidden){before=0;return;}
    if(!reduced.matches && before)t+=Math.min(60,now-before)*.001;
    before=now;
    const w=canvas.clientWidth,h=canvas.clientHeight,dpr=Math.min(2,devicePixelRatio||1);
    if(!w||!h)return;
    if(canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)){canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);}
    g.setTransform(dpr,0,0,dpr,0,0);g.clearRect(0,0,w,h);
    const cx=w/2,cy=h/2,k=Math.min(w*.40,h*.49);
    if(view==="constellation"){
      const a=.28+Math.sin(t*.13)*.45, ca=Math.cos(a),sa=Math.sin(a);
      nodes.forEach(p=>{const z=p.z*ca-p.x*sa, scale=3/(3-z);p.depth=z;
        p.sx=cx+(p.x*ca+p.z*sa)*k*1.3*scale;p.sy=cy+p.y*k*scale;p.r=2.5+Math.cbrt(p.count)*.63*scale;});
      for(const [i,j,n] of data.edges){
        const a=nodes[i],b=nodes[j];g.strokeStyle="rgba(167,175,245,"+(.13+Math.min(.68,Math.log1p(n)*.12))+")";
        g.lineWidth=.5+Math.log1p(n)*.23;g.beginPath();g.moveTo(a.sx,a.sy);g.lineTo(b.sx,b.sy);g.stroke();
      }
      for(const p of [...nodes].sort((a,b)=>a.depth-b.depth)){dot(p.sx,p.sy,p.r+1,"#aba4ed");portrait(p,p.sx,p.sy,p.r);}
    } else if(view==="avatar"){
      const size=k*1.94,step=size/60;
      cells.forEach(([x,y],i)=>{const r=step*1.42*(.92+.08*Math.sin(t*2+i/9));portrait(nodes[i%nodes.length],cx+(x-30)*step,cy+(y-30)*step,r);});
    } else {
      const left=20,right=w-20,zero=h*.70,peak=Math.max(...data.months.map(m=>m[1]));
      for(let y=zero;y>18;y-=h*.18){g.strokeStyle="#514962";g.lineWidth=.6;g.beginPath();g.moveTo(left,y);g.lineTo(right,y);g.stroke();}
      g.strokeStyle="#c8a4ff";g.lineWidth=1.5;g.beginPath();g.moveTo(left,zero);
      const step=(right-left)/data.months.length;
      data.months.forEach((m,i)=>{const x=left+i*step,amp=h*.50*m[1]/peak;
        g.lineTo(x,zero);g.lineTo(x+step*.45,zero-amp);g.lineTo(x+step*.65,zero+amp*.12);g.lineTo(x+step,zero);});
      g.stroke();const x=left+(t*.055%1)*(right-left);g.fillStyle="#b7f8d5";g.fillRect(x,25,1,h-49);
      g.font="12px ui-monospace,monospace";g.fillText(data.months[0][0],left,zero+28);
      g.textAlign="right";g.fillText(data.months.at(-1)[0],right,zero+28);g.textAlign="left";
    }
    if(!reduced.matches)wake();
  }
  function choose(next){view=next;buttons.forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.view===view)));demo.href=base+links[view];wake();}
  buttons.forEach(b=>b.onclick=()=>choose(b.dataset.view));
  new ResizeObserver(wake).observe(canvas);
  new IntersectionObserver(entries=>{visible=entries[0].isIntersecting;before=0;wake();}).observe(canvas);
  reduced.addEventListener("change",wake);document.addEventListener("visibilitychange",()=>{before=0;wake();});
  choose(view);
})();
