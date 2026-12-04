(() => {
  "use strict";
  const data = window.contributorReplay, project = window.replayProject;
  const $ = id => document.getElementById(id);
  const github = "https://github.com/" + project.github;
  document.title = project.name + " · 贡献者星团";
  $("logo").src = $("favicon").href = project.logo;
  $("brand").textContent = project.name;
  $("snapshot").textContent = project.github + " · " + project.ref + " ↗";
  $("snapshot").href = github + "/commit/" + data.head;

  const stars = data.p.map(([name, avatar], id) => ({
    id, name, avatar, count: 0, partners: new Map(), x: 0, y: 0, z: 0
  }));
  const edges = [], events = [];
  let nextTime = 0;
  for (const record of data.commits) {
    const authors = Array.from(new Set(record.slice(2)));
    const links = [], newcomer = authors.some(id => !stars[id].count);
    let newLink = false;
    for (const id of authors) stars[id].count++;
    for (let i = 0; i < authors.length; i++) {
      const a = stars[authors[i]];
      for (const id of authors.slice(i + 1)) {
        const b = stars[id];
        let edge = a.partners.get(id);
        if (!edge) {
          newLink = true;
          edge = {a, b, records: [], weight: 0}; edges.push(edge);
          a.partners.set(id, edge); b.partners.set(a.id, edge);
        }
        edge.records.push(record); links.push(edge);
      }
    }
    events.push({record, authors, links, at:nextTime});
    // Give a first appearance or a new collaboration a little time on screen.
    nextTime += events.length === 1 ? 1100 : 35 + (newcomer ? 245 : newLink ? 150 : 0);
  }
  edges.sort((a, b) => b.records.length - a.records.length);
  const solo = stars.filter(s => !s.partners.size);

  // A Fibonacci sphere gives reproducible initial coordinates. Springs pull frequent
  // co-authors closer; repulsion keeps unrelated contributors individually pickable.
  function scatter(group, radius) {
    group.forEach((s, i) => {
      const y = 1 - 2 * (i + .5) / group.length;
      const r = Math.sqrt(1 - y * y), angle = i * 2.399963;
      s.x = radius * r * Math.cos(angle); s.y = radius * y; s.z = radius * r * Math.sin(angle);
    });
  }
  const connected = stars.filter(s => s.partners.size);
  scatter(solo, 1);
  scatter(connected, .7);
  function arrange() {
    const n = connected.length;
    const dx = new Float64Array(n), dy = new Float64Array(n), dz = new Float64Array(n);
    connected.forEach((s,i) => { s.index = i; });
    for (let round = 0; round < 110; round++) {
      dx.fill(0); dy.fill(0); dz.fill(0);
      // Bound the work on larger repositories and rotate the repulsion sample.
      const stride = Math.max(1, Math.ceil(n / 450));
      for (let i = 0; i < n; i++) {
        const a = connected[i];
        for (let j = i + 1 + round % stride; j < n; j += stride) {
          const b = connected[j], x = a.x - b.x, y = a.y - b.y, z = a.z - b.z;
          const d2 = x*x + y*y + z*z + .003;
          const f = .00022 * stride / (Math.max(1, n / 180) * d2 * Math.sqrt(d2));
          dx[i] += x*f; dy[i] += y*f; dz[i] += z*f;
          dx[j] -= x*f; dy[j] -= y*f; dz[j] -= z*f;
        }
      }
      for (const {a,b,records} of edges) {
        const x = b.x-a.x, y = b.y-a.y, z = b.z-a.z;
        const d = Math.max(.001, Math.hypot(x,y,z)), weight = 1 + Math.log2(records.length);
        const f = .054 * Math.sqrt(weight) * (d - .29 / Math.sqrt(weight)) / d;
        dx[a.index] += x*f; dy[a.index] += y*f; dz[a.index] += z*f;
        dx[b.index] -= x*f; dy[b.index] -= y*f; dz[b.index] -= z*f;
      }
      connected.forEach((s,i) => {
        const k = Math.min(1, .045 / Math.max(.001, Math.hypot(dx[i],dy[i],dz[i])));
        s.x = .993*s.x + k*dx[i]; s.y = .993*s.y + k*dy[i]; s.z = .993*s.z + k*dz[i];
      });
    }
    const extent = connected.reduce((r,s) => Math.max(r, Math.hypot(s.x,s.y,s.z)), .001);
    for (const s of connected) { s.x *= .84/extent; s.y *= .84/extent; s.z *= .84/extent; }
  }
  arrange();

  // Keep the coordinates stable while rebuilding the visible graph from the commit prefix.
  const activeStars = [], activeEdges = [];
  for (const s of stars) { s.count = 0; s.partners.clear(); }
  let brightest = [], cursor = -1, playhead = 0, speed = 1;
  const last = events.length - 1;
  $("seek").max = events.length;
  const canvas = $("sky"), ctx = canvas.getContext("2d");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let playing = !reduced.matches && last > 0;
  let spin = !reduced.matches, yaw = -.22, pitch = .15, zoom = 1;
  let selected = null, pair = null, hover = null, ordered = [];
  let frame = 0, prev = null, visible = true;
  const picker = $("picker");
  const sidebar = picker.closest("aside");
  function pauseForDetails() {
    if (playing) { playing = false; controls(); wake(); }
  }
  sidebar.addEventListener("pointerdown",pauseForDetails);
  sidebar.addEventListener("focusin",pauseForDetails);
  function updatePicker() {
    const options = [...activeStars].sort((a,b) => a.name.localeCompare(b.name))
      .map(s => new Option(s.name, String(s.id)));
    picker.replaceChildren(new Option("全景 · 当前贡献者", ""), ...options);
    picker.value = selected ? String(selected.id) : "";
  }

  function setCommit(index) {
    if (index === cursor) return;
    let membershipChanged = false;
    if (index < cursor) {
      for (const s of activeStars) { s.count = 0; s.partners.clear(); }
      for (const e of activeEdges) e.weight = 0;
      activeStars.length = activeEdges.length = 0; cursor = -1; hover = null;
      membershipChanged = true;
    }
    while (cursor < index) {
      const event = events[++cursor];
      for (const id of event.authors) {
        const s = stars[id];
        if (s.count++ === 0) {
          s.born = event.at; activeStars.push(s); membershipChanged = true;
        }
      }
      for (const edge of event.links) {
        if (edge.weight++ === 0) {
          edge.born = event.at;
          activeEdges.push(edge);
          edge.a.partners.set(edge.b.id,edge); edge.b.partners.set(edge.a.id,edge);
        }
      }
    }
    if (selected && !selected.count) selected = null;
    if (pair && !pair.weight) pair = null;
    if (membershipChanged) updatePicker();
    brightest = [...activeStars].sort((a,b) => b.count-a.count);
    const [time,sha] = events[cursor].record;
    const date = new Date(time*1000).toISOString().slice(0,10);
    $("date").textContent = date + " UTC";
    $("commit").textContent = sha.slice(0,8) + " ↗"; $("commit").href = github + "/commit/" + sha;
    $("progress").textContent = (cursor+1).toLocaleString() + " / " + events.length.toLocaleString() + " 次提交";
    $("seek").value = cursor+1; $("seek").setAttribute("aria-valuetext",date + "，第 " + (cursor+1) + " 次提交");
    $("summary").textContent = activeStars.length + " 位贡献者 · " + activeEdges.length + " 对共同署名 · " +
      activeStars.filter(s => !s.partners.size).length + " 颗独立星";
    showInfo();
  }

  function row(label, metric, action) {
    const button = document.createElement("button");
    button.className = "row";
    const name = document.createElement("span"), value = document.createElement("span");
    name.textContent = label; value.className = "metric"; value.textContent = metric;
    button.append(name,value); button.onclick = action;
    return button;
  }
  function textElement(tag, text, cls) {
    const el = document.createElement(tag); el.textContent = text; if (cls) el.className = cls;
    return el;
  }
  function showInfo() {
    const info = $("info"); info.replaceChildren();
    if (!selected) {
      if (activeEdges.length) {
        info.append(textElement("h2","共同署名最多"),textElement("p","选择一组贡献者，查看共同参与的提交。","meta"));
        for (const edge of [...activeEdges].sort((a,b) => b.weight-a.weight).slice(0,5)) {
          info.append(row(edge.a.name + " × " + edge.b.name, edge.weight + " 次", () => focus(edge.a,edge)));
        }
      } else {
        info.append(textElement("h2","贡献者"),textElement("p","截至这次提交，还没有共同署名记录。","meta"));
        for (const s of brightest.slice(0,5)) info.append(row(s.name,s.count + " 次",() => focus(s)));
      }
      return;
    }
    const s = selected, hero = document.createElement("div"); hero.className = "identity";
    if (s.avatar) {
      const img = new Image(); img.src = "../" + s.avatar; img.alt = ""; img.onerror = () => img.remove(); hero.append(img);
    }
    hero.append(textElement("h2",s.name));
    info.append(hero,textElement("p","参与 " + s.count + " 次提交 · " + s.partners.size + " 位共同署名者","meta"));
    if (pair) {
      const other = pair.a === s ? pair.b : pair.a;
      info.append(row(other.name,"查看这颗星 ↗",() => focus(other)),textElement("h2","共同提交 · " + pair.weight));
      const list = document.createElement("ol"); list.className = "records";
      for (const [time,sha] of pair.records.slice(0,pair.weight).reverse()) {
        const li = document.createElement("li"), a = textElement("a",sha.slice(0,8),"sha");
        a.href = github + "/commit/" + sha; a.target = "_blank"; a.rel = "noopener";
        li.append(a,new Date(time*1000).toISOString().slice(0,10)); list.append(li);
      }
      info.append(row("返回全部共同署名者","↩",() => focus(s)),list);
    } else {
      if (!s.partners.size) info.append(textElement("p","截至这次提交，这颗星还没有共同署名连线。","meta"));
      for (const [id,edge] of [...s.partners].sort((a,b) => b[1].weight - a[1].weight)) {
        info.append(row(stars[id].name,edge.weight + " 次 ↗",() => focus(s,edge)));
      }
    }
  }
  function focus(s, edge = null) {
    selected = s; pair = edge; hover = null; picker.value = s ? String(s.id) : "";
    if (s) { spin = false; playing = false; }
    showInfo(); $("info").parentElement.scrollTop = 0; controls(); wake();
  }
  picker.onchange = () => focus(picker.value === "" ? null : stars[Number(picker.value)]);
  function controls() {
    $("play").textContent = playing ? "暂停演变" : cursor === last ? "重播演变" : "继续演变";
    $("play").disabled = last === 0;
    $("spin").setAttribute("aria-pressed",String(spin));
    $("spin").textContent = spin ? "暂停旋转" : "自动旋转";
    $("scale").value = Math.round(zoom*100) + "%";
    $("minus").disabled = zoom <= .65; $("plus").disabled = zoom >= 2.8;
  }
  function seek(index) {
    playing = false; playhead = events[index].at; prev = null;
    setCommit(index); controls(); wake();
  }
  $("play").onclick = () => {
    if (cursor === last && !playing) seek(0);
    if (!playing && selected) focus(null);
    playing = !playing; prev = null; controls(); wake();
  };
  $("start").onclick = () => seek(0);
  const firstLink = events.findIndex(event => event.links.length);
  $("first-link").hidden = firstLink < 0;
  $("first-link").onclick = () => {
    seek(firstLink);
    const edge = events[firstLink].links[0];
    focus(edge.a,edge);
  };
  $("end").onclick = () => { seek(last); focus(null); };
  $("seek").onpointerdown = () => { playing = false; controls(); };
  $("seek").oninput = e => seek(Number(e.target.value)-1);
  $("speed").onchange = e => { speed = Number(e.target.value); prev = null; };
  function magnify(factor) { zoom = Math.min(2.8,Math.max(.65,zoom*factor)); controls(); wake(); }
  $("minus").onclick = () => magnify(1/1.2); $("plus").onclick = () => magnify(1.2);
  $("spin").onclick = () => { spin = !spin; controls(); wake(); };
  $("reset").onclick = () => { yaw = -.22; pitch = .15; zoom = 1; spin = !reduced.matches; focus(null); };

  // Paint each portrait once. The cached sprite can be drawn from file:// without reading pixels.
  function paintSphere(star, image) {
    const sprite = star.sprite;
    const size = sprite.width, half = size / 2;
    const g = sprite.getContext("2d");
    g.clearRect(0,0,size,size);
    g.save();
    g.beginPath(); g.arc(half,half,half,0,Math.PI*2); g.clip();
    g.fillStyle = "#40526d"; g.fillRect(0,0,size,size);
    if (image) {
      const side = Math.min(image.naturalWidth,image.naturalHeight);
      g.drawImage(image,(image.naturalWidth-side)/2,(image.naturalHeight-side)/2,side,side,0,0,size,size);
    } else {
      g.fillStyle = "#f0f4ff"; g.font = "600 52px system-ui,sans-serif";
      g.textAlign = "center"; g.textBaseline = "middle";
      g.fillText(Array.from(star.name.trim())[0]?.toUpperCase() || "·",half,half);
    }
    const light = g.createRadialGradient(size*.34,size*.31,0,half,half,half);
    light.addColorStop(0,"rgba(255,255,255,.15)");
    light.addColorStop(.65,"rgba(8,16,35,0)");
    light.addColorStop(1,"rgba(8,16,35,.47)");
    g.fillStyle = light; g.fillRect(0,0,size,size);
    g.restore();
  }

  function portrait(star) {
    if (star.sprite) return star.sprite;
    star.sprite = document.createElement("canvas");
    star.sprite.width = star.sprite.height = 96;
    paintSphere(star,null);
    if (star.avatar) {
      const image = new Image();
      image.decoding = "async";
      image.onload = () => { paintSphere(star,image); wake(); };
      image.src = "../" + star.avatar;
    }
    return star.sprite;
  }

  function draw() {
    const w = canvas.clientWidth, h = canvas.clientHeight, dpr = Math.min(devicePixelRatio || 1,2);
    if (!w || !h) return;
    const width = Math.round(w*dpr), height = Math.round(h*dpr);
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
    ctx.setTransform(dpr,0,0,dpr,0,0); ctx.clearRect(0,0,w,h);
    const a = Math.cos(yaw), b = Math.sin(yaw), c = Math.cos(pitch), d = Math.sin(pitch);
    const scale = Math.min(w/2.75,h/2.12)*zoom;
    for (const s of activeStars) {
      const x = 1.23*s.x*a + s.z*b, z = -1.23*s.x*b + s.z*a;
      s.depth = z*c + .84*s.y*d;
      const k = 3.5 / (3.5 - s.depth);
      s.px = w/2 + x*scale*k; s.py = h/2 + (.84*s.y*c - z*d)*scale*k;
      // Sphere volume is proportional to the cumulative count. Project its world radius like its center.
      s.radius = .026 * Math.cbrt(s.count) * scale * k;
    }
    ordered = [...activeStars].sort((u,v) => u.depth-v.depth);
    for (const e of activeEdges) {
      const strong = pair ? pair === e : selected && (e.a === selected || e.b === selected);
      const level = Math.log2(e.weight+1);
      ctx.strokeStyle = strong ? "rgba(255,212,148,.86)" : selected ? "rgba(130,175,193,.035)" :
        "rgba(132,212,217," + Math.min(.59,.075+.054*level) + ")";
      ctx.lineWidth = strong ? 1.2 + .23*level : .4 + .13*level;
      const growth = playing ? Math.min(1,.15+(playhead-e.born)/240) : 1;
      ctx.beginPath(); ctx.moveTo(e.a.px,e.a.py);
      ctx.lineTo(e.a.px + (e.b.px-e.a.px)*growth,e.a.py + (e.b.py-e.a.py)*growth); ctx.stroke();
    }
    for (const s of ordered) {
      const main = s === selected || s === hover || (pair && (s === pair.a || s === pair.b));
      const lit = !selected || main || (!pair && selected.partners.has(s.id));
      const rgb = main ? "255,211,149" : s.partners.size ? "157,239,233" : "194,173,230";
      const r = s.radius, x = s.px, y = s.py;
      ctx.globalAlpha = lit ? 1 : .25;
      ctx.drawImage(portrait(s),x-r,y-r,2*r,2*r);
      ctx.strokeStyle = "rgb("+rgb+")";
      ctx.lineWidth = Math.min(1.8,r*.13);
      ctx.beginPath(); ctx.arc(x,y,r-ctx.lineWidth/2,0,Math.PI*2); ctx.stroke();
      const age = playhead - s.born;
      if (playing && age >= 0 && age < 460) {
        ctx.strokeStyle = "rgba(212,255,238," + (1-age/460)*.8 + ")";
        ctx.lineWidth = 1.4; ctx.beginPath(); ctx.arc(x,y,r+2+age/35,0,Math.PI*2); ctx.stroke();
      }
      if (main) {
        ctx.strokeStyle = "#ffe4b5"; ctx.lineWidth = 1; ctx.beginPath(); ctx.arc(x,y,r+4,0,Math.PI*2); ctx.stroke();
      }
    }
    ctx.globalAlpha = 1; ctx.font = "12px system-ui,sans-serif";
    const labels = selected ? [selected,hover,pair && (pair.a === selected ? pair.b : pair.a)] : [hover,...brightest.slice(0,3)];
    const boxes = [];
    for (const s of new Set(labels)) {
      if (!s || s.px < 0 || s.px > w || s.py < 0 || s.py > h) continue;
      const tw = ctx.measureText(s.name).width + 9;
      const x = Math.max(3, Math.min(w-tw-3,s.px+s.radius+5)), y = Math.max(18, Math.min(h-3,s.py-4));
      if (boxes.some(box => x < box.x+box.w && box.x < x+tw && Math.abs(box.y-y) < 17)) continue;
      boxes.push({x,y,w:tw}); ctx.fillStyle = "#111827de"; ctx.fillRect(x,y-13,tw,16);
      ctx.fillStyle = "#f4f2fa"; ctx.fillText(s.name,x+4,y);
    }
  }
  function animate(now) {
    frame = 0;
    if (!visible || document.hidden) { prev = null; return; }
    const dt = prev === null ? 0 : Math.min(now-prev,100);
    if (spin) yaw += dt*.000055;
    if (playing) {
      playhead = Math.min(events[last].at, playhead + dt*speed);
      let next = cursor;
      while (next < last && events[next+1].at <= playhead) next++;
      if (next === last) playing = false;
      setCommit(next);
      if (!playing) controls();
    }
    prev = spin || playing ? now : null; draw();
    if (spin || playing) wake();
  }
  function wake() { if (!frame && visible && !document.hidden) frame = requestAnimationFrame(animate); }
  function pick(x,y) {
    let best = null, distance = Infinity;
    // The nearest visible face wins where projected spheres overlap.
    for (let i = ordered.length - 1; i >= 0; i--) {
      const s = ordered[i];
      const delta = Math.hypot(x-s.px,y-s.py);
      if (delta <= s.radius) return s;
      if (delta <= Math.max(7,s.radius+3) && delta < distance) { best = s; distance = delta; }
    }
    return best;
  }
  function pickEdge(x,y) {
    let best = null, distance = 3.5;
    for (const e of activeEdges) {
      if (selected && e.a !== selected && e.b !== selected) continue;
      const dx=e.b.px-e.a.px, dy=e.b.py-e.a.py, length=dx*dx+dy*dy;
      if (!length) continue;
      const t = Math.max(0,Math.min(1,((x-e.a.px)*dx+(y-e.a.py)*dy)/length));
      const delta = Math.hypot(x-e.a.px-t*dx,y-e.a.py-t*dy);
      if (delta < distance) { best = e; distance = delta; }
    }
    return best;
  }
  let drag = null;
  function rotate(dx,dy) { yaw += dx*.009; pitch = Math.max(-1.48,Math.min(1.48,pitch+dy*.009)); wake(); }
  canvas.onpointerdown = e => {
    if (drag || e.button !== 0) return;
    drag = {id:e.pointerId,x:e.clientX,y:e.clientY,ox:e.clientX,oy:e.clientY,moved:false};
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = e => {
    if (!drag) {
      const rect=canvas.getBoundingClientRect(); hover=pick(e.clientX-rect.left,e.clientY-rect.top);
      canvas.style.cursor = hover ? "pointer" : "grab"; wake(); return;
    }
    if (drag.id !== e.pointerId) return;
    if (!drag.moved && Math.hypot(e.clientX-drag.ox,e.clientY-drag.oy)>4) {
      drag.moved = true; spin = false; hover=null; controls(); canvas.style.cursor="grabbing";
    }
    if (drag.moved) rotate(e.clientX-drag.x,e.clientY-drag.y);
    drag.x=e.clientX; drag.y=e.clientY;
  };
  canvas.onpointerup = e => {
    if (!drag || e.pointerId !== drag.id) return;
    if (!drag.moved) {
      const rect=canvas.getBoundingClientRect(), x=e.clientX-rect.left, y=e.clientY-rect.top;
      const s=pick(x,y), edge=s ? null : pickEdge(x,y);
      if (s) focus(s); else if (edge) focus(selected || edge.a,edge); else focus(null);
    }
    drag=null; canvas.style.cursor="grab";
  };
  canvas.onlostpointercapture = () => { drag=null; canvas.style.cursor="grab"; };
  canvas.onpointerleave = () => { hover=null; wake(); };
  canvas.addEventListener("wheel", e => { e.preventDefault(); magnify(Math.exp(-Math.sign(e.deltaY)*.09)); },{passive:false});
  canvas.onkeydown = e => {
    const deltas={ArrowLeft:[-9,0],ArrowRight:[9,0],ArrowUp:[0,-9],ArrowDown:[0,9]};
    if (deltas[e.key]) { e.preventDefault(); spin=false; controls(); rotate(...deltas[e.key]); }
    else if (e.key==="+" || e.key==="=") magnify(1.2);
    else if (e.key==="-") magnify(1/1.2);
    else if (e.key==="Escape") $("reset").click();
  };
  reduced.addEventListener("change",() => { if (reduced.matches) { spin=false; playing=false; controls(); wake(); } });
  document.addEventListener("visibilitychange",() => { prev=null; wake(); });
  new IntersectionObserver(entries => { visible=entries[0].isIntersecting; prev=null; wake(); }).observe(canvas);
  new ResizeObserver(wake).observe(canvas);
  setCommit(0); controls(); wake();
})();
