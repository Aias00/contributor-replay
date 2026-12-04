(() => {
  "use strict";
  const data = window.contributorReplay;
  const project = window.replayProject;
  const $ = id => document.getElementById(id);
  const DAY = 86400;
  const DURATION = 45000;
  const dayOf = timestamp => Math.floor(timestamp / DAY);
  const first = dayOf(data.commits[0][0]);
  const last = dayOf(data.commits[data.commits.length - 1][0]) - first;
  const date = offset => new Date((first + offset) * DAY * 1000).toISOString().slice(0, 10);
  const days = Array.from({length: last + 1}, () => ({
    commits: [], people: new Set(), newPeople: new Set()
  }));
  const seen = new Set();
  for (const [time, hash, ...people] of data.commits) {
    const d = days[dayOf(time) - first];
    d.commits.push(hash);
    for (const id of people) {
      d.people.add(id);
      if (!seen.has(id)) d.newPeople.add(id);
      seen.add(id);
    }
  }
  const peakDay = days.reduce((best, d, i) => d.commits.length > days[best].commits.length ? i : best, 0);
  const peak = days[peakDay].commits.length;
  const releases = data.releases.map(([time, tag]) => ({day: dayOf(time) - first, tag}));
  const github = "https://github.com/" + project.github;
  $("source").href = github + "/commit/" + data.head;
  $("logo").src = $("favicon").href = project.logo;
  $("start").textContent = date(0);
  $("end").textContent = date(last);
  $("seek").max = last;
  $("totals").textContent = data.commits.length.toLocaleString("zh-CN") + " 次提交 · " +
    seen.size + " 位贡献者 · " + releases.length + " 个版本";
  $("peak").title = date(peakDay) + " · " + peak + " 次提交";

  const clamp = value => Math.min(last, Math.max(0, value));
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let position = reduced.matches ? peakDay : 0;
  let playing = !reduced.matches;
  let frame = 0, previous = null, shownDay = -1, shownPlaying;
  let viewport;
  const pictures = new Map();
  const initial = id => Array.from(data.p[id][0])[0] || "·";

  function portrait(id) {
    if (pictures.has(id)) return pictures.get(id);
    const path = data.p[id][1];
    if (!path) return null;
    const img = new Image();
    img.onload = () => { if (!playing) drawWave(); };
    img.src = "../" + path;
    pictures.set(id, img);
    return img;
  }

  function context(canvas) {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    const scale = Math.min(2, devicePixelRatio || 1);
    const width = Math.round(w * scale), height = Math.round(h * scale);
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    const g = canvas.getContext("2d");
    g.setTransform(scale, 0, 0, scale, 0, 0);
    g.clearRect(0, 0, w, h);
    return {g, w, h};
  }

  function drawOverview() {
    const {g, w, h} = context($("overview"));
    // Keep even narrow bursts visible when several days fall in one pixel.
    const bins = new Uint32Array(Math.max(1, Math.floor(w)));
    days.forEach((day, i) => {
      const x = Math.round(i / Math.max(1, last) * (bins.length - 1));
      bins[x] = Math.max(bins[x], day.commits.length);
    });
    g.fillStyle = "#b483c7";
    bins.forEach((n, x) => { const v = 1 + n / peak * (h - 9); g.fillRect(x, h - v, 1, v); });
    g.fillStyle = "#f6d7a5";
    releases.forEach(r => g.fillRect(r.day / Math.max(1, last) * (w - 1), 0, 2, 5));
  }

  // X offsets are fractions of one UTC day; the R peak is the day's true count.
  const beat = [[-.5,0],[-.32,0],[-.24,.09],[-.17,0],[-.08,-.09],[0,1],[.085,-.2],[.16,0],[.27,.14],[.38,0],[.5,0]];
  function drawWave() {
    const {g, w, h} = context($("wave"));
    const left = 35, right = w - 16, base = h * .75, amp = base - 48;
    const span = Math.min(last + 1, Math.max(12, Math.round((right - left) / 21)));
    const begin = Math.max(-.5, Math.min(last + .5 - span, position - span * .77));
    const scale = (right - left) / span;
    const x = day => left + (day - begin) * scale;
    viewport = {left, right, begin, scale};
    const lo = Math.max(0, Math.floor(begin)), hi = Math.min(last, Math.ceil(begin + span));
    const headX = x(position);
    g.font = "11px ui-monospace, monospace";
    const levels = [0, Math.round(peak / 2), peak];
    levels.forEach(n => {
      const y = base - amp * n / peak;
      g.fillStyle = "#ad99b7"; g.textAlign = "right"; g.fillText(n, left - 8, y + 4);
      g.fillStyle = n ? "#3b2c46" : "#594363"; g.fillRect(left, y, right - left, 1);
    });
    g.save();
    g.beginPath(); g.rect(left, 0, right - left, h); g.clip();
    for (let i = lo; i <= hi; i++) {
      const px = x(i);
      g.fillStyle = i % 7 === 0 ? "#413249" : "#31253b";
      g.fillRect(px, 12, 1, base + amp * .21 - 12);
      if (i % 7 === 0) {
        g.fillStyle = "#bcabc5"; g.textAlign = "center"; g.fillText(date(i).slice(5), px, h - 8);
      }
    }
    releases.forEach(r => {
      if (r.day < lo || r.day > hi) return;
      const px = x(r.day);
      g.strokeStyle = "#d9b67e"; g.setLineDash([3, 5]); g.beginPath();
      g.moveTo(px, 17); g.lineTo(px, base); g.stroke(); g.setLineDash([]);
      g.fillStyle = "#f5d5a2"; g.textAlign = "left"; g.fillText(r.tag, px + 4, 14);
    });
    const trace = new Path2D();
    trace.moveTo(x(lo - .5), base);
    for (let i = lo; i <= hi; i++) {
      const amplitude = amp * days[i].commits.length / peak;
      for (const [dx, dy] of beat) trace.lineTo(x(i + dx), base - dy * amplitude);
    }
    g.lineJoin = "round"; g.strokeStyle = "#6a5376"; g.lineWidth = 1.25; g.stroke(trace);
    g.save(); g.beginPath(); g.rect(left, 0, headX - left, h); g.clip();
    g.strokeStyle = "#e5a1fa"; g.lineWidth = 2;
    g.shadowColor = "#bc62dd"; g.shadowBlur = 5; g.stroke(trace); g.restore();
    g.fillStyle = "#f0d0fc"; g.fillRect(headX, 15, 1, base + amp * .22 - 15);

    // Show the most recent arrivals first and leave space between labels.
    let nextLabel = right + 1;
    for (let i = Math.min(hi, Math.floor(position)); i >= lo; i--) {
      const newcomers = days[i].newPeople;
      if (!newcomers.size) continue;
      const px = x(i);
      if (px < left + 14 || px + 16 > nextLabel) continue;
      const y = Math.max(34, base - amp * days[i].commits.length / peak - 25);
      const id = newcomers.values().next().value;
      const img = portrait(id);
      g.save(); g.beginPath(); g.arc(px, y, 11, 0, Math.PI * 2); g.clip();
      g.fillStyle = "#805390"; g.fillRect(px - 11, y - 11, 22, 22);
      if (img && img.complete && img.naturalWidth) g.drawImage(img, px - 11, y - 11, 22, 22);
      else { g.fillStyle = "#fff"; g.textAlign = "center"; g.fillText(initial(id), px, y + 4); }
      g.restore(); g.strokeStyle = "#e4bbef"; g.beginPath(); g.arc(px, y, 11, 0, Math.PI * 2); g.stroke();
      if (newcomers.size > 1) {
        g.fillStyle = "#ead5f1"; g.textAlign = "center"; g.fillText("+" + (newcomers.size - 1), px, y - 15);
      }
      nextLabel = px - 12;
    }
    g.restore();
  }

  function renderDay(force = false) {
    const i = clamp(Math.round(position));
    if (!force && i === shownDay && playing === shownPlaying) return;
    shownDay = i; shownPlaying = playing;
    const d = days[i];
    $("seek").value = i; $("seek").setAttribute("aria-valuetext", date(i) + "，" + d.commits.length + " 次提交");
    $("date").textContent = date(i); $("count").textContent = d.commits.length;
    $("toggle").textContent = playing ? "暂停" : position >= last ? "重播" : "播放";
    $("state").textContent = playing ? "播放中 · UTC" : "已暂停 · UTC";
    $("elapsed").textContent = (position / Math.max(1, last) * 45).toFixed(0) + " / 45 秒";
    const meta = d.commits.length ? d.people.size + " 位贡献者 · " + d.newPeople.size + " 位首次贡献" : "当天没有提交";
    $("day-meta").textContent = meta + (playing && d.commits.length ? " · 暂停可查看明细" : "");
    $("people").replaceChildren(); $("commits").replaceChildren();
    if (!playing) {
      for (const id of d.people) {
        const chip = document.createElement("span"), face = document.createElement("span");
        chip.className = "person"; face.className = "face"; face.textContent = initial(id);
        if (data.p[id][1]) {
          const img = new Image(); img.alt = ""; img.onerror = () => face.replaceChildren(initial(id));
          img.src = "../" + data.p[id][1]; face.replaceChildren(img);
        }
        chip.append(face, data.p[id][0]);
        if (d.newPeople.has(id)) { const em = document.createElement("em"); em.textContent = "首次"; chip.append(em); }
        $("people").append(chip);
      }
      for (const hash of d.commits) {
        const li = document.createElement("li"), a = document.createElement("a");
        a.className = "sha"; a.textContent = hash.slice(0, 7); a.href = github + "/commit/" + hash;
        a.target = "_blank"; a.rel = "noopener"; li.append(a); $("commits").append(li);
      }
    }
    if (releases.length) {
      const nearest = releases.reduce((a, b) => Math.abs(b.day - i) < Math.abs(a.day - i) ? b : a);
      const diff = nearest.day - i;
      $("release").textContent = nearest.tag;
      $("release-date").textContent = date(nearest.day) + " · " + (diff === 0 ? "当天发布" :
        diff > 0 ? diff + " 天后发布" : -diff + " 天前发布");
    }
  }

  function tick(now) {
    if (!playing) return;
    if (previous !== null) position = clamp(position + (now - previous) / DURATION * last);
    previous = now;
    if (position >= last) playing = false;
    drawWave(); renderDay();
    if (playing) frame = requestAnimationFrame(tick);
  }
  function select(pos) {
    cancelAnimationFrame(frame); playing = false; previous = null; position = clamp(pos);
    drawWave(); renderDay(true);
  }
  $("toggle").onclick = () => {
    if (playing) { select(position); return; }
    if (position >= last) position = 0;
    playing = true; previous = null; renderDay(true); frame = requestAnimationFrame(tick);
  };
  $("peak").onclick = () => select(peakDay);
  $("seek").addEventListener("pointerdown", () => select(position));
  $("seek").oninput = event => select(Number(event.target.value));
  $("wave").onclick = event => {
    const {left, right, begin, scale} = viewport;
    const px = event.clientX - $("wave").getBoundingClientRect().left;
    if (px >= left && px <= right) select(Math.round(begin + (px - left) / scale));
  };
  reduced.addEventListener("change", () => { if (reduced.matches) select(position); });
  document.addEventListener("visibilitychange", () => { previous = null; });
  new ResizeObserver(() => { drawOverview(); drawWave(); }).observe($("wave"));
  drawOverview(); drawWave(); renderDay();
  if (playing) frame = requestAnimationFrame(tick);
})();
