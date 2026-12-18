// Source table extractor for review; no charts or HTML archive published.
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
const base='https://aip.caam.gov.my/aip/eAIP/2026-11-03/html/eAIP/';
const clean=s=>s.replace(/<\s*(?:del|s|strike)\b[^>]*>[\s\S]*?<\/\s*(?:del|s|strike)\s*>/gi,' ')
 .replace(/<[^>]*>/g,' ').replace(/&(?:nbsp|#160);/gi,' ').replace(/&amp;/gi,'&').replace(/&(?:mdash|#8212);/gi,'—').replace(/&(?:ndash|#8211);/gi,'–')
 .replace(/\bT[A-Z0-9_]+;[^\s<>;]+;\d+\b/g,' ').replace(/\s+/g,' ').trim();
const rows=html=>[...html.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi)].map(m=>[...m[1].matchAll(/<t[dh]\b[^>]*>([\s\S]*?)<\/t[dh]>/gi)].map(c=>clean(c[1])));
const data={edition:'2026-11-03',status:'source-review-only',sections:{},errors:[]};
const out=process.argv[2]||'airspace-source';
async function get(name,path,sectionFilter){
  try {
    const url=base+path;
    const r=await fetch(url,{redirect:'error',signal:AbortSignal.timeout(18000),headers:{'User-Agent':'AirNavFlow Airspace source-review'}});if(!r.ok)throw Error('HTTP '+r.status);
    const h=await r.text();if(!/<html\b/i.test(h)||h.length>8e6)throw Error('Unexpected HTML');
    let body=h;
    if(sectionFilter){
      const headings=[...h.matchAll(/<h[1-6]\b[^>]*>([\s\S]*?)<\/h[1-6]>/gi)];
      const i=headings.findIndex(m=>sectionFilter.test(clean(m[1])));
      if(i===-1)throw Error('AD 2.17 heading not present');
      body=h.slice(headings[i].index,headings[i+1]?.index??h.length);
    }
    data.sections[name]={url,sha256:createHash('sha256').update(h).digest('hex'),rows:rows(body)};
    console.log(name, data.sections[name].rows.length);
  } catch(e){data.errors.push({section:name,error:e.message});console.log(name,e.message);}
}
const input=JSON.parse(await readFile('AirNavFlow/packs/MY/source.json','utf8'));
const seed=JSON.parse(await readFile('AirNavFlow/packs/MY/airports.seed.json','utf8'));
const index=await fetch(base+'WM-AD-1.3-en-MS.html',{signal:AbortSignal.timeout(18000)}).then(r=>r.text());
const codes=new Set(input.candidates.icaos);
for(const row of rows(index))for(const m of row.join(' ').matchAll(/AD\s*2[\s-]+((?:WM|WB)[A-Z]{2})\b/gi))codes.add(m[1].toUpperCase());
await get('ENR 5.1','WM-ENR-5.1-en-MS.html');
await get('ENR 2.1','WM-ENR-2.1-en-MS.html');
await get('ENR 2.2','WM-ENR-2.2-en-MS.html');
for(const c of [...codes].sort()){
 await get(c+' AD 2.17','WM-AD-2.'+c+'-en-MS.html',/AD\s*2\.17\b/i);
 await new Promise(r=>setTimeout(r,250));
}
await mkdir(out,{recursive:true});await writeFile(out+'/source-tables.json',JSON.stringify(data)+'\n');
console.log('Sections:',Object.keys(data.sections).length,'errors:',data.errors.length);
