(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const labels = {avatar:"头像回放", ecg:"贡献心电图", constellation:"3D 星团"};
  const paths = {avatar:"index.html", ecg:"ecg/index.html", constellation:"constellation/index.html"};
  const statuses = {queued:"排队中",running:"生成中",ready:"已保存",failed:"生成失败"};
  const workURL = id => "?work=" + encodeURIComponent(id);
  const current = new URL(location.href).searchParams.get("work");
  const num = n => Number(n).toLocaleString("zh-CN");
  const node = (tag, text, cls) => {
    const el=document.createElement(tag); if (text !== undefined) el.textContent=text;
    if (cls) el.className=cls; return el;
  };
  async function api(path, options) {
    const res=await fetch(path,{cache:"no-store",...options});
    let body;
    try { body=await res.json(); } catch { throw Error("无法连接服务，请稍后重试。"); }
    if (!res.ok) throw Error(body.error || "请求失败，请稍后重试。");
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
        meta.append(node("span",num(w.commits)+" 次提交"),node("span",num(w.people)+" 位贡献者"));
        const pills=node("div",undefined,"pills");
        w.effects.forEach(k=>pills.append(node("span",labels[k])));
        const stamp=new Date(w.created*1000), time=node("time",stamp.toLocaleDateString("zh-CN"));
        time.dateTime=stamp.toISOString();
        card.append(node("h3",w.repo),meta,pills,time); $("list").append(card);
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
      document.title=w.repo+" · Replay Studio"; $("job-title").textContent=w.repo;
      $("job-state").textContent=statuses[w.status] || w.status;
      $("job-message").textContent=w.message; $("job-actions").replaceChildren();
      $("job-meta").textContent=w.status==="ready"
        ? [w.ref,w.head.slice(0,10),num(w.commits)+" 次提交",num(w.people)+" 位贡献者"].join(" · ")
        : w.effects.map(k=>labels[k]).join(" · ");
      if (w.status==="ready") {
        for (const k of w.effects) {
          const link=node("a","播放"+labels[k],"button"); link.href="works/"+w.id+"/"+paths[k];
          $("job-actions").append(link);
        }
        list(true);
      } else if (w.status==="failed") {
        const retry=node("button","重新填写","secondary");
        retry.onclick=()=>{ const url=new URL("./",location.href); url.searchParams.set("repo",w.repo);
          url.searchParams.set("ref",w.ref); url.searchParams.set("effects",w.effects.join(",")); location.assign(url); };
        $("job-actions").append(retry);
      } else { later(2000); }
    } catch (e) { $("job-message").textContent=e.message; if (e.message.includes("未找到")) $("job-title").textContent="作品不存在"; else later(5000); }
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
    $("repo").value=params.get("repo") || ""; $("ref").value=params.get("ref") || "";
    if (params.has("effects")) { const wanted=params.get("effects").split(",");
      document.querySelectorAll("input[name=effect]").forEach(el=>el.checked=wanted.includes(el.value)); }
  }
  list(true);
})();
