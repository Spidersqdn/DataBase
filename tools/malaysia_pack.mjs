// Local-only pack assembly; no source download or chart publication.
import { createReadStream } from 'node:fs';
import { open, readFile, readdir, stat, unlink } from 'node:fs/promises';
import { resolve, basename } from 'node:path';
import { createHash } from 'node:crypto';
import { pathToFileURL } from 'node:url';
const FORMAT='AirNavFlow Country Pack';
const core={'database':'database.json','osm':'MY.pmtiles','terrain':'MY-terrain.pmtiles','enroute':'enroute.pmtiles'};
const check=(condition,message)=>{if(!condition)throw Error(message);};
const point=(lat,lon)=>Number.isFinite(lat)&&Math.abs(lat)<=90&&Number.isFinite(lon)&&Math.abs(lon)<=180;

export function validateDatabase(data){
  check(data?.provinces?.type==='FeatureCollection'&&data.provinces.features?.length===16&&
    data.provinces.features.every(f=>f.type==='Feature'&&['Polygon','MultiPolygon'].includes(f.geometry?.type)),
    'Reviewed 16-region ADM1 GeoJSON required');
  const a=data.airports;
  check(a?.airports?.length>0&&a.airports.every(x=>Array.isArray(x)&&/^(WM|WB)[A-Z]{2}$/.test(x[0])&&
    typeof x[2]==='string'&&point(x[4],x[5])),'Reviewed Malaysia airport rows required');
  const z=data.airspace?.airspace;
  check(z?.length>0&&z.every(x=>typeof x.id==='string'&&['P','R','D'].includes(x.type)&&typeof x.limits==='string'&&x.limits&&
    typeof x.activity==='string'&&x.activity&&(x.shape==='polygon'?x.points?.length>=3&&x.points.every(p=>point(p[0],p[1])):
    ['circle','sector'].includes(x.shape)&&point(x.lat,x.lng)&&Number.isFinite(x.radiusNM)&&x.radiusNM>0&&
    (x.shape==='circle'||Number.isFinite(x.startBearing)&&Number.isFinite(x.endBearing)))),'Reviewed airspace geometry, limits and activity required');
  check(!z.some(x=>x.reviewRequired||x.geometryStatus==='candidate'),'Airspace still marked for review');
}
export function validateTiles(header,kind){
  check(header.length>=127&&header.subarray(0,7).toString()==='PMTiles'&&header[7]===3,'Expected PMTiles v3 for '+kind);
  const types=kind==='osm'?[1]:kind==='terrain'?[2]:[2,3,4];
  check(types.includes(header[99]),'Invalid tile type for '+kind);
}
async function prefix(path,n){
  const f=await open(path,'r');
  try{const b=Buffer.alloc(n);const {bytesRead}=await f.read(b,0,n,0);return b.subarray(0,bytesRead)}
  finally{await f.close()}
}
async function sha(path){
  const h=createHash('sha256');
  for await(const chunk of createReadStream(path))h.update(chunk);
  return h.digest('hex');
}
export async function assemble(directory,output){
  directory=resolve(directory);output=resolve(output);
  check(basename(output)==='ANF-Malaysia.airnavpack','Output must be ANF-Malaysia.airnavpack');
  const review=JSON.parse(await readFile(resolve(directory,'review.json'),'utf8'));
  check(review.code==='MY'&&review.status==='approved-for-planning'&&review.reviewedBy&&
    /^\d{4}-\d{2}-\d{2}$/.test(review.effectiveDate)&&
    ['airportCoverage','airspaceGeometryLimitsActivity','currentAipSupNotam','mapTerrainCoverage','enrouteGeoreference','chartLegibilityAndRights'].every(k=>review.checks?.[k]===true),
    'Incomplete review.json; a human must approve all checks before assembly');
  const files=[],entries=[];
  async function add(entry,relative){
    const path=resolve(directory,relative);
    const st=await stat(path);
    check(st.isFile()&&Number.isSafeInteger(st.size)&&st.size>0,'Invalid input '+relative);
    check(/^[a-f0-9]{64}$/.test(review.sha256?.[relative]||'')&&await sha(path)===review.sha256[relative],'Review hash mismatch: '+relative);
    files.push(path);
    entries.push({...entry,size:st.size});
  }
  const db=resolve(directory,core.database);
  check((await stat(db)).size<=16*1024*1024,'Database exceeds app limit');
  validateDatabase(JSON.parse(await readFile(db,'utf8')));
  await add({kind:'database'},core.database);
  for(const kind of ['osm','terrain','enroute']){
    await add({kind},core[kind]);
    validateTiles(await prefix(files.at(-1),127),kind);
  }
  const chartFiles=(await readdir(resolve(directory,'charts'),{withFileTypes:true})).filter(x=>x.isFile()).map(x=>x.name).sort();
  const hasIndex=chartFiles.includes('index.json');
  const indexByName=new Map();
  if(hasIndex){
    const rawIndex=JSON.parse(await readFile(resolve(directory,'charts/index.json'),'utf8'));
    const list=Array.isArray(rawIndex)?rawIndex:Array.isArray(rawIndex?.charts)?rawIndex.charts:[];
    for(const item of list){if(item?.f)indexByName.set(item.f,item);}
  }
  const charts=chartFiles.filter(n=>n!=='index.json');
  check(charts.length>0&&charts.length<=2044,'Expected 1–2044 authorized airport PDF charts');
  const validPt=p=>Array.isArray(p)&&p.length===4&&p.every(Number.isFinite);
  const normalized=new Set();
  for(const name of charts){
    check(/^[^/\\\u0000-\u001f]+\.pdf$/i.test(name)&&name.length<=200&&!normalized.has(name.toLowerCase()),'Invalid or duplicate chart file name');
    normalized.add(name.toLowerCase());
    const relative='charts/'+name;
    check((await prefix(resolve(directory,relative),5)).toString()==='%PDF-','Invalid PDF: '+relative);
    const idx=indexByName.get(name);
    const meta={title:idx?.title||name.replace(/\.pdf$/i,''),sourceFile:name,aip:true};
    if(Number.isSafeInteger(idx?.pages)&&idx.pages>0)meta.pages=idx.pages;
    if(Array.isArray(idx?.labels))meta.labels=idx.labels.slice(0,meta.pages).map(s=>String(s??''));
    if(Array.isArray(idx?.geo))meta.geo=idx.geo.slice(0,meta.pages).map(pg=>Array.isArray(pg)&&pg.length<=100&&pg.every(validPt)?pg:null);
    if(Array.isArray(idx?.nts))meta.nts=idx.nts.slice(0,meta.pages).map(pt=>validPt(pt)?pt:null);
    await add({kind:'chart',name,meta},relative);
  }
  const manifest=Buffer.from(JSON.stringify({format:FORMAT,version:1,code:'MY',name:'ANF-Malaysia',entries})+'\n');
  check(manifest.length<=4*1024*1024,'Manifest exceeds app limit');
  const chartBytes=entries.filter(e=>e.kind==='chart').reduce((n,e)=>n+e.size,0);
  if(chartBytes>200_000_000)console.warn('Chart total exceeds 200 MB; reduce only after visual legibility review.');
  // Exclusive output creation; never overwrite existing Pack. Stream files in manifest order.
  const target=await open(output,'wx');
  try{
    async function append(bytes){
      for(let offset=0;offset<bytes.length;){const {bytesWritten}=await target.write(bytes,offset,bytes.length-offset,null);check(bytesWritten>0,'Short write');offset+=bytesWritten;}
    }
    await append(manifest);
    for(let i=0;i<files.length;i++){
      const hash=createHash('sha256');let size=0;
      for await(const chunk of createReadStream(files[i])){hash.update(chunk);size+=chunk.length;await append(chunk)}
      // Confirm the same bytes that were reviewed were written.
      const relative=entries[i].kind==='chart'?'charts/'+entries[i].name:core[entries[i].kind];
      check(size===entries[i].size&&hash.digest('hex')===review.sha256[relative],'Input changed during assembly: '+relative);
    }
    await target.close();
    console.log('Created '+output+' ('+entries.length+' entries; planning only)');
  }catch(error){await target.close().catch(()=>{});await unlink(output).catch(()=>{});throw error}
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
  const [directory,output='ANF-Malaysia.airnavpack']=process.argv.slice(2);
  if(!directory){console.error('Usage: node tools/malaysia_pack.mjs <reviewed-local-input-dir> [ANF-Malaysia.airnavpack]');process.exitCode=1;}
  else assemble(directory,output).catch(e=>{console.error(e.message);process.exitCode=1});
}
