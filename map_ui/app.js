(async function(){
  'use strict';
  const $=id=>document.getElementById(id),G=ShapeGeometry;
  const state={points:Array.from({length:10},(_,i)=>{const a=(90+i*36)*Math.PI/180,r=i%2?.42:1;return [Math.cos(a)*r,Math.sin(a)*r];}),center:[-.1276,51.5072],size_m:2000,rotation_deg:0,mode:'walking',tolerance_m:100,provenance:null,result:null,config:null};
  let map,outline,centerMarker,resizeMarker,routeLayer,drag=null,ignoreClick=0,generation=0,searchVersion=0,figureVersion=0;
  const displayLongitude=lon=>state.center[0]+(((lon-state.center[0]+180)%360+360)%360-180);
  function message(text,error=false){$('status').textContent=text;if(error){$('toast').textContent=text;$('toast').hidden=false;}else $('toast').hidden=true;}
  function payload(){return {points:state.points,center:state.center,size_m:state.size_m,rotation_deg:state.rotation_deg,mode:state.mode,tolerance_m:state.tolerance_m,provenance:state.provenance};}
  function clearResult(){
    state.result=null;if(routeLayer){map.removeLayer(routeLayer);routeLayer=null;}
    $('route-card').hidden=true;$('empty-card').hidden=false;
  }
  const routes=new RouteState(result=>{
    state.result=result;
    routeLayer=L.polyline(result.route.coordinates.map(([lon,lat])=>[lat,displayLongitude(lon)]),{color:'#237052',weight:5,opacity:.9,smoothFactor:0}).addTo(map);
    outline.bringToFront();$('route-card').hidden=false;$('empty-card').hidden=true;
    $('route-card').classList.toggle('poor',result.fit.poor_fit);
    $('fit-label').textContent=result.fit.poor_fit?'Needs a better placement':'Route ready';
    $('cache-label').textContent=result.cached?'Cached route':`${result.attempts} routing ${result.attempts===1?'pass':'passes'}`;
    $('distance').textContent=(result.distance_m/1000).toFixed(2)+' km';
    const minutes=Math.max(1,Math.round(result.duration_s/60));$('duration').textContent=minutes>=60?`${Math.floor(minutes/60)}h ${minutes%60}m`:`${minutes} min`;
    $('deviation').textContent=Math.round(result.fit.deviation_p95_m)+' m';$('ratio').textContent=result.fit.length_ratio.toFixed(2)+'×';
    $('fit-note').textContent=result.fit.poor_fit?'Streets distort this figure. Try moving, rotating, or resizing it.':'Compare both outlines before exporting. Detours and repeated paths may occur.';
    message(result.refinement_warning?`Route ready; refinement failed: ${result.refinement_warning}`:'Route updated. '+result.attribution);
  },error=>message(error,true),()=>message('Finding paths along your figure…'));
  function changed(schedule=true){
    routes.invalidate();clearResult();draw();
    if(!state.config?.routing_ready){message('Figure ready. Add a routing API key to fit it to streets.');return;}
    if(schedule){message('Placement updated. Calculating route shortly…');routes.schedule(payload());}
  }
  function setSize(value,schedule=true){state.size_m=Math.min(20000,Math.max(100,Number(value)||100));$('size').value=Math.round(state.size_m);$('size-slider').value=state.size_m;changed(schedule);}
  function startDrag(event,kind){
    if(event.button!==0)return;
    event.preventDefault();event.stopPropagation();
    const p=map.mouseEventToLatLng(event);
    drag={kind,start:[p.lng,p.lat],center:[...state.center],size:state.size_m,
      radius:Math.hypot(...G.project(p.lng,p.lat,state.center))};
    map.dragging.disable();map.doubleClickZoom.disable();routes.invalidate();clearResult();
  }
  function bindDrag(element,kind){if(element){element.style.cursor=kind==='resize'?'nwse-resize':'move';element.style.touchAction='none';element.addEventListener('pointerdown',e=>startDrag(e,kind));}}
  function draw(){
    if(!map)return;
    const local=G.localPoints(state.points,state.size_m,state.rotation_deg),geo=local.map(p=>G.unproject(...p,state.center));
    const latlng=geo.map(([lon,lat])=>[lat,displayLongitude(lon)]);
    if(!outline){
      outline=L.polygon(latlng,{color:'#d77b35',weight:2.5,dashArray:'7 6',fillColor:'#dfaa63',fillOpacity:.08,smoothFactor:0}).addTo(map);
      bindDrag(outline.getElement(),'move');
      centerMarker=L.marker([state.center[1],state.center[0]],{icon:L.divIcon({className:'figure-center',iconSize:[13,13]}),keyboard:false}).addTo(map);
      bindDrag(centerMarker.getElement(),'move');
      resizeMarker=L.marker(latlng[0],{icon:L.divIcon({className:'resize-handle',iconSize:[13,13],iconAnchor:[6,6]}),keyboard:false}).addTo(map);
      bindDrag(resizeMarker.getElement(),'resize');
      centerMarker.bindTooltip('Drag to move figure');resizeMarker.bindTooltip('Drag to resize figure');
    }else outline.setLatLngs(latlng);
    centerMarker.setLatLng([state.center[1],state.center[0]]);
    let farthest=0;for(let i=1;i<local.length;i++)if(Math.hypot(...local[i])>Math.hypot(...local[farthest]))farthest=i;
    resizeMarker.setLatLng(latlng[farthest]);
    $('center-label').textContent=`${state.center[1].toFixed(4)}°, ${state.center[0].toFixed(4)}°`;
  }
  window.addEventListener('pointermove',event=>{
    if(!drag)return;
    const p=map.mouseEventToLatLng(event);
    if(drag.kind==='move'){
      state.center=[((drag.center[0]+p.lng-drag.start[0]+180)%360+360)%360-180,Math.max(-85,Math.min(85,drag.center[1]+p.lat-drag.start[1]))];draw();
    }else{const radius=Math.hypot(...G.project(p.lng,p.lat,state.center));setSize(drag.size*radius/Math.max(1,drag.radius),false);}
  });
  function finishDrag(){if(!drag)return;drag=null;map.dragging.enable();map.doubleClickZoom.enable();ignoreClick=Date.now()+250;changed();}
  window.addEventListener('pointerup',finishDrag);window.addEventListener('pointercancel',finishDrag);
  async function loadFigure(input,label,version=++figureVersion){
    const points=G.validatePoints(input),provenance=!Array.isArray(input)?input.provenance??null:null;
    const response=await fetch('/validate-figure',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({points,provenance})});
    const data=await response.json();if(version!==figureVersion)return;
    if(!response.ok)throw Error(data.detail||'Invalid outline.');
    state.points=data.points;state.provenance=data.provenance;
    $('figure-label').textContent=label;$('point-count').textContent=state.points.length.toLocaleString()+' points';
    const p=state.provenance,s=p&&typeof p.source==='object'?p.source:p;
    const credit=p?[s?.author,typeof p.source==='string'?p.source:'',s?.license||p.license].filter(Boolean).join(' · '):'';
    $('source-credit').replaceChildren(document.createTextNode([p?.correction ? `Using ${p.correction} for “${p.requested_description}”.` : '', credit || (p?.method === 'generated_image_outer_contour' ? 'Generated silhouette.' : '')].filter(Boolean).join(' ')));
    if(s?.url&&/^https?:\/\//i.test(s.url)){const a=document.createElement('a');a.href=s.url;a.textContent=' Source';a.target='_blank';a.rel='noopener noreferrer';$('source-credit').append(a);}
    changed();
  }
  function tabs(importing){$('import-panel').hidden=!importing;$('generate-form').hidden=importing;$('tab-import').setAttribute('aria-selected',String(importing));$('tab-generate').setAttribute('aria-selected',String(!importing));}
  $('tab-import').onclick=()=>tabs(true);$('tab-generate').onclick=()=>tabs(false);
  $('import-json').onclick=async()=>{try{await loadFigure(JSON.parse($('coordinates').value),'Imported figure');}catch(e){message(e.message,true);}};
  $('file').onchange=async e=>{const file=e.target.files[0];if(!file)return;try{if(file.size>2_000_000)throw Error('JSON file must be smaller than 2 MB.');const text=await file.text();await loadFigure(JSON.parse(text),file.name);$('coordinates').value=text;tabs(true);}catch(err){message(err.message,true);}e.target.value='';};
  $('generate-form').onsubmit=async e=>{
    e.preventDefault();const version=++generation,intent=++figureVersion,label=$('prompt').value;$('generate').disabled=true;message('Generating figure with your local model…');
    try{const r=await fetch('/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:label,points:128})});const data=await r.json();if(version!==generation||intent!==figureVersion)return;if(!r.ok)throw Error(data.detail||'Generation failed.');await loadFigure(data,label,intent);}
    catch(err){if(version===generation&&intent===figureVersion)message(err.message,true);}finally{if(version===generation)$('generate').disabled=false;}
  };
  $('search-form').onsubmit=async e=>{
    e.preventDefault();const version=++searchVersion;$('search').disabled=true;message('Looking up this place…');
    try{const r=await fetch('/search?q='+encodeURIComponent($('location').value));const data=await r.json();if(version!==searchVersion)return;if(!r.ok)throw Error(data.detail||'Location search failed.');$('search-results').replaceChildren();
      for(const place of data.results){const b=document.createElement('button');b.textContent=place.label;b.onclick=()=>{state.center=place.center;map.setView([place.center[1],place.center[0]],14);$('search-results').replaceChildren();changed();};$('search-results').append(b);}
      message(data.results.length?'Select a result to place your figure.':'No matching locations.');
    }catch(err){if(version===searchVersion)message(err.message,true);}finally{$('search').disabled=false;}
  };
  $('size').oninput=()=>{if($('size').validity.valid)setSize($('size').value,false);};$('size').onchange=()=>setSize($('size').value);
  $('size-slider').oninput=()=>setSize($('size-slider').value,false);$('size-slider').onchange=()=>changed();
  $('rotation').oninput=()=>{state.rotation_deg=Number($('rotation').value);$('rotation-label').textContent=state.rotation_deg+'°';changed(false);};$('rotation').onchange=()=>changed();
  for(const mode of ['walking','bicycle'])$(mode).onclick=()=>{state.mode=mode;for(const m of ['walking','bicycle']){$(m).classList.toggle('selected',m===mode);$(m).setAttribute('aria-pressed',String(m===mode));}changed();};
  $('tolerance').onchange=()=>{state.tolerance_m=Number($('tolerance').value);changed();};
  $('center-view').onclick=()=>map.fitBounds(outline.getBounds(),{padding:[70,70]});
  $('retry').onclick=()=>changed();
  function download(text,name,type){const url=URL.createObjectURL(new Blob([text],{type})),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  $('export-gpx').onclick=()=>{if(state.result)download(ShapeExports.gpx(state.result),'figure-route.gpx','application/gpx+xml');};
  $('export-geojson').onclick=()=>{if(state.result)download(JSON.stringify(ShapeExports.geojson(state.result),null,2),'figure-route.geojson','application/geo+json');};
  try{
    const r=await fetch('/config');if(!r.ok)throw Error('Map server configuration is unavailable.');state.config=await r.json();
    state.center=state.config.default_center;state.size_m=state.config.default_size_m;
    map=L.map('map',{zoomControl:true,worldCopyJump:true}).setView([state.center[1],state.center[0]],14);
    L.tileLayer(state.config.tile_url,{attribution:state.config.tile_attribution,maxZoom:19}).addTo(map);
    L.control.scale({imperial:false,position:'bottomright'}).addTo(map);
    map.on('click',e=>{if(drag||Date.now()<ignoreClick)return;state.center=[((e.latlng.lng+180)%360+360)%360-180,Math.max(-85,Math.min(85,e.latlng.lat))];changed();});
    $('setup').hidden=state.config.routing_ready;$('retry').disabled=!state.config.routing_ready;
    draw();changed(false);
    if(state.config.routing_ready)message('Choose a place or move the example figure to calculate a route.');
    // A narrow inspection hook makes deterministic browser tests possible without test-only endpoints.
    window.shaperMap={map,state,loadFigure,payload};
  }catch(e){message('Could not initialize map: '+e.message,true);}
})();
