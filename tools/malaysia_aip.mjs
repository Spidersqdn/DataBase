// Stage CAAM source facts and PDF link candidates for human review, never publish an operational Pack.
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createHash } from 'node:crypto';
import { readAirspaceReview } from './malaysia_airspace.mjs';

const ROOT=resolve(dirname(fileURLToPath(import.meta.url)), '..');
const HOST='aip.caam.gov.my';
const fail=(message)=>{throw new Error(message);};
const clean=(s)=>s.replace(/<\s*(del|s|strike)\b[^>]*>[\s\S]*?<\/\s*\1\s*>/gi,' ')
  .replace(/<[^>]*>/g,' ').replace(/&(?:nbsp|#160);/gi,' ').replace(/&amp;/gi,'&')
  .replace(/&(?:mdash|#8212);/gi,'—').replace(/&(?:ndash|#8211);/gi,'–')
  .replace(/\bT[A-Z0-9_]+;[^\s<>;]+;\d+\b/g,' ').replace(/\s+/g,' ').trim();
function sourceUrl(value,base) {
  const u=new URL(value,base);
  if(u.protocol!=='https:'||u.hostname!==HOST||u.port||u.username||u.password||
      !u.pathname.startsWith('/aip/eAIP/'))fail('Unexpected CAAM source URL');
  return u;
}

export function dms(value) {
  const m=/^(\d{2,3})(\d{2})(\d{2}(?:\.\d+)?)([NSEW])$/.exec(value);
  if(!m)fail('Invalid DMS: '+value);
  const [,d,minutes,seconds,hem]=m;
  const lat=/[NS]/.test(hem), max=lat?90:180;
  if(d.length!==(lat?2:3)||+d>max||+minutes>=60||+seconds>=60||
    (+d===max&&(+minutes||+seconds)))fail('Invalid DMS: '+value);
  return Number(((+d + +minutes/60 + +seconds/3600)*(/[SW]/.test(hem)?-1:1)).toFixed(8));
}
const unique=(values)=>[...new Set(values)];
function only(values,label) {
  const v=unique(values);
  if(v.length!==1)fail('Missing or ambiguous '+label);
  return v[0];
}

export function readAirport(html,icao,url) {
  if(!/^(WM|WB)[A-Z]{2}$/.test(icao))fail('Unexpected ICAO');
  const heading=[...html.matchAll(/<h[1-6]\b[^>]*>([\s\S]*?)<\/h[1-6]>/gi)]
    .map(m=>clean(m[1])).find(s=>s.startsWith(icao)&&/^W[MB][A-Z]{2}\s*[—–-]\s*\S/.test(s));
  if(!heading)fail('Missing aerodrome heading');
  const name=heading.replace(/^W[MB][A-Z]{2}\s*[—–-]\s*/,'');
  const rows=[...html.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi)].map(m=>
    [...m[1].matchAll(/<t[dh]\b[^>]*>([\s\S]*?)<\/t[dh]>/gi)].map(c=>clean(c[1])));
  const arp=only(rows.filter(row=>row.length>=3&&/^1$/.test(row[0])&&/ARP coordinates/i.test(row[1]))
    .map(row=>row.slice(2).join(' ')),'AD 2.2 ARP row');
  const elev=only(rows.filter(row=>row.length>=3&&/^3$/.test(row[0])&&/^Elevation\b/i.test(row[1]))
    .map(row=>row.slice(2).join(' ').split('/')[0]),'AD 2.2 elevation row');
  const lat=only(arp.match(/\b\d{6}(?:\.\d+)?[NS]\b/g)||[],'latitude');
  const lon=only(arp.match(/\b\d{7}(?:\.\d+)?[EW]\b/g)||[],'longitude');
  const ft=[...elev.matchAll(/(-?\d+(?:\.\d+)?)\s*ft\b/gi)].map(m=>Number(m[1]));
  const metres=[...elev.matchAll(/(-?\d+(?:\.\d+)?)\s*m\b/gi)].map(m=>Number(m[1]));
  const elevationFt=ft.length?only(ft,'elevation ft'):Math.round(only(metres,'elevation m')/0.3048);
  const latitude=dms(lat),longitude=dms(lon);
  // Reject obviously wrong hemisphere or geography; this is not a substitute for source review.
  if(latitude<0||latitude>8||longitude<98||longitude>120)fail('ARP outside Malaysia review envelope');
  return {icao,name,arpDms:[lat,lon],latitude,longitude,elevationFt,source:url};
}

export function pdfCandidates(html,url) {
  const links=[];
  const cyclePath=new URL(url).pathname.split('/').slice(0,4).join('/')+'/';
  for(const m of html.matchAll(/\bhref\s*=\s*["']([^"']+)["']/gi)) {
    try{
      const u=sourceUrl(m[1].replace(/&amp;/gi,'&'),url);
      if(u.pathname.startsWith(cyclePath)&&/\.pdf$/i.test(u.pathname)){
        u.hash='';
        links.push(u.href);
      }
    }catch{/* Non-CAAM or unrelated URL. */}
  }
  return unique(links).sort();
}

async function fetchHtml(url,editionBase){
  const requested=sourceUrl(url,editionBase);
  if(!requested.pathname.startsWith(new URL(editionBase).pathname.split('/').slice(0,4).join('/')+'/'))
    fail('Source outside pinned issue');
  const response=await fetch(requested,{redirect:'error',signal:AbortSignal.timeout(18000),
    headers:{'User-Agent':'AirNavFlow CAAM source-review inventory (planning-only)'}});
  if(!response.ok)fail('HTTP '+response.status);
  const size=Number(response.headers.get('content-length')||0);
  if(size>8_000_000)fail('HTML too large');
  const text=await response.text();
  if(text.length>8_000_000||!/<html\b/i.test(text))fail('Invalid HTML response');
  return text;
}

async function main(){
  const manifest=JSON.parse(await readFile(resolve(ROOT,'AirNavFlow/packs/MY/source.json'),'utf8'));
  const output=resolve(process.argv[2]||'malaysia-review');
  const review={name:manifest.name,code:'MY',status:'draft-incomplete',releaseReady:false,
    effectiveDate:manifest.effectiveDate,amendment:manifest.amendment,source:manifest.portal,
    fetchedAt:new Date().toISOString(),airports:[],sections:[],airspaceReview:[],index:{ad2:[],ad4:[]},errors:[]};
  const base=manifest.editionBase;
  const digest=(html)=>createHash('sha256').update(html).digest('hex');
  const pause=()=>new Promise(r=>setTimeout(r,350));
  const candidates=new Set(manifest.candidates.icaos);
  // Expand the starting AD 1.5 list only from the pinned, official AD 1.3 index.
  try {
    const url=base+manifest.sections['AD 1.3'];
    const html=await fetchHtml(url,base);
    for(const row of html.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi)){
      const text=clean(row[1]);
      for(const match of text.matchAll(/AD\s*2[\s-]+((?:WM|WB)[A-Z]{2})\b/gi)){
        const icao=match[1].toUpperCase();
        candidates.add(icao);review.index.ad2.push(icao);
      }
      if(/\bAD\s*4\b/i.test(text)){
        const codes=text.match(/\b(?:WM|WB)[A-Z]{2}\b/g)||[];
        review.index.ad4.push(...codes);
      }
    }
    review.index.ad2=unique(review.index.ad2).sort();
    review.index.ad4=unique(review.index.ad4).sort();
    if(!review.index.ad2.length)fail('AD 1.3 index layout needs review');
  }catch(error){review.errors.push({section:'AD 1.3 discovery',error:error.message});}
  for(const icao of [...candidates].sort()){
    const url=base+'WM-AD-2.'+icao+'-en-MS.html';
    try{
      const html=await fetchHtml(url,base);
      review.airports.push({...readAirport(html,icao,url),sha256:digest(html),
        pdfLinkCandidates:pdfCandidates(html,url)});
    }catch(error){review.errors.push({section:icao,url,error:error.message});}
    await pause();
  }
  for(const [section,path] of Object.entries(manifest.sections)){
    const url=new URL(path,base).href;
    try{
      const html=await fetchHtml(url,base);
      const headings=[...html.matchAll(/<h[1-6]\b[^>]*>([\s\S]*?)<\/h[1-6]>/gi)].map(m=>clean(m[1]));
      if(!headings.some(h=>h.includes(section)))fail('Expected section heading not found');
      review.sections.push({section,url,sha256:digest(html),pdfLinkCandidates:pdfCandidates(html,url)});
      if(section==='ENR 5.1'){
        review.airspaceReview=readAirspaceReview(html,url,clean);
        if(!review.airspaceReview.length)fail('ENR 5.1 table layout needs manual review');
      }
    }catch(error){review.errors.push({section,url,error:error.message});}
    await pause();
  }
  await mkdir(output,{recursive:true});
  await writeFile(resolve(output,'source-review.json'),JSON.stringify(review,null,2)+'\n');
  const candidatesCount=review.airspaceReview.filter(r=>r.geometryStatus==='candidate').length;
  console.log('Draft: '+review.airports.length+' airports, '+review.sections.length+
    ' sections, '+review.airspaceReview.length+' ENR rows ('+candidatesCount+' candidate geometries), '+review.errors.length+' errors. No operational Pack created.');
  if(review.errors.length)process.exitCode=1;
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href)
  main().catch(e=>{console.error(e.message);process.exitCode=1;});
