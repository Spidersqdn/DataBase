// ENR 5.1 source-review candidates. No guessed arcs, exclusions, coastlines or activity.
const ID=/^\s*((?:WM|WB|WS)[PRD]\s*\d+[A-Z]?(?:\/\d+)?)\b/i;
export function cleanAip(text) {
  return String(text).replace(/T[A-Z0-9_]+;[^\s;<>]+;\d+\b/g,' ')
    .replace(/\u00a0/g,' ').replace(/\s+/g,' ').trim();
}
function decimal(dms) {
  const m=/^(\d{2,3})(\d{2})(\d{2}(?:\.\d+)?)([NSEW])$/.exec(dms);
  if(!m)throw Error('invalid coordinate');
  const [,d,mm,ss,h]=m;
  const lat=/[NS]/.test(h), max=lat?90:180;
  if(d.length!==(lat?2:3)||+d>max||+mm>=60||+ss>=60||(+d===max&&(+mm||+ss)))throw Error('invalid coordinate');
  return Number(((+d + +mm/60 + +ss/3600)*(/[SW]/.test(h)?-1:1)).toFixed(8));
}
const pairPattern=/\b(\d{6}(?:\.\d+)?[NS])\s*[,;]?\s*(\d{7}(?:\.\d+)?[EW])\b/g;
const same=(a,b)=>a[0]===b[0]&&a[1]===b[1];
export function parseArea(lateral,vertical,source) {
  const text=cleanAip(lateral), match=ID.exec(text);
  if(!match)return null;
  const id=match[1].replace(/\s/g,'').toUpperCase(), type=id[2];
  const description=text.slice(match[0].length).trim();
  const coords=[...description.matchAll(pairPattern)].map(m=>[m[1],m[2]]);
  const record={id,type,source,reviewRequired:true,verticalLimitCandidate:cleanAip(vertical||'')||null};
  if(coords.length)record.coordinatePairsDms=coords;
  const unresolved=reason=>({...record,geometryStatus:'manual-review',reason});
  const candidate=(geometry,reason)=>({...record,geometryStatus:'candidate',geometry,reason});
  if(id.includes('/'))return unresolved('Compound identifier; reconcile source record');
  if(/\b(?:arc|coast(?:line)?|boundary|bdry|border|railway|road|racetrack|excluding|exclusion|except|corridor|along|general area|dme|rdl|shore)\b/i.test(description))
    return unresolved('Geometry refers to an arc, external boundary, exclusion or another feature');
  const allCoordinateTokens=description.match(/\b(?:\d{6}(\.\d+)?[NS]|\d{7}(\.\d+)?[EW])\b/g)||[];
  if(allCoordinateTokens.length!==coords.length*2)return unresolved('Unpaired or separately stated coordinates');
  let points;
  try{points=coords.map(pair=>pair.map(decimal));}catch{return unresolved('Invalid coordinate format');}
  if(points.some(([lat,lon])=>lat<0||lat>10||lon<95||lon>123))
    return unresolved('Coordinate outside regional review envelope');
  if(points.length===1&&/\bradius\b|\bcircle\b/i.test(description)){
    const radii=[...description.matchAll(/(\d+(?:\.\d+)?)\s*(NM|KM|FT|M)\b/gi)];
    if(radii.length!==1)return unresolved('Radius not singular; check units');
    const [,size,unit]=radii[0];
    const scale={NM:1,KM:1000/1852,M:1/1852,FT:0.3048/1852}[unit.toUpperCase()];
    if(+size<=0)return unresolved('Nonpositive radius');
    return candidate({shape:'circle',lat:points[0][0],lng:points[0][1],radiusNM:+(Number(size)*scale).toFixed(8)},
      'One explicit center and radius; review limits, activity and source');
  }
  if(points.length>=3){
    const closed=same(points[0],points[points.length-1]);
    const explicitStart=/\b(?:to|back to|and back to)\s+(?:the\s+)?start(?:ing point)?\b/i.test(description);
    if(explicitStart&&!closed&&/\bstart\s+\d{6}/i.test(description))return unresolved('Named closing coordinate differs from start');
    if(!closed&&!explicitStart&&!/\b(?:area bounded by|area within|straight line)\b/i.test(description))
      return unresolved('No unambiguous closure stated');
    const polygon=closed?points.slice(0,-1):points;
    if(new Set(polygon.map(p=>p.join(','))).size!==polygon.length||polygon.length<3)return unresolved('Repeated or insufficient polygon vertices');
    return candidate({shape:'polygon',points:polygon},closed?'Explicit closed coordinate sequence; review geometry and activity':
      'Source describes a bounded or straight-line area; reviewer must verify the closing edge');
  }
  return unresolved('Lateral limits need independent transcription');
}
// HTML table rows are parsed conservatively; every recognized ID remains in the result.
export function readAirspaceReview(html,source,cleanCell) {
  const records=[];
  for(const tr of html.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi)) {
    const cells=[...tr[1].matchAll(/<t[dh]\b[^>]*>([\s\S]*?)<\/t[dh]>/gi)].map(m=>cleanCell(m[1]));
    if(!cells.length)continue;
    const item=parseArea(cells[0],cells[1],source);
    if(item)records.push(item);
    else if(/^\s*LINK ROUTE\s+ECHO\b/i.test(cells[0]))records.push({id:cells[0].match(/LINK ROUTE\s+ECHO\s+\d+/i)?.[0]||'LINK ROUTE ECHO',source,reviewRequired:true,geometryStatus:'manual-review',reason:'Transit corridor, not a standalone P/R/D shape'});
  }
  return records;
}
