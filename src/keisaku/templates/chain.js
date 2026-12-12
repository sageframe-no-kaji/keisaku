(() => {
  const inventory = JSON.parse(document.getElementById('chain-data').textContent);
  const pane = document.getElementById('chain-pane');
  const content = pane.querySelector('.pane-content');
  const close = pane.querySelector('.pane-close');
  const edit = document.getElementById('chain-edit');
  const projects = document.getElementById('projects');
  const narrow = matchMedia('(max-width:740px)');
  const slotNames = {K1:'Seed', K2:'System design', K3:'README', K4:'Ho overview', K6:'State memory'};
  const workspace = document.getElementById('workspace');
  const shell = document.getElementById('pane-shell');
  const grip = document.getElementById('chain-splitter');
  let invoker;
  const widthKey = 'keisaku.chain.pane-width';
  let preferredWidth = null;
  try {
    const saved = localStorage.getItem(widthKey);
    if (saved && /^[1-9]\d*$/.test(saved) && Number.isSafeInteger(Number(saved))) {
      preferredWidth = Number(saved);
    }
  } catch { /* Storage can be unavailable. Keep the in-page choice. */ }
  function rememberWidth() {
    if (preferredWidth === null) return;
    try { localStorage.setItem(widthKey,String(preferredWidth)); } catch { /* The width still applies on this page. */ }
  }
  let drag;
  const isOpen = () => workspace.classList.contains('chain-visible');

  function limits() {
    return {min:360, max:Math.max(360, workspace.clientWidth - 320 - grip.offsetWidth)};
  }
  function paneWidth() {
    const {min,max} = limits();
    return Math.round(Math.max(min, Math.min(max, preferredWidth ?? workspace.clientWidth * 0.6)));
  }
  function sizePane() {
    const width = paneWidth();
    workspace.style.setProperty('--pane-w', width+'px');
    const {min,max} = limits();
    for (const [key,value] of Object.entries({min,max,now:width})) {
      grip.setAttribute('aria-value'+key, String(value));
    }
    grip.setAttribute('aria-valuetext', width+' pixels for the chain pane');
  }
  function setWidth(px) {
    const {min,max} = limits();
    preferredWidth = Math.round(Math.max(min, Math.min(max,px)));
    sizePane();
  }
  grip.addEventListener('pointerdown',event=>{
    if (event.button !== 0 || !event.isPrimary) return;
    event.preventDefault();
    grip.focus({preventScroll:true});
    drag = {x:event.clientX,width:paneWidth(),id:event.pointerId};
    workspace.classList.add('is-resizing');
    grip.setPointerCapture(event.pointerId);
  });
  grip.addEventListener('pointermove',event=>{
    if (drag?.id === event.pointerId) setWidth(drag.width + drag.x - event.clientX);
  });
  function finishDrag() {
    if (drag) rememberWidth();
    drag = null;
    workspace.classList.remove('is-resizing');
  }
  grip.addEventListener('lostpointercapture',finishDrag);
  grip.addEventListener('keydown',event=>{
    const {min,max} = limits();
    const targets = {ArrowLeft:paneWidth()+32, ArrowRight:paneWidth()-32, Home:min, End:max};
    if (!(event.key in targets)) return;
    event.preventDefault();
    workspace.classList.add('is-resizing');
    setWidth(targets[event.key]);
    rememberWidth();
    shell.getBoundingClientRect(); // Commit the keyboard step without interpolating.
    workspace.classList.remove('is-resizing');
  });
  window.addEventListener('resize',sizePane);
  sizePane();

  function node(tag, text, style) {
    const element = document.createElement(tag);
    if (text != null) element.textContent = text;
    if (style) element.className = style;
    return element;
  }
  const verified = JSON.parse(document.getElementById('verified-links')?.textContent || '{}');
  function link(label,href) {
    if (!href) return document.createTextNode(label);
    const anchor = node('a',label);
    if (/^\/chain-doc\/[A-Za-z0-9_-]+$/.test(href)) {
      anchor.href = href;
      anchor.dataset.localDocument = '';
    } else if (/^https?:\/\//i.test(href)) {
      anchor.href = href;
      anchor.target = '_blank';
      anchor.rel = 'noopener noreferrer';
    } else return document.createTextNode(label);
    return anchor;
  }
  function filePath(path, tag='code', prefix='', suffix='') {
    const box = node(tag,null,'path');
    const href = verified[invoker.previousElementSibling.dataset.id]?.docs?.[path];
    box.append(prefix,link(path,href),suffix);
    return box;
  }
  function prose(field,backup) {
    const box = node('p');
    const parts = verified[invoker.previousElementSibling.dataset.id]?.fields?.[field] || [backup];
    for (const part of parts) box.append(Array.isArray(part) ? link(part[0],part[1]) : part);
    return box;
  }
  function section(title) {
    const block = node('section');
    block.append(node('h3',title));
    content.append(block);
    return block;
  }
  function disclosure(label, style) {
    const details = node('details',null,style);
    details.append(node('summary',label));
    return details;
  }
  function entry(ho) {
    const item = disclosure(null,'ho');
    item.dataset.id = ho.id;
    item.dataset.status = ho.status;
    item.firstChild.append(node('span','ho-'+ho.id,'ho-id'), ho.title,
      node('span',ho.status,'ho-status'));
    if (ho.phase) item.append(node('p',ho.phase,'record-meta'));
    if (ho.path) {
      item.append(filePath(ho.path),node('p','Commit range · '+(ho.commit || 'unrecorded'),'record-meta'));
    }
    if (ho.plan) item.append(filePath(ho.plan,'code','K4 · '));
    if (!ho.path && ho.planNote) item.append(node('p','K4 records “'+ho.planNote+'”','record-meta'));
    if (ho.tasks.length) {
      const tasks = node('ul');
      for (const task of ho.tasks) {
        const li = node('li','AT-'+task.n+' · '+task.title);
        li.append(filePath(task.path,'code','',task.inside?' · AT-'+task.n+' section':''));
        tasks.append(li);
      }
      item.append(tasks);
    } else if (ho.status === 'in-progress') {
      item.append(node('p','No numbered agent tasks recorded in this ho.','record-meta'));
    }
    item.open = ho.status === 'in-progress';
    return item;
  }
  function documents(record) {
    const count = Object.values(record.docs).filter(Boolean).length;
    const detail = disclosure('Kamae documents · '+count+' of 5 located','documents');
    detail.open = count < 5;
    const dl = node('dl');
    for (const slot of Object.keys(slotNames)) {
      const path = record.docs[slot];
      dl.append(node('dt',slot+' · '+slotNames[slot]),path ? filePath(path,'dd') : node('dd',record.source_known ? 'Missing' : 'Unverified','path'));
    }
    detail.append(dl);
    return detail;
  }
  function syncLayout() {
    projects.inert = isOpen() && narrow.matches;
  }
  function dismiss() {
    if (!isOpen()) return;
    workspace.classList.remove('chain-visible');
    if (drag && grip.hasPointerCapture(drag.id)) grip.releasePointerCapture(drag.id);
    shell.inert = true;
    shell.setAttribute('aria-hidden','true');
    invoker.setAttribute('aria-expanded','false');
    syncLayout();
    invoker.focus({preventScroll:true});
  }
  function syncEditAction() {
    edit.hidden = !invoker?.previousElementSibling.querySelector('.judge :is(input, select):enabled');
  }
  document.getElementById('project-mode').addEventListener('projectmodechange',syncEditAction);
  function syncClassification() {
    const target = document.getElementById('chain-classification');
    const summary = invoker?.previousElementSibling.querySelector('.classification-summary');
    target.replaceChildren(...(summary ? [summary.cloneNode(true)] : []));
  }
  document.addEventListener('htmx:afterSettle', syncClassification);
  function show(button) {
    if (isOpen() && invoker === button) { dismiss(); return; }
    if (invoker) invoker.setAttribute('aria-expanded','false');
    invoker = button;
    button.setAttribute('aria-expanded','true');
    const shade = button.previousElementSibling;
    const id = shade.dataset.id;
    syncEditAction();
    syncClassification();
    const record = Object.hasOwn(inventory,id) ? inventory[id] : null;
    const feedback = document.getElementById('chain-open-feedback');
    if (feedback) feedback.textContent = '';
    const fields = {};
    for (const heading of shade.querySelectorAll('.body h3')) {
      const values = [];
      for (let p=heading.nextElementSibling; p && p.tagName!=='H3'; p=p.nextElementSibling) {
        if (p.classList.contains('txt')) values.push(p.textContent);
      }
      fields[heading.textContent.trim()] = values.join('\n');
    }
    pane.querySelector('h2').textContent = button.dataset.name;
    const type = shade.querySelector('.line .type');
    pane.querySelector('.pane-meta').textContent = [...(type ? [type.textContent] : []),
      shade.querySelector('.chip').textContent,...Array.from(shade.querySelectorAll('.flag'),f=>f.textContent)].join(' · ');
    content.replaceChildren();
    const next = section('Next');
    const full = fields.Next || 'No Next recorded.';
    const brief = shade.querySelector('.next').textContent.trim();
    if (full.length > 550 && brief && brief !== '—') {
      next.append(prose('brief',brief));
      const more = disclosure('Read the whole NEXT','more');
      more.append(prose('Next',full)); next.append(more);
    } else next.append(prose('Next',full));
    const upcoming = section('Coming up');
    const chain = section('Full chain');
    if (!record) {
      upcoming.append(node('p','Upcoming hos unknown.','record-meta'));
      chain.append(node('p','No chain inventory is available for this project.'));
    } else {
      const hos = record.hos;
      const queue = hos.filter(h=>['draft','ready','planned'].includes(h.status));
      const roadmap = record.docs.K4;
      if (!record.roadmap_known) {
        upcoming.append(node('p',roadmap
          ? 'The ho overview (K4) lists no structured roadmap; the ho documents may name upcoming work.'
          : (record.source_known ? 'No ho overview (K4) found.' : 'The ho overview (K4) could not be read.'),'record-meta'));
      }
      if (roadmap) upcoming.append(filePath(roadmap));
      if (!queue.length && (record.source_known || record.roadmap_known)) upcoming.append(node('p','No upcoming hos recorded.'));
      for (const ho of queue.slice(0,3)) upcoming.append(entry(ho));
      if (queue.length > 3) {
        const more = disclosure('Show '+(queue.length-3)+' more upcoming hos','more');
        for (const ho of queue.slice(3)) more.append(entry(ho));
        upcoming.append(more);
      }
      chain.append(documents(record));
      for (const issue of record.issues || []) chain.append(node('p',issue,'record-meta'));
      if (!hos.length) chain.append(node('p', record.source_known ? 'No ho documents found.' : 'The process folder could not be read.'));
      else {
        const closed = hos.filter(h=>h.path && ['closed','done','complete'].includes(h.status)).at(-1);
        const open = hos.filter(h=>h.status==='in-progress').map(h=>'ho-'+h.id);
        chain.append(node('p',hos.length+' slots · last closed '+(closed?'ho-'+closed.id:'unrecorded')+
          ' · '+(open.length?'open '+open.join(', '):'none marked in-progress'),'record-meta'));
        for (const ho of hos) chain.append(entry(ho));
      }
    }
    const state = section('Last and holdup');
    for (const label of ['Last','Holdup']) {
      state.append(node('h4',label),prose(label,fields[label] || 'Unreported.'));
    }
    state.append(node('p',shade.querySelector('.body .meta')?.textContent,'record-meta'));
    shell.inert = false;
    shell.removeAttribute('aria-hidden');
    workspace.classList.add('chain-visible');
    syncLayout();
    content.scrollTop = 0;
    close.focus({preventScroll:true});
  }
  const list = document.getElementById('list');
  let nativeDisclosure = false;
  list.addEventListener('toggle', event => {
    if (event.target.matches('details.shade')) {
      event.target.parentElement.querySelector('.inline-disclosure')
        .setAttribute('aria-expanded',String(event.target.open));
    }
  },true);
  // Intercept before the native summary and the status page's open-set listener.
  list.addEventListener('click',event => {
    const summary = event.target.closest('.shade > summary');
    if (!summary || !isOpen() || nativeDisclosure) return;
    event.preventDefault();
    event.stopPropagation();
    const stone = summary.parentElement.nextElementSibling;
    if (stone !== invoker) show(stone);
  },true);
  list.addEventListener('click', event => {
    const arrow = event.target.closest('.inline-disclosure');
    if (arrow) {
      nativeDisclosure = true;
      try { arrow.parentElement.querySelector('.shade > summary').click(); }
      finally { nativeDisclosure = false; }
      return;
    }
    const button = event.target.closest('.chain-button');
    if (button) show(button);
  });
  edit?.addEventListener('click', () => {
    const shade = invoker.previousElementSibling;
    dismiss();
    if (!shade.open) shade.querySelector('summary').click();
    const control = shade.querySelector('.judge :is(input, select):enabled');
    if (control) {
      control.focus({preventScroll:true});
      shade.scrollIntoView({block:'start'});
    }
  });
  close.addEventListener('click',dismiss);
  document.addEventListener('keydown',event=>{
    if (!isOpen()) return;
    if (event.key==='Escape') {
      event.preventDefault(); event.stopImmediatePropagation(); dismiss();
    } else if (projects.inert && event.key==='/') {
      event.stopImmediatePropagation();
    }
  }, true);
  document.getElementById('q').addEventListener('input',()=>{
    if (isOpen() && invoker.previousElementSibling.hidden) {
      dismiss(); document.getElementById('q').focus({preventScroll:true});
    }
  });
  narrow.addEventListener('change',syncLayout);
})();
