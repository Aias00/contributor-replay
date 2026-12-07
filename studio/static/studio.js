(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const labels = {avatar:"头像回放", ecg:"贡献心电图", constellation:"3D 星团",calendar:"年度日历",terrain:"3D 地形",report:"年度报告"};
  const paths = {avatar:"index.html", ecg:"ecg/index.html", constellation:"constellation/index.html",calendar:"index.html#calendar",terrain:"index.html#terrain",report:"index.html?v=3"};
  const workURL = id => "?work=" + encodeURIComponent(id);
  const current = new URL(location.href).searchParams.get("work");
  const num = n => Number(n).toLocaleString("zh-CN");
  const profile = w => w.kind === "annual" || w.kind === "report";
  const reportMode = new URLSearchParams(location.search).get("kind") === "report";
  const profileButtonLabel = reportMode ? "生成并保存年度报告" : "生成并保存年图";
  const title = w => profile(w) ? w.login + " · " + w.year + (w.kind === "report" ? " 年度报告" : " 年度贡献") : w.repo;
  const summary = w => profile(w)
    ? [num(w.total)+" 次贡献", num(w.active_days)+" 个活跃日", "最长连续 "+num(w.longest_streak)+" 天"]
    : [num(w.commits)+" 次提交", num(w.people)+" 位贡献者"];
  const node = (tag, text, cls) => {
    const el=document.createElement(tag); if (text !== undefined) el.textContent=text;
    if (cls) el.className=cls; return el;
  };
  async function api(path, options) {
    const res=await fetch(path,{cache:"no-store",...options});
    let body;
    try { body=await res.json(); } catch { throw Error("无法连接服务，请稍后重试。"); }
    if (!res.ok) throw Object.assign(Error(body.error || "请求失败，请稍后重试。"),{status:res.status});
    return body;
  }

  $("form").addEventListener("submit", async event => {
    event.preventDefault();
    const effects=[...document.querySelectorAll("input[name=effect]:checked")].map(el=>el.value);
    const err=$("form-error"); err.hidden=true;
    if (!effects.length) { err.textContent="请至少选择一种动画效果。"; err.hidden=false; return; }
    $("submit").disabled=true; $("submit").textContent="正在提交…";
    try {
      const work=await api("api/works",{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({repo:$("repo").value,ref:$("ref").value,effects})});
      location.assign(workURL(work.id));
    } catch (e) {
      err.textContent=e.message; err.hidden=false;
      $("submit").disabled=false; $("submit").textContent="生成并保存";
    }
  });

  $("annual-form").addEventListener("submit", async event => {
    event.preventDefault();
    const button=$("annual-submit"), err=$("annual-error");
    err.hidden=true; button.disabled=true; button.textContent="正在提交…";
    try {
      const work=await api("api/works",{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({kind:reportMode ? "report" : "annual",login:$("login").value,year:Number($("year").value)})});
      location.assign(workURL(work.id));
    } catch (e) {
      err.textContent=e.message; err.hidden=false; button.disabled=false; button.textContent=profileButtonLabel;
    }
  });

  let offset=0, listing=false;
  async function list(reset) {
    if (listing) return;
    listing=true; $("refresh").disabled=$("more").disabled=true;
    try {
      const page=await api("api/works?offset="+(reset ? 0 : offset));
      if (reset) { $("list").replaceChildren(); offset=0; }
      for (const w of page.items) {
        const card=node("a",undefined,"card"); card.href=workURL(w.id);
        const meta=node("div",undefined,"meta-row");
        summary(w).forEach(label=>meta.append(node("span",label)));
        const pills=node("div",undefined,"pills");
        w.effects.forEach(k=>pills.append(node("span",labels[k])));
        const stamp=new Date(w.created*1000), time=node("time",stamp.toLocaleDateString("zh-CN"));
        time.dateTime=stamp.toISOString();
        card.append(node("h3",title(w)),meta,pills,time); $("list").append(card);
      }
      offset+=page.items.length; $("more").hidden=!page.more;
      if (!offset) $("list").append(node("p","生成的作品会显示在这里。","hint"));
    } catch (e) {
      if (!offset) $("list").replaceChildren(node("p",e.message,"error"));
    } finally { listing=false; $("refresh").disabled=$("more").disabled=false; }
  }
  $("refresh").onclick=()=>list(true); $("more").onclick=()=>list(false);

  let poll=0;
  function later(delay) { clearTimeout(poll); poll=setTimeout(loadWork,delay); }
  async function loadWork() {
    if (document.hidden) { later(2500); return; }
    try {
      const w=await api("api/works/"+encodeURIComponent(current));
      if ($("job-title").textContent!==title(w)) {
        document.title=title(w)+" · Replay Studio"; $("job-title").textContent=title(w);
      }
      document.querySelector(".back").href=profile(w) ? "?kind="+w.kind : "./";
      if (w.status==="queued" || w.status==="running") {
        if ($("job-state").textContent!=="生成中") $("job-state").textContent="生成中";
        later(2000);
        return;
      }
      $("job-actions").hidden=false;
      $("job-actions").replaceChildren();
      if (w.status==="ready") {
        $("job-state").textContent="已保存";
        $("copy").hidden=false; $("job-meta").hidden=false;
        $("job-meta").textContent=(profile(w) ? summary(w) : [w.ref,w.head.slice(0,10),...summary(w)]).join(" · ");
        for (const k of w.effects) {
          const link=node("a",k==="report" ? "阅读年度报告" : "播放"+labels[k],"button"); link.href="works/"+w.id+"/"+paths[k];
          $("job-actions").append(link);
        }
        if (w.kind==="annual") {
          const next=node("a","生成这位用户的年度报告","secondary");
          next.href="?"+new URLSearchParams({kind:"report",login:w.login,year:w.year});
          $("job-actions").append(next);
        }
        list(true);
      } else if (w.status==="failed") {
        $("job-state").textContent="生成失败";
        $("job-message").hidden=false; $("job-message").textContent=w.message;
        const retry=node("button","重新填写","secondary");
        retry.onclick=()=>{ const url=new URL("./",location.href);
          url.search=new URLSearchParams(profile(w) ? {kind:w.kind,login:w.login,year:w.year}
            : {repo:w.repo,ref:w.ref,effects:w.effects.join(",")}).toString();
          location.assign(url); };
        $("job-actions").append(retry);
      } else { later(2000); }
    } catch (e) {
      if (e.status===404) {
        $("job-title").textContent="作品不存在";
        $("job-state").textContent="";
      } else {
        later(5000);
      }
    }
  }
  $("copy").onclick=async()=>{
    try { await navigator.clipboard.writeText(new URL(workURL(current),location.href).href);
      $("copy").textContent="已复制"; setTimeout(()=>$("copy").textContent="复制作品链接",1600);
    } catch { window.prompt("复制作品链接",location.href); }
  };
  if (current) {
    $("builder").hidden=true; $("result").hidden=false;
    if (/^[0-9a-f]{32}$/.test(current)) loadWork(); else { $("job-title").textContent="作品地址无效"; $("copy").hidden=true; }
  } else {
    const params=new URLSearchParams(location.search);
    if (reportMode || params.get("kind")==="annual") {
      $("builder").hidden=true; $("annual-builder").hidden=false;
      if (reportMode) {
        $("profile-title").textContent="GitHub 年度报告";
        $("profile-intro").textContent="选择用户和年份，回顾这一年参与了哪些仓库、提交过哪些关键改动。";
        $("profile-hint").textContent="报告结合公开贡献日历和本人发起的公开 PR 生成，完成后保存在公开作品库。";
        $("annual-submit").textContent=profileButtonLabel;
        const modes=$("annual-builder").querySelector(".builder-modes");
        modes.querySelector("[aria-current]").removeAttribute("aria-current");
        modes.querySelector('a[href="?kind=report"]').setAttribute("aria-current","page");
      }
      document.title=$("profile-title").textContent+" · Replay Studio";
      const currentYear=new Date().getUTCFullYear();
      for (let year=currentYear; year>=2008; year--) $("year").add(new Option(year+" 年",String(year)));
      const selected=params.has("year") ? Number(params.get("year")) : (reportMode ? currentYear-1 : currentYear);
      if (Number.isInteger(selected) && selected>=2008 && selected<=currentYear) $("year").value=String(selected);
      $("login").value=params.get("login") || "";
    }
    $("repo").value=params.get("repo") || ""; $("ref").value=params.get("ref") || "";
    if (params.has("effects")) { const wanted=params.get("effects").split(",");
      document.querySelectorAll("input[name=effect]").forEach(el=>el.checked=wanted.includes(el.value)); }
  }
  list(true);
})();
