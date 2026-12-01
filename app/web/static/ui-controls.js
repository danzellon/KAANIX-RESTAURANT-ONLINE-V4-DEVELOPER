(function(){
  'use strict';
  function normalize(value){return String(value||'').toLocaleLowerCase().replace(/\s+/g,' ').trim()}
  function enhanceSelect(select){
    if(select.dataset.searchReady||select.multiple||select.size>1)return;
    select.dataset.searchReady='1';
    var wrap=document.createElement('span'),search=document.createElement('input'),status=document.createElement('small');
    wrap.className='searchable-select';search.type='search';search.className='select-search';search.autocomplete='off';
    search.placeholder=select.dataset.searchPlaceholder||'Search options';search.setAttribute('aria-label',search.placeholder);
    status.className='select-search-status';status.setAttribute('aria-live','polite');
    select.parentNode.insertBefore(wrap,select);wrap.append(search,select,status);
    var options=Array.from(select.options);
    function filter(){
      var query=normalize(search.value),visible=0;
      options.forEach(function(option){var show=!query||normalize(option.textContent+' '+(option.dataset.search||'')).includes(query);option.hidden=!show;if(show)visible++});
      status.textContent=query?(visible?visible+' option'+(visible===1?'':'s'):'No matching options'):'';
    }
    search.addEventListener('input',filter);
    search.addEventListener('keydown',function(event){if(event.key==='ArrowDown'){event.preventDefault();select.focus()}else if(event.key==='Escape'&&search.value){event.stopPropagation();search.value='';filter()}});
  }
  function eligible(select){
    if(select.dataset.searchable==='false')return false;
    if(select.matches('[data-searchable]'))return true;
    var key=(select.name||select.id||'').toLowerCase();
    if(select.closest('.filter-bar,.analytics-filters'))return false;
    return select.options.length>=8&&/(customer|waiter|product|item|category|table|floor|vendor|warehouse|payment|user|role|recipe)/.test(key);
  }
  function scan(root){(root.matches&&root.matches('select')?[root]:Array.from(root.querySelectorAll?root.querySelectorAll('select'):[])).forEach(function(select){if(eligible(select))enhanceSelect(select)})}
  scan(document);
  function enhancePassword(input){
    if(input.dataset.visibilityReady)return;input.dataset.visibilityReady='1';
    var wrap=document.createElement('span'),button=document.createElement('button');wrap.className='password-field';input.parentNode.insertBefore(wrap,input);wrap.appendChild(input);
    button.type='button';button.className='password-toggle';var eye='<svg class="i" aria-hidden="true" focusable="false"><use href="#i-eye"></use></svg>',eyeOff='<svg class="i" aria-hidden="true" focusable="false"><use href="#i-eye-off"></use></svg>';button.innerHTML=document.getElementById('i-eye')?eye:'◉';button.setAttribute('aria-label','Show password');button.setAttribute('aria-pressed','false');
    button.addEventListener('click',function(){var show=input.type==='password';input.type=show?'text':'password';button.setAttribute('aria-label',show?'Hide password':'Show password');button.setAttribute('aria-pressed',String(show));if(document.getElementById('i-eye'))button.innerHTML=show?eyeOff:eye;input.focus()});wrap.appendChild(button);
  }
  function scanPasswords(root){(root.matches&&root.matches('input[type="password"]')?[root]:Array.from(root.querySelectorAll?root.querySelectorAll('input[type="password"]'):[])).forEach(enhancePassword)}
  scanPasswords(document);
  document.querySelectorAll('.dialog-form .panel-head>button,.offline-dialog .panel-head>button').forEach(function(button){
    if(button.textContent.trim()!=='×'||!document.getElementById('i-x'))return;
    button.classList.add('dialog-close');if(!button.getAttribute('aria-label'))button.setAttribute('aria-label','Close');
    button.innerHTML='<svg class="i" aria-hidden="true" focusable="false"><use href="#i-x"></use></svg>';
  });

  var opener=null,nativeShow=window.HTMLDialogElement&&HTMLDialogElement.prototype.showModal;
  if(nativeShow&&!HTMLDialogElement.prototype.kaanixCoordinated){
    HTMLDialogElement.prototype.showModal=function(){
      document.querySelectorAll('dialog[open]').forEach(function(dialog){if(dialog!==this)dialog.close()},this);
      document.querySelectorAll('.offline-modal.open').forEach(function(modal){modal.classList.remove('open')});
      opener=document.activeElement;nativeShow.call(this);
      var dialog=this;setTimeout(function(){if(!dialog.open||dialog.contains(document.activeElement))return;var target=dialog.querySelector('[autofocus]')||dialog.querySelector('input:not([type="hidden"]),select,textarea')||dialog.querySelector('button');if(target)target.focus()},0);
    };
    HTMLDialogElement.prototype.kaanixCoordinated=true;
  }
  document.addEventListener('click',function(event){
    var close=event.target.closest('[data-close-dialog]');
    if(close){event.preventDefault();var dialog=document.getElementById(close.dataset.closeDialog)||close.closest('dialog');if(dialog&&dialog.open)dialog.close();return}
    var dialog=event.target.closest('dialog[open]');if(dialog&&event.target===dialog)dialog.close();
    var modal=event.target.closest('.offline-modal.open');if(modal&&event.target===modal){modal.classList.remove('open');if(opener&&document.contains(opener))opener.focus()}
  });
  document.addEventListener('close',function(){if(opener&&document.contains(opener)){opener.focus();opener=null}},true);
  document.addEventListener('keydown',function(event){
    if(event.key!=='Escape')return;
    var modal=document.querySelector('.offline-modal.open');
    if(modal){event.preventDefault();modal.classList.remove('open');if(opener&&document.contains(opener))opener.focus()}
  });
  new MutationObserver(function(records){records.forEach(function(record){
    if(record.type==='childList')record.addedNodes.forEach(function(node){if(node.nodeType===1){scan(node);scanPasswords(node)}});
    if(record.type!=='attributes'||!record.target.classList.contains('offline-modal'))return;
    var modal=record.target;if(!modal.classList.contains('open')){if(opener&&document.contains(opener))opener.focus();return}
    document.querySelectorAll('dialog[open]').forEach(function(dialog){dialog.close()});document.querySelectorAll('.offline-modal.open').forEach(function(other){if(other!==modal)other.classList.remove('open')});opener=document.activeElement;var target=modal.querySelector('input,select,textarea')||modal.querySelector('button');if(target)setTimeout(function(){if(modal.classList.contains('open')&&!modal.contains(document.activeElement))target.focus()},0);
  })}).observe(document.body,{attributes:true,childList:true,subtree:true,attributeFilter:['class']});
})();

/* Popup forms: [data-popup-open] opens a popup; form[data-popup-form] saves without leaving the page.
   The server replies with {url} to open next, or {error} to show inside the popup. */
(function(){
  'use strict';
  var saving=false;
  function problem(response,result){
    if(result.error)return result.error;
    if(response.type==='opaqueredirect'||response.status===400)return 'Your session has expired or is locked. Refresh the page and sign in again.';
    if(response.status===403)return 'You do not have permission to do this.';
    if(response.status===404)return 'A selected record is no longer available. Choose it again.';
    if(response.status===413)return 'This file is too large to upload.';
    return 'Could not save. Check your entries and try again.';
  }
  document.addEventListener('click',function(event){
    var opener=event.target.closest('[data-popup-open]');
    if(!opener)return;
    // Ctrl/Cmd/Shift + click still opens the full page
    if(event.ctrlKey||event.metaKey||event.shiftKey)return;
    var dialog=document.getElementById(opener.dataset.popupOpen);
    if(!dialog||!dialog.showModal)return;
    event.preventDefault();
    if(!dialog.open)dialog.showModal();
    var field=dialog.querySelector('form :is(input:not([type="hidden"]),select,textarea)');if(field)field.focus();
  });
  document.addEventListener('submit',function(event){
    var form=event.target;
    if(event.defaultPrevented||!form.matches('form[data-popup-form]'))return;
    event.preventDefault();
    if(saving)return;
    var dialog=form.closest('dialog'),error=form.querySelector('[data-popup-error]'),save=form.querySelector('[type="submit"]');
    function fail(message){
      saving=false;save.disabled=false;form.removeAttribute('aria-busy');error.textContent=message;
      // If the popup was closed while saving, bring it back with the problem
      if(!dialog.open)dialog.showModal();
    }
    saving=true;save.disabled=true;form.setAttribute('aria-busy','true');error.textContent='';
    fetch(form.action,{method:'POST',body:new FormData(form),headers:{Accept:'application/json'},redirect:'manual',credentials:'same-origin'}).then(function(response){
      return response.json().catch(function(){return {}}).then(function(result){
        if(response.ok&&result.url)location.assign(result.url);else fail(problem(response,result));
      });
    }).catch(function(){fail('Could not reach the server. Check whether it was saved before trying again.')});
  });
  // The Back button can restore this page as it was while saving
  addEventListener('pageshow',function(event){if(event.persisted&&saving)location.reload()});
})();

/* Live filters: list/report filter forms refresh their results while the user types or changes a field. */
(function(){
  'use strict';
  var FORM_SELECTOR='form.filter-bar,form.analytics-filters';
  var main=document.querySelector('main.content');
  if(!main||!window.fetch||!window.DOMParser)return;
  function svgIcon(name,cls){return '<svg class="i '+(cls||'')+'" aria-hidden="true" focusable="false"><use href="#i-'+name+'"></use></svg>'}
  function formIndex(form){return Array.prototype.indexOf.call(main.querySelectorAll(FORM_SELECTOR),form)}
  function buildUrl(form){
    var params=new URLSearchParams();
    new FormData(form).forEach(function(value,key){if(key!=='page'&&typeof value==='string')params.append(key,value)});
    var action=form.getAttribute('action')||location.pathname,query=params.toString();
    return action+(query?'?'+query:'');
  }
  // Replace everything in <main> except the filter form (and its ancestors), so focus and caret stay put.
  // Popups marked data-keep also stay, so an open popup or unsaved entries are never lost.
  function isKept(node){return node.nodeType===1&&node.matches('dialog[data-keep]')}
  function swapAround(keep,keepNext){
    var node=keep,nextNode=keepNext;
    while(node!==main){
      var parent=node.parentNode,nextParent=nextNode.parentNode;
      if(!parent||!nextParent)throw new Error('structure changed');
      Array.prototype.slice.call(parent.childNodes).forEach(function(child){if(child!==node&&!isKept(child))parent.removeChild(child)});
      var before=true;
      Array.prototype.slice.call(nextParent.childNodes).forEach(function(child){
        if(child===nextNode){before=false;return}
        if(isKept(child)&&document.getElementById(child.id))return;
        var copy=document.importNode(child,true);
        if(before)parent.insertBefore(copy,node);else parent.appendChild(copy);
      });
      node=parent;nextNode=nextParent;
    }
  }
  function rerunPageScripts(doc){
    var current=document.getElementById('page-scripts'),next=doc.getElementById('page-scripts');
    if(!current||!next)return;
    next.querySelectorAll('script:not([src])').forEach(function(old){
      var script=document.createElement('script');script.textContent=old.textContent;current.appendChild(script);
    });
  }
  function setup(form){
    if(form.dataset.liveReady||(form.getAttribute('method')||'get').toLowerCase()!=='get'||form.closest('dialog'))return;
    form.dataset.liveReady='1';form.classList.add('is-live');form.setAttribute('autocomplete','off');
    var query=form.querySelector('input[name="q"]');
    if(query&&!query.closest('.search-field')){
      var wrap=document.createElement('span');wrap.className='search-field';
      query.parentNode.insertBefore(wrap,query);wrap.appendChild(query);
      wrap.insertAdjacentHTML('afterbegin',svgIcon('search','search-icon'));
      wrap.insertAdjacentHTML('beforeend',svgIcon('loader-circle','search-spinner'));
      if(query.type==='text'||!query.getAttribute('type'))query.type='search';
    }
    form.querySelectorAll('button:not([type="button"]):not([name])').forEach(function(button){button.classList.add('live-submit')});
    form.querySelectorAll('a[href]').forEach(function(link){
      if(link.textContent.trim().toLowerCase()!=='clear')return;
      link.classList.add('filter-clear');link.innerHTML=svgIcon('rotate-ccw')+'<span>'+link.textContent.trim()+'</span>';
    });
    if(!form.querySelector('.live-status')){var status=document.createElement('span');status.className='live-status';status.setAttribute('aria-live','polite');form.appendChild(status)}
    var timer=null,controller=null,lastUrl=buildUrl(form);
    function run(explicitUrl,replaceForm){
      clearTimeout(timer);
      var fromField=form.querySelector('input[name="from"]'),toField=form.querySelector('input[name="to"]');
      if(!explicitUrl&&fromField&&toField&&fromField.value&&toField.value&&fromField.value>toField.value){var warn=form.querySelector('.live-status');if(warn)warn.textContent='“From” date is after “To” date';return}
      var url=explicitUrl||buildUrl(form);
      if(!explicitUrl&&url===lastUrl)return;
      lastUrl=url;
      if(controller)controller.abort();
      controller=window.AbortController?new AbortController():null;
      var index=formIndex(form);
      form.classList.add('is-loading');main.classList.add('is-refreshing');
      fetch(url,{credentials:'same-origin',headers:{'X-Requested-With':'fetch'},signal:controller?controller.signal:undefined})
        .then(function(response){
          var target=new URL(url,location.href);
          if(response.status===400||response.status===422){var bad=new Error('invalid');bad.name='InvalidFilter';throw bad}
          if(!response.ok||new URL(response.url).pathname!==target.pathname)throw new Error('navigate');
          return response.text();
        })
        .then(function(html){
          var doc=new DOMParser().parseFromString(html,'text/html'),nextMain=doc.querySelector('main.content');
          var nextForm=nextMain&&nextMain.querySelectorAll(FORM_SELECTOR)[index];
          if(!nextForm)throw new Error('navigate');
          swapAround(form,nextForm);
          if(doc.title)document.title=doc.title;
          history.replaceState(history.state,'',url);
          rerunPageScripts(doc);
          if(replaceForm){var fresh=document.importNode(nextForm,true);form.replaceWith(fresh);setup(fresh);return}
          var rows=Array.prototype.filter.call(main.querySelectorAll('tbody tr'),function(row){return !row.querySelector('.empty')}).length,label=form.querySelector('.live-status');
          if(label)label.textContent=main.querySelector('tbody')?rows+' result'+(rows===1?'':'s')+' shown':'Updated';
        })
        .catch(function(error){if(error&&error.name==='AbortError')return;if(error&&error.name==='InvalidFilter'){var label=form.querySelector('.live-status');if(label)label.textContent='Please check the filter values';return}location.href=url})
        .then(function(){form.classList.remove('is-loading');main.classList.remove('is-refreshing')});
    }
    function isTextField(el){return el.matches('input')&&!el.matches('.select-search,[type="date"],[type="checkbox"],[type="radio"],[type="number"],[type="hidden"]')}
    form.addEventListener('input',function(event){
      if(!isTextField(event.target))return;
      clearTimeout(timer);timer=setTimeout(run,350);
    });
    form.addEventListener('change',function(event){
      if(event.target.matches('.select-search')||isTextField(event.target))return;
      run();
    });
    form.addEventListener('submit',function(event){event.preventDefault();run()});
    form.addEventListener('click',function(event){
      var link=event.target.closest('a.filter-clear');if(!link)return;
      event.preventDefault();
      form.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"])').forEach(function(input){input.value=''});
      form.querySelectorAll('select').forEach(function(select){select.selectedIndex=0;select.querySelectorAll('option').forEach(function(option){option.hidden=false})});
      lastUrl=null;run(link.href,true);
    });
  }
  main.querySelectorAll(FORM_SELECTOR).forEach(setup);
})();

/* Period filters: keep the From/To date fields in step with the selected period (Today, Yesterday, …). */
(function(){
  'use strict';
  function iso(d){return d.toISOString().slice(0,10)}
  function range(kind,todayText){
    var p=todayText.split('-').map(Number),t=new Date(Date.UTC(p[0],p[1]-1,p[2])),day=864e5,start=t,end=t;
    if(kind==='yesterday'){start=end=new Date(t-day)}
    else if(kind==='last7'){start=new Date(t-6*day)}
    else if(kind==='week'){start=new Date(t-((t.getUTCDay()+6)%7)*day)}
    else if(kind==='month'){start=new Date(Date.UTC(p[0],p[1]-1,1))}
    else if(kind==='last_month'){end=new Date(Date.UTC(p[0],p[1]-1,1)-day);start=new Date(Date.UTC(end.getUTCFullYear(),end.getUTCMonth(),1))}
    else if(kind==='year'){start=new Date(Date.UTC(p[0],0,1))}
    else if(kind!=='today')return null;
    return [iso(start),iso(end)];
  }
  document.querySelectorAll('form[data-today]').forEach(function(form){
    var period=form.querySelector('select[name="period"]'),from=form.querySelector('input[name="from"]'),to=form.querySelector('input[name="to"]');
    if(!period||!from||!to)return;
    period.addEventListener('change',function(){var r=range(period.value,form.dataset.today);if(r){from.value=r[0];to.value=r[1]}});
    [from,to].forEach(function(input){input.addEventListener('change',function(){
      if(!from.value||!to.value)return;
      var r=range(period.value,form.dataset.today);
      if(!r||r[0]!==from.value||r[1]!==to.value)period.value='custom';
    })});
  });
})();
