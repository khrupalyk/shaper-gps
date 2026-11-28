(function(root){
  const escape=s=>String(s??'').replace(/[<>&"']/g,c=>({'<':'&lt;','>':'&gt;','&':'&amp;','"':'&quot;',"'":'&apos;'}[c]));
  function geojson(result){return {type:'FeatureCollection',features:[
    {type:'Feature',geometry:result.ideal,properties:{kind:'intended',provenance:result.provenance}},
    {type:'Feature',geometry:result.route,properties:{kind:'route',mode:result.mode,distance_m:result.distance_m,duration_s:result.duration_s,fit:result.fit,attribution:result.attribution,provenance:result.provenance}}
  ]};}
  function gpx(result){
    const credit=[result.attribution,result.provenance?JSON.stringify(result.provenance):''].filter(Boolean).join(' | ');
    return `<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="Shaper Routes" xmlns="http://www.topografix.com/GPX/1/1"><metadata><name>Figure route</name><desc>${escape(credit)}</desc></metadata><trk><name>${escape(result.mode)} figure route</name><type>${escape(result.mode==='bicycle'?'cycling':'walking')}</type><trkseg>${result.route.coordinates.map(([lon,lat])=>`<trkpt lat="${lat}" lon="${lon}"/>`).join('')}</trkseg></trk></gpx>`;
  }
  root.ShapeExports={geojson,gpx};
})(globalThis);
