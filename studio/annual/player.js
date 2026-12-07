(() => {
  "use strict";

  const $ = id => document.getElementById(id);
  const plot = $("plot");
  const viewport = $("plot-scroll");
  const modeButtons = [...document.querySelectorAll("[data-view]")];
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const number = new Intl.NumberFormat("zh-CN");
  const weekdays = ["一", "二", "三", "四", "五", "六", "日"];
  const dayMillis = 86_400_000;
  const plotWidth = 1116;
  const stepDelay = 225;
  const terrainScale = 18.3;
  const terrainAngle = 7 * Math.PI / 180;
  const weekdayAngle = terrainAngle + 2 * Math.PI / 3;
  const elevationAngle = terrainAngle + 4 * Math.PI / 3;
  const elevationSlope = Math.cos(elevationAngle) / -Math.sin(elevationAngle);

  let yearData;
  let mode;
  let selected = 0;
  let previewed = null;
  let dates = [];
  let terrainIndex = [];
  let playhead = null;
  let playing = false;
  let followPlayback = false;
  let timer;

  function utcStartOfYear(year) {
    const date = new Date(0);
    date.setUTCFullYear(year, 0, 1);
    return date.getTime();
  }

  function contributionLevel(count) {
    if (count === null) return "future";
    if (count === 0) return 0;
    if (count < 4) return 1;
    if (count < 8) return 2;
    if (count < 16) return 3;
    return 4;
  }

  function readYear(data) {
    const validCount = value => Number.isSafeInteger(value) && value >= 0;
    if (!data || typeof data.login !== "string" || !data.login.trim() ||
        !Number.isInteger(data.year) || data.year < 1 || data.year > 9999 ||
        !Array.isArray(data.days) || !validCount(data.total) ||
        !validCount(data.active_days) || !validCount(data.longest_streak)) {
      throw new Error("年度数据格式不完整。");
    }

    const start = utcStartOfYear(data.year);
    const length = (utcStartOfYear(data.year + 1) - start) / dayMillis;
    const offset = (new Date(start).getUTCDay() + 6) % 7;
    if (data.days.length > length) throw new Error("年度数据的日期超出所选年份。");

    const months = [];
    let peak = 0;
    const days = Array.from({ length }, (_, index) => {
      const date = new Date(start + index * dayMillis);
      const iso = date.toISOString().slice(0, 10);
      const slot = index + offset;
      const week = Math.floor(slot / 7);
      const weekday = slot % 7;
      let count = null;

      if (index < data.days.length) {
        const record = data.days[index];
        if (record?.date !== iso || !validCount(record.count)) {
          throw new Error("年度数据包含无效或不连续的日期记录。");
        }
        count = record.count;
        peak = Math.max(peak, count);
      }
      if (date.getUTCDate() === 1) months.push({ label: `${date.getUTCMonth() + 1}月`, week });
      return Object.freeze({ index, iso, week, weekday, count, level: contributionLevel(count) });
    });

    const lastRecorded = days[data.days.length - 1];
    const snapshot = typeof data.as_of === "string" ? data.as_of.match(/^\d{4}-\d{2}-\d{2}(?=$|T| )/)?.[0] : null;
    return {
      login: data.login,
      year: data.year,
      total: data.total,
      activeDays: data.active_days,
      longestStreak: data.longest_streak,
      snapshot,
      firstRecorded: data.days.length ? days[0].iso : null,
      lastRecorded,
      lastRecordedWeek: lastRecorded?.week ?? -1,
      weeks: Math.ceil((offset + length) / 7),
      offset,
      peak,
      months,
      days: Object.freeze(days)
    };
  }

  function renderSummary() {
    const { login, year, total, activeDays, longestStreak, firstRecorded, lastRecorded, snapshot } = yearData;
    document.title = `@${login} · ${year} 年度贡献 · Replay Studio`;
    $("profile").textContent = `@${login}`;
    $("profile").href = `https://github.com/${encodeURIComponent(login)}`;
    $("year").textContent = year;
    $("total").textContent = number.format(total);
    $("active-days").textContent = number.format(activeDays);
    $("longest-streak").textContent = number.format(longestStreak);

    const range = lastRecorded
      ? `${firstRecorded} 至 ${lastRecorded.iso}`
      : "暂无已收录日期";
    $("snapshot").textContent = snapshot && snapshot !== lastRecorded?.iso
      ? `${range} · 快照 ${snapshot}`
      : range;
  }

  function svg(name, attributes, content) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (content !== undefined) node.textContent = content;
    return node;
  }

  function polygon(className, points) {
    return svg("polygon", { class: className, points: points.map(point => point.join(",")).join(" ") });
  }

  function line(className, [x1, y1], [x2, y2]) {
    return svg("line", { class: className, x1, y1, x2, y2 });
  }

  function plotLabel(className, [x, y], content, anchor = "middle") {
    return svg("text", { class: className, x, y, "text-anchor": anchor }, content);
  }

  function readableCount(day) {
    return day.count === null ? "未来日期" : `${number.format(day.count)} 次贡献`;
  }

  function dayGroup(day, interactive = true) {
    const group = svg("g", { class: `day level-${day.level}`, "data-index": day.index });
    if (interactive) {
      group.setAttribute("role", "button");
      group.setAttribute("aria-label", `${day.iso}，周${weekdays[day.weekday]}，${readableCount(day)}`);
      dates[day.index] = group;
    } else {
      terrainIndex[day.index] = group;
    }
    return group;
  }

  function futurePattern() {
    const defs = svg("defs", {});
    const pattern = svg("pattern", { id: "future-pattern", width: 5, height: 5, patternUnits: "userSpaceOnUse" });
    pattern.append(
      svg("rect", { width: 5, height: 5, fill: "#252941" }),
      svg("path", { d: "M-1 1 1 -1 M0 5 5 0 M4 6 6 4", stroke: "#69718b", "stroke-width": 1 })
    );
    defs.append(pattern);
    return defs;
  }

  function drawCalendar() {
    const labels = svg("g", { "aria-hidden": "true" });
    const firstX = 53;
    const firstY = 48;
    const column = 19.25;
    const row = 22;
    labels.append(line("plot-rule", [firstX, 37], [firstX + yearData.weeks * column - 3, 37]));
    for (const month of yearData.months) {
      const x = firstX + month.week * column;
      labels.append(plotLabel("axis-label", [x, 27], month.label, "start"));
      labels.append(line("plot-rule", [x, 34], [x, 40]));
    }
    weekdays.forEach((name, index) => {
      labels.append(plotLabel("weekday-label", [38, firstY + index * row + 13], `周${name}`, "end"));
    });
    plot.append(labels);

    const layer = svg("g", {});
    for (const day of yearData.days) {
      const group = dayGroup(day);
      group.append(svg("rect", {
        class: "recorded-top",
        x: firstX + day.week * column,
        y: firstY + day.weekday * row,
        width: 16,
        height: 18,
        rx: 3
      }));
      layer.append(group);
    }
    plot.append(layer);
  }

  // The three projected axes are 120° apart. Rotate the chart to fit the long week axis.
  function project(week, weekday, lift = 0) {
    const x = terrainScale * (week * Math.cos(terrainAngle) + weekday * Math.cos(weekdayAngle));
    const y = terrainScale * (week * Math.sin(terrainAngle) + weekday * Math.sin(weekdayAngle));
    return [125 + x + lift * elevationSlope, 120 + y - lift];
  }

  function footprint(week, weekday, width, depth, lift = 0) {
    return [
      project(week, weekday, lift),
      project(week + width, weekday, lift),
      project(week + width, weekday + depth, lift),
      project(week, weekday + depth, lift)
    ];
  }

  function drawTerrainFloor() {
    const floor = svg("g", { "aria-hidden": "true" });
    const [backLeft, backRight, frontRight, frontLeft] = footprint(-.2, -.2, yearData.weeks + .22, 7.25);
    const lowered = ([x, y]) => [x - 6 * elevationSlope, y + 6];
    floor.append(
      polygon("terrain-floor-side", [backRight, frontRight, lowered(frontRight), lowered(backRight)]),
      polygon("terrain-floor-side", [frontRight, frontLeft, lowered(frontLeft), lowered(frontRight)]),
      polygon("terrain-floor", [backLeft, backRight, frontRight, frontLeft])
    );
    for (const month of yearData.months) {
      const week = month.week + .43;
      floor.append(line("plot-rule", project(week, 7.45), project(week, 7.75)));
      floor.append(plotLabel("axis-label", project(week, 8.85), month.label));
    }
    return floor;
  }

  function drawTerrainIndex() {
    const layer = svg("g", { "aria-hidden": "true" });
    const indexX = 85;
    const indexY = 388;
    layer.append(
      line("plot-rule", [17, 374], [plotWidth - 17, 374]),
      plotLabel("index-label", [17, 397], "日期索引", "start")
    );
    weekdays.forEach((name, index) => {
      layer.append(plotLabel("index-label", [76, indexY + index * 11 + 9], name, "end"));
    });
    for (const day of yearData.days) {
      const group = dayGroup(day, false);
      group.append(svg("rect", {
        class: "index-cell",
        x: indexX + day.week * 18.65,
        y: indexY + day.weekday * 11,
        width: 16,
        height: 10,
        rx: 1.5
      }));
      layer.append(group);
    }
    return layer;
  }

  function drawTerrain() {
    const layer = svg("g", {});
    const maxHeight = Math.log1p(Math.max(8, yearData.peak));
    // Each step towards the front along either floor axis brings a column closer.
    const depth = day => day.week + day.weekday;
    const sortedDays = [...yearData.days].sort((a, b) => depth(a) - depth(b));
    for (const day of sortedDays) {
      const group = dayGroup(day);
      const base = footprint(day.week, day.weekday, .87, .83);
      const lift = day.count > 0 ? 8 + 98 * Math.log1p(day.count) / maxHeight : 0;
      const top = footprint(day.week, day.weekday, .87, .83, lift);
      const faces = svg("g", { class: "terrain-recorded", "aria-hidden": "true" });
      if (lift) {
        faces.append(
          polygon("recorded-right", [top[1], top[2], base[2], base[1]]),
          polygon("recorded-front", [top[2], top[3], base[3], base[2]])
        );
      }
      faces.append(polygon("recorded-top", top));
      if (day.count !== null) group.append(polygon("unplayed-top", base));
      group.append(faces);
      layer.append(group);
    }
    plot.append(drawTerrainFloor(), layer, drawTerrainIndex());
  }

  function showDetail(index) {
    const day = yearData.days[index];
    const time = $("detail-date");
    time.dateTime = day.iso;
    time.textContent = `${day.iso} · 周${weekdays[day.weekday]}`;
    $("detail-count").textContent = readableCount(day);
    time.parentElement.classList.toggle("is-future", day.count === null);
  }

  function paintDate(index) {
    if (index === null) return;
    const node = dates[index];
    const active = index === selected;
    node.setAttribute("tabindex", active ? "0" : "-1");
    node.setAttribute("aria-pressed", String(active));
    for (const item of [node, terrainIndex[index]]) {
      if (!item) continue;
      item.classList.toggle("is-selected", active);
      item.classList.toggle("is-preview", index === previewed);
    }
  }

  function paintReplay() {
    for (const day of yearData.days) {
      const unplayed = playhead !== null && day.count !== null && day.week > playhead;
      dates[day.index].classList.toggle("is-unplayed", unplayed);
      terrainIndex[day.index]?.classList.toggle("is-unplayed", unplayed);
    }
  }

  function revealDate(index) {
    const item = dates[index].getBoundingClientRect();
    const frame = viewport.getBoundingClientRect();
    const inset = 12;
    if (item.left < frame.left + inset) {
      viewport.scrollLeft += item.left - frame.left - inset;
    } else if (item.right > frame.right - inset) {
      viewport.scrollLeft += item.right - frame.right + inset;
    }
  }

  function setMode(next) {
    if (mode === next) return;
    const dateHadFocus = plot.contains(document.activeElement);
    mode = next;
    previewed = null;
    dates = [];
    terrainIndex = [];
    const isTerrain = mode === "terrain";
    $("view-title").textContent = isTerrain ? "贡献地形" : "贡献日历";
    plot.setAttribute("viewBox", `0 0 ${plotWidth} ${isTerrain ? 480 : 219}`);
    plot.replaceChildren(futurePattern());
    if (isTerrain) drawTerrain();
    else drawCalendar();
    dates.forEach((_, index) => paintDate(index));
    paintReplay();
    for (const button of modeButtons) button.setAttribute("aria-pressed", String(button.dataset.view === mode));
    showDetail(selected);
    revealDate(selected);
    if (dateHadFocus) dates[selected].focus({ preventScroll: true });
  }

  function setPreview(index) {
    if (index === previewed) return;
    const previous = previewed;
    previewed = index;
    paintDate(previous);
    paintDate(index);
    showDetail(index ?? selected);
  }

  function selectDate(index, reveal = false) {
    if (playing) {
      stopPlayback();
      announce("周回放已暂停。");
    }
    const previous = selected;
    const formerPreview = previewed;
    previewed = null;
    selected = index;
    paintDate(formerPreview);
    paintDate(previous);
    paintDate(index);
    showDetail(index);
    dates[index].focus({ preventScroll: true });
    if (reveal) revealDate(index);
  }

  function dateFromTarget(target) {
    const group = target instanceof Element ? target.closest("[data-index]") : null;
    return group ? Number(group.dataset.index) : null;
  }

  function handleDateKey(event) {
    const index = dateFromTarget(event.target);
    if (index === null) return;
    const day = yearData.days[index];
    const last = yearData.days.length - 1;
    let next;
    switch (event.key) {
      case "ArrowLeft": next = index - 7; break;
      case "ArrowRight": next = index + 7; break;
      case "ArrowUp": next = day.weekday ? index - 1 : index; break;
      case "ArrowDown": next = day.weekday < 6 ? index + 1 : index; break;
      case "Home": next = event.ctrlKey || event.metaKey ? 0 : index - day.weekday; break;
      case "End": next = event.ctrlKey || event.metaKey ? last : index + 6 - day.weekday; break;
      case "Enter":
      case " ": next = index; break;
      default: return;
    }
    event.preventDefault();
    selectDate(Math.max(0, Math.min(next, last)), true);
  }

  function announce(text) {
    $("announcement").textContent = text;
  }

  function renderPlaybackControls() {
    const lastWeek = yearData.lastRecordedWeek;
    const inOverview = playhead === null;
    const atEnd = !inOverview && playhead === lastWeek;
    $("play").disabled = lastWeek < 0;
    $("restart").disabled = lastWeek < 0;
    $("overview").setAttribute("aria-pressed", String(inOverview));
    $("play-icon").textContent = playing ? "Ⅱ" : "▶";

    let label = reducedMotion.matches ? "逐周查看" : "按周回放";
    if (playing) label = "暂停回放";
    else if (atEnd) label = reducedMotion.matches ? "重新查看" : "再次播放";
    else if (!inOverview) label = reducedMotion.matches ? "下一周" : "继续回放";
    $("play-label").textContent = label;

    const progress = $("progress");
    $("replay-state").hidden = inOverview;
    progress.hidden = inOverview;
    $("legend-unplayed").hidden = inOverview || atEnd;
    if (inOverview) return;
    progress.max = lastWeek + 1;
    progress.value = playhead + 1;
    const weekStart = Math.max(0, 7 * playhead - yearData.offset);
    const weekEnd = Math.min(7 * playhead - yearData.offset + 6, yearData.lastRecorded.index);
    const start = yearData.days[weekStart].iso.slice(5);
    const end = yearData.days[weekEnd].iso.slice(5);
    $("replay-state").textContent = `第 ${playhead + 1} / ${lastWeek + 1} 周 · ${start} 至 ${end}`;
  }

  function seek(week) {
    playhead = week;
    paintReplay();
    renderPlaybackControls();
    if (followPlayback && week !== null) {
      const first = Math.max(0, week * 7 - yearData.offset);
      revealDate(first);
    }
  }

  function stopPlayback() {
    window.clearTimeout(timer);
    playing = false;
    renderPlaybackControls();
  }

  function nextWeek() {
    seek(playhead + 1);
    if (playhead === yearData.lastRecordedWeek) {
      stopPlayback();
      announce("周回放已结束。");
      return;
    }
    timer = window.setTimeout(nextWeek, stepDelay);
  }

  function beginPlayback(message) {
    if (playhead < yearData.lastRecordedWeek) {
      playing = true;
      renderPlaybackControls();
      timer = window.setTimeout(nextWeek, stepDelay);
    }
    announce(message);
  }

  function restart() {
    stopPlayback();
    followPlayback = true;
    seek(0);
    if (reducedMotion.matches) {
      announce($("replay-state").textContent);
    } else {
      beginPlayback("从第一周开始回放。");
    }
  }

  function togglePlayback() {
    if (playing) {
      stopPlayback();
      announce("周回放已暂停。");
    } else if (playhead === null || playhead === yearData.lastRecordedWeek) {
      restart();
    } else if (reducedMotion.matches) {
      followPlayback = true;
      seek(playhead + 1);
      announce($("replay-state").textContent);
    } else {
      followPlayback = true;
      beginPlayback("继续按周回放。");
    }
  }

  function modeFromHash() {
    return location.hash === "#calendar" ? "calendar" : "terrain";
  }

  function bindControls() {
    for (const button of modeButtons) {
      button.addEventListener("click", () => {
        const next = button.dataset.view;
        history.replaceState(history.state, "", `#${next}`);
        setMode(next);
      });
    }
    window.addEventListener("hashchange", () => setMode(modeFromHash()));
    plot.addEventListener("click", event => {
      const index = dateFromTarget(event.target);
      if (index !== null) selectDate(index);
    });
    plot.addEventListener("pointerover", event => {
      if (event.pointerType !== "touch") setPreview(dateFromTarget(event.target));
    });
    plot.addEventListener("pointerout", event => {
      if (event.pointerType !== "touch") {
        setPreview(plot.contains(event.relatedTarget) ? dateFromTarget(event.relatedTarget) : null);
      }
    });
    plot.addEventListener("keydown", handleDateKey);
    viewport.addEventListener("wheel", () => { followPlayback = false; }, { passive: true });
    viewport.addEventListener("touchstart", () => { followPlayback = false; }, { passive: true });
    $("play").addEventListener("click", togglePlayback);
    $("restart").addEventListener("click", restart);
    $("overview").addEventListener("click", () => {
      stopPlayback();
      seek(null);
      revealDate(selected);
      announce("已返回全年总览。");
    });
    reducedMotion.addEventListener("change", () => {
      if (reducedMotion.matches && playing) {
        stopPlayback();
        announce("周回放已暂停，可以逐周查看。");
      } else renderPlaybackControls();
    });
  }

  async function load() {
    $("loading").hidden = false;
    $("failure").hidden = true;
    try {
      const response = await fetch("./calendar.json");
      if (!response.ok) throw new Error("无法读取此作品的日历数据。");
      yearData = readYear(await response.json());
      renderSummary();
      $("player").hidden = false;
      setMode(modeFromHash());
      renderPlaybackControls();
      bindControls();
    } catch (error) {
      $("player").hidden = true;
      $("failure").hidden = false;
      $("error-message").textContent = error instanceof SyntaxError
        ? "此作品的日历数据无法解析。"
        : error instanceof TypeError ? "暂时无法加载日历数据，请稍后重试。" : error.message;
    } finally {
      $("loading").hidden = true;
    }
  }

  $("retry").addEventListener("click", load);
  load();
})();
