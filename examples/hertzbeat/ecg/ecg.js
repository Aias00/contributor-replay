(() => {
  "use strict";
  const data = window.contributorReplay;
  const project = window.replayProject;
  const $ = id => document.getElementById(id);
  const DAY = 86400;
  const BEAT_MS = 2000;
  const dayOf = timestamp => Math.floor(timestamp / DAY);
  const first = dayOf(data.commits[0][0]);
  const finalDay = dayOf(data.commits[data.commits.length - 1][0]);
  const date = day => new Date(day * DAY * 1000).toISOString().slice(0, 10);
  const releases = data.releases.map(([time, tag]) => ({day: dayOf(time), tag}));

  const monthNumber = day => {
    const utc = new Date(day * DAY * 1000);
    return utc.getUTCFullYear() * 12 + utc.getUTCMonth();
  };
  const firstOfMonth = n => Date.UTC(Math.floor(n / 12), n % 12, 1) / (DAY * 1000);
  const firstMonth = monthNumber(first);
  // 1970-01-01 was a Thursday. Anchor weeks to Monday in UTC.
  const firstMonday = first - ((first + 3) % 7 + 7) % 7;
  const releaseDay = day => Math.min(finalDay, Math.max(first, day));
  const intervals = {
    month: {
      unit: "月", periodName: "本月", gridStep: 3, spacing: 55,
      indexOf: day => monthNumber(day) - firstMonth,
      startOf: i => firstOfMonth(firstMonth + i)
    },
    week: {
      unit: "周", periodName: "本周", gridStep: 4, spacing: 38,
      indexOf: day => Math.floor((day - firstMonday) / 7),
      startOf: i => firstMonday + i * 7
    },
    day: {
      unit: "日", periodName: "当天", gridStep: 7, spacing: 21,
      indexOf: day => day - first,
      startOf: i => first + i
    }
  };

  function buildSeries(interval) {
    const {indexOf, startOf} = interval;
    const periods = Array.from({length: indexOf(finalDay) + 1}, (_, i) => ({
      start: Math.max(first, startOf(i)),
      end: Math.min(finalDay, startOf(i + 1) - 1),
      commits: [], people: new Set(), newPeople: new Set()
    }));
    const seen = new Set();
    for (const [time, hash, ...people] of data.commits) {
      const period = periods[indexOf(dayOf(time))];
      period.commits.push(hash);
      for (const id of people) {
        period.people.add(id);
        if (!seen.has(id)) period.newPeople.add(id);
        seen.add(id);
      }
    }
    const peakIndex = periods.reduce((best, d, i) =>
      d.commits.length > periods[best].commits.length ? i : best, 0);
    return {...interval, periods, peakIndex, peak: periods[peakIndex].commits.length,
      last: periods.length - 1};
  }
  const series = Object.fromEntries(Object.entries(intervals).map(([key, interval]) =>
    [key, buildSeries(interval)]));
  let view = series.month;
  let speed = 1;
  function label(period) {
    const start = date(period.start);
    if (view === series.month) return start.slice(0, 7);
    if (view === series.day) return start;
    const end = date(period.end);
    return start + " – " + (start.slice(0, 4) === end.slice(0, 4) ? end.slice(5) : end);
  }
  const github = "https://github.com/" + project.github;
  document.title = "贡献心电图 · " + project.name;
  $("project-name").textContent = project.name;
  $("source").textContent = project.github + " · " + project.ref + " ↗";
  $("release-panel").hidden = $("release-key").hidden = !releases.length;
  $("source").href = github + "/commit/" + data.head;
  $("logo").src = $("favicon").href = project.logo;
  $("start").textContent = date(first);
  $("end").textContent = date(finalDay);
  $("totals").textContent = data.commits.length.toLocaleString("zh-CN") + " 次提交 · " +
    data.p.length + " 位贡献者 · " + releases.length + " 个版本";

  const clamp = value => Math.min(view.last, Math.max(0, value));
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let position = reduced.matches ? view.peakIndex : 0;
  let playing = !reduced.matches;
  let frame = 0, previous = null, shownIndex = -1, shownPlaying;
  let viewport, overviewWindow = "";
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
    const {periods, peak, last, indexOf} = view;
    const top = 25, bottom = h - 23, usable = bottom - top;
    const x = i => last ? i / last * (w - 1) : w / 2;
    const columns = Math.max(1, Math.min(periods.length, Math.floor(w)));
    const bins = new Uint32Array(columns);
    periods.forEach((period, i) => {
      const bin = Math.round(i / Math.max(1, last) * (columns - 1));
      bins[bin] = Math.max(bins[bin], period.commits.length);
    });
    g.fillStyle = "#594363"; g.fillRect(0, bottom, w, 1);
    g.font = "11px ui-monospace, monospace";
    let year = "", lastTick = -50;
    periods.forEach((p, i) => {
      const current = date(p.start).slice(0, 4);
      if (year === current) return;
      year = current;
      const px = x(i);
      g.fillStyle = "#594363"; g.fillRect(px, top, 1, usable + 4);
      if (px - lastTick < 36 || px > w - 32) return;
      g.fillStyle = "#d9c8df"; g.textAlign = "left"; g.fillText(year, px + 2, h - 5);
      lastTick = px;
    });
    const barWidth = Math.max(1, (w - 1) / Math.max(1, columns - 1) * .86);
    g.fillStyle = "#c38ed6";
    bins.forEach((n, bin) => {
      const center = columns > 1 ? bin / (columns - 1) * (w - 1) : w / 2;
      if (n) g.fillRect(center - barWidth / 2, bottom - usable * n / peak, barWidth, usable * n / peak);
    });
    g.fillStyle = "#f5d5a2";
    releases.forEach(r => g.fillRect(x(indexOf(releaseDay(r.day))), bottom + 1, 2, 5));
    const peakX = x(view.peakIndex);
    g.fillStyle = "#f5dbff";
    g.beginPath(); g.arc(peakX, top, 2.6, 0, Math.PI * 2); g.fill();
    const title = "峰值 " + peak + " 次/" + view.unit;
    const titleX = Math.max(0, Math.min(w - g.measureText(title).width, peakX - 18));
    g.textAlign = "left"; g.fillText(title, titleX, top - 8);
  }

  // X offsets are fractions of one period; the R peak is its commit count.
  const beat = [[-.5,0],[-.32,0],[-.24,.09],[-.17,0],[-.08,-.09],[0,1],[.085,-.2],[.16,0],[.27,.14],[.38,0],[.5,0]];
  function drawWave() {
    const {periods, peak, last, indexOf, spacing, gridStep} = view;
    const {g, w, h} = context($("wave"));
    const left = 35, right = w - 16, base = h * .75, amp = base - 48;
    const span = Math.min(last + 1, Math.max(7, Math.round((right - left) / spacing)));
    const begin = Math.max(-.5, Math.min(last + .5 - span, position - span * .77));
    const scale = (right - left) / span;
    const x = day => left + (day - begin) * scale;
    viewport = {left, right, begin, scale};
    const from = clamp(begin) / Math.max(1, last) * 100;
    const to = last ? clamp(begin + span) / last * 100 : 100;
    const style = "left:" + from.toFixed(2) + "%;width:" + (to - from).toFixed(2) + "%";
    if (style !== overviewWindow) {
      $("window").style.cssText = style;
      overviewWindow = style;
    }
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
      const major = i % gridStep === 0;
      g.fillStyle = major ? "#413249" : "#31253b";
      g.fillRect(px, 12, 1, base + amp * .21 - 12);
      if (major) {
        const tick = date(periods[i].start);
        g.fillStyle = "#bcabc5"; g.textAlign = "center";
        g.fillText(view === series.month ? tick.slice(0, 7) : tick.slice(5), px, h - 8);
      }
    }
    releases.forEach(r => {
      const idx = indexOf(releaseDay(r.day));
      if (idx < lo || idx > hi) return;
      const px = x(idx);
      g.strokeStyle = "#d9b67e"; g.setLineDash([3, 5]); g.beginPath();
      g.moveTo(px, 17); g.lineTo(px, base); g.stroke(); g.setLineDash([]);
      g.fillStyle = "#f5d5a2"; g.textAlign = "left"; g.fillText(r.tag, px + 4, 14);
    });
    const trace = new Path2D();
    trace.moveTo(x(lo - .5), base);
    for (let i = lo; i <= hi; i++) {
      const amplitude = amp * periods[i].commits.length / peak;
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
      const newcomers = periods[i].newPeople;
      if (!newcomers.size) continue;
      const px = x(i);
      if (px < left + 14 || px + 16 > nextLabel) continue;
      const y = Math.max(34, base - amp * periods[i].commits.length / peak - 25);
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

  function renderPeriod(force = false) {
    const i = clamp(Math.round(position));
    if (!force && i === shownIndex && playing === shownPlaying) return;
    shownIndex = i; shownPlaying = playing;
    const d = view.periods[i];
    const periodLabel = label(d);
    $("seek").value = i; $("seek").setAttribute("aria-valuetext", periodLabel + "，" + d.commits.length + " 次提交");
    $("date").textContent = periodLabel; $("count").textContent = d.commits.length;
    $("toggle").textContent = playing ? "暂停" : position >= view.last ? "重播" : "播放";
    $("state").textContent = playing ? "播放中 · UTC" : "已暂停 · UTC";
    $("elapsed").textContent = (i + 1) + " / " + view.periods.length + " " + view.unit;
    const meta = d.commits.length ? d.people.size + " 位贡献者 · " + d.newPeople.size + " 位首次贡献" : view.periodName + "没有提交";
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
      const distance = day => day < d.start ? day - d.start : Math.max(0, day - d.end);
      const nearest = releases.reduce((a, b) =>
        Math.abs(distance(b.day)) < Math.abs(distance(a.day)) ? b : a);
      const diff = distance(nearest.day);
      $("release").textContent = nearest.tag;
      $("release-date").textContent = date(nearest.day) + " · " + (diff === 0 ? view.periodName + "发布" :
        diff > 0 ? diff + " 天后发布" : -diff + " 天前发布");
    }
  }

  const Audio = window.AudioContext || window.webkitAudioContext;
  let audio = null, score = null, soundOn = false;
  const soundButton = $("sound");
  soundButton.hidden = !Audio;
  function updateSoundButton() {
    soundButton.textContent = soundOn ? "关闭声音" : "开启声音";
    soundButton.setAttribute("aria-pressed", String(soundOn));
  }
  soundButton.onclick = async () => {
    if (soundOn) {
      soundOn = false;
      score.reset();
      updateSoundButton();
      return;
    }
    soundButton.disabled = true;
    try {
      audio ??= new Audio();
      score ??= window.createPulseScore(audio);
      await audio.resume();
      soundOn = audio.state === "running";
      soundButton.title = soundOn ? "波峰触发低鼓，首次贡献加入高音" : "点击重试开启声音";
    } catch {
      soundOn = false;
      soundButton.title = "声音未能开启，点击重试";
    } finally {
      soundButton.disabled = false;
      updateSoundButton();
    }
  };

  function tick(now) {
    if (!playing) return;
    if (document.hidden) {
      previous = null;
      frame = requestAnimationFrame(tick);
      return;
    }
    if (soundOn && audio.state === "running") {
      if (!score.active) score.start(position, view, BEAT_MS / (1000 * speed));
      position = score.position();
    } else {
      if (score?.active) score.reset();
      if (previous !== null) position = clamp(position + (now - previous) / BEAT_MS * speed);
    }
    previous = now;
    if (position >= view.last) playing = false;
    drawWave(); renderPeriod();
    if (playing) frame = requestAnimationFrame(tick);
  }
  function select(pos) {
    score?.reset();
    cancelAnimationFrame(frame); playing = false; previous = null; position = clamp(pos);
    drawWave(); renderPeriod(true);
  }
  $("toggle").onclick = () => {
    if (playing) { select(position); return; }
    if (position >= view.last) position = 0;
    score?.reset();
    playing = true; previous = null; renderPeriod(true); frame = requestAnimationFrame(tick);
  };
  function updateControls() {
    const unit = view.unit;
    $("seek").max = view.last;
    $("unit").textContent = "次提交 / " + unit;
    $("detail-title").textContent = view.periodName + "记录";
    $("peak").title = label(view.periods[view.peakIndex]) + " · " + view.peak + " 次提交";
    $("wave").setAttribute("aria-label", "每" + unit + "提交曲线，点击可暂停");
  }
  // Keep the selected calendar date when switching between intervals.
  let anchor = view.periods[clamp(Math.round(position))].start;
  $("interval").onchange = event => {
    const current = view.periods[clamp(Math.round(position))];
    anchor = Math.max(current.start, Math.min(current.end, anchor));
    score?.reset();
    view = series[event.target.value];
    position = view.indexOf(anchor);
    previous = null;
    updateControls(); drawOverview(); drawWave(); renderPeriod(true);
  };
  $("speed").onchange = event => {
    speed = Number(event.target.value);
    score?.setTempo(BEAT_MS / (1000 * speed));
    previous = null;
  };
  $("peak").onclick = () => select(view.peakIndex);
  $("seek").addEventListener("pointerdown", () => select(position));
  $("seek").oninput = event => select(Number(event.target.value));
  $("wave").onclick = event => {
    const {left, right, begin, scale} = viewport;
    const px = event.clientX - $("wave").getBoundingClientRect().left;
    if (px >= left && px <= right) select(Math.round(begin + (px - left) / scale));
  };
  reduced.addEventListener("change", () => { if (reduced.matches) select(position); });
  document.addEventListener("visibilitychange", () => { score?.reset(); previous = null; });
  new ResizeObserver(() => { drawOverview(); drawWave(); }).observe($("wave"));
  updateControls(); drawOverview(); drawWave(); renderPeriod();
  if (playing) frame = requestAnimationFrame(tick);
})();
