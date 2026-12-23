// Review-only Myanmar recovery from manually verified transcription of 2025 ENR 5.1/5.2 pages.
// No source PDF access or operational validation is claimed.
const fs=require('node:fs');
const path=require('node:path');
const t={
  "sh": [
    "205800",
    "0955500"
  ],
  "hgu": [
    "170449.87",
    "0961502.49"
  ],
  "ptn": [
    "164831.28",
    "0944610.38"
  ],
  "hom": [
    "245355.88",
    "0945451.29"
  ],
  "mc": [
    "165426.16",
    "0960759.66"
  ],
  "ptnVertices": [
    "165533.3 0945336.9;170936.3 0950831.5;171838.3 0944640.0;171838.5 0944627.4;165833.7 0944616.0",
    "165533.3 0945336.9;170936.3 0950831.5;164812.8 0951726.4;164825.6 0945635.8",
    "164825.6 0945635.8;164812.8 0951726.4;162701.0 0950802.8;164121.4 0945328.4;164741.3 0945633.6;164825.6 0945635.8",
    "164121.4 0945328.4;162701.0 0950802.8;161824.1 0944547.2;163828.9 0944604.8",
    "163828.9 0944604.8;161824.0 0944553.9;155819.1 0944543.2;161316.5 0940906.2;164129.0 0943844.5",
    "164129.0 0943844.5;161316.5 0940906.2;164851.6 0935402.6;164836.4 0943544.9",
    "164836.4 0943544.9;164851.6 0935402.6;172417.4 0940932.0;165540.9 0943851.8",
    "165540.9 0943851.8;172417.4 0940932.0;173843.2 0944639.1;171838.5 0944627.4;165833.7 0944616.0"
  ],
  "vyd10": "163422.6 0960740.0;145404.0 0960608.2;163446.7 0940439.0;165114.9 0954725.1",
  "vyr53": "164200 0940300;180300 0941800;175900 0943900;163700 0942400",
  "vyd21": "202000.0 0960400.0;202000.0 0960800.0;195200.0 0960800.0;195200.0 0960400.0"
};
function rebuild(db,garmin,report,t) {
 const assert=(v,m)=>{if(!v)throw Error(m)};
 const rad=x=>x*Math.PI/180,deg=x=>x*180/Math.PI, rnd=(v,n)=>Number(v.toFixed(n));
 const parse=(a,n)=>Number(a.slice(0,n))+Number(a.slice(n,n+2))/60+Number(a.slice(n+2)||0)/3600;
 const c=(a)=>[parse(a[0],2),parse(a[1],3)], pts=s=>s.split(";").map(x=>c(x.split(" ")));
 const inv=(a,b)=>{const p=rad(a[0]),q=rad(b[0]),x=rad(b[1]-a[1]),y=Math.sin(x)*Math.cos(q),z=Math.cos(p)*Math.sin(q)-Math.sin(p)*Math.cos(q)*Math.cos(x);return [(deg(Math.atan2(y,z))+360)%360,Math.atan2(Math.hypot(y,z),Math.sin(p)*Math.sin(q)+Math.cos(p)*Math.cos(q)*Math.cos(x))*6371008.8/1852]};
 const destination=(center,bearing,radius)=>{const p=rad(center[0]),l=rad(center[1]),b=rad(bearing),d=radius*1852/6371008.8;const p2=Math.asin(Math.sin(p)*Math.cos(d)+Math.cos(p)*Math.sin(d)*Math.cos(b)),l2=l+Math.atan2(Math.sin(b)*Math.sin(d)*Math.cos(p),Math.cos(d)-Math.sin(p)*Math.sin(p2));return [rnd(deg(p2),8),rnd(deg(l2),8)]};
 const coordRef=(k,page)=>({file:`amdt/2025/ENR-${k}.pdf`,page});
 const old=db.airspace.airspace.filter(x=>x.audit!=="enr-cross-section-20261223"), added=[];
 const extra={};
 function add(id,k,page,limits,g,note,more={}) {
  const parent=id.split("-")[0];added.push({id,...(id!==parent?{parentId:parent}:{}),type:parent[2],color:parent[2]==="R"?"#ff8800":"#ff3333",limits,activity:"Verify current official sources separately",desc:note,source:coordRef(k,page),reviewRequired:true,audit:"enr-cross-section-20261223",...g,...more});
 }
 function sector(id,k,page,center,b1,b2,r1,r2,limits,note,more={}) {
  const sweep=(b2-b1+360)%360,n=Math.max(2,Math.ceil(sweep/5)); assert(sweep>0&&r1>=0&&r2>r1,"invalid sector "+id);
  let g;
  if(r1===0)g={shape:"sector",lat:center[0],lng:center[1],radiusNM:r2,startBearing:b1,endBearing:b2};
  else {const br=Array.from({length:n+1},(_,i)=>b1+sweep*i/n);g={shape:"polygon",points:[...br.map(x=>destination(center,x,r2)),...br.slice().reverse().map(x=>destination(center,x,r1))]}};
  add(id,k,page,limits,g,note,{sectorDefinition:{center,startTrue:b1,endTrue:b2,innerNM:r1,outerNM:r2},...more});
 }
 const sh=c(t.sh),hgu=c(t.hgu),ptn=c(t.ptn),hom=c(t.hom);
 sector("VYR14","5.1",3,sh,180,270,0,30,"3000 FT AMSL / GND","Named center corroborated by neighboring Shante entries on same page.");
 [[135,180,130],[180,225,140],[225,270,150],[270,315,150],[315,350,150]].forEach(([b,e,fl],i)=>sector(`VYR15-S${i+1}`,"5.1",i===0?3:4,sh,b,e,20,50,`FL ${fl} STD / FL 100 STD`,"Cross-page continuation; final bearing is 350, not 360."));
 sector("VYR39B","5.1",13,hgu,250,269,45,55,"FL 150 STD / 6000 FT AMSL","Printed longitude whitespace resolved using identical reference in VYR39A and ENR 5.2.");
 for(let j=1;j<=5;j++)sector(`VYR54-S${j}`,"5.1",17,hom,(j-1)*45,j*45,10,30,"FL 100 STD / GND","Shared vertical cell across sectors 1–5 verified visually; no unlisted sectors added.");
 function residual(center,list,b1,b2,r1,r2) {
  const angle=(x,y)=>Math.abs(((x-y+540)%360)-180);
  const checks=list.map(point=>{const [b,r]=inv(center,point);const span=(b2-b1+360)%360,rr=(b-b1+360)%360,theta=rr<=span?0:Math.min(angle(b,b1),angle(b,b2));
  const arc=radial=>Math.sqrt(Math.max(0,r*r+radial*radial-2*r*radial*Math.cos(rad(theta))));
  const side=br=>{const a=rad(angle(b,br)),pr=Math.min(r2,Math.max(r1,r*Math.cos(a)));return Math.sqrt(Math.max(0,r*r+pr*pr-2*r*pr*Math.cos(a)))};
  return {point,trueBearing:rnd(b,4),radiusNM:rnd(r,4),distanceToIdealBoundaryNM:rnd(Math.min(arc(r1),arc(r2),side(b1),side(b2)),4)}});
  return {publishedPoints:checks,maxBoundaryResidualNM:Math.max(...checks.map(x=>x.distanceToIdealBoundaryNM))};
 }
 const lims=["FL 130 STD / GND","FL 090 STD / GND","FL 130 STD / 6000 FT AMSL","FL 130 STD / 6000 FT AMSL","FL 220 STD / 6000 FT AMSL","FL 140 STD / 6000 FT AMSL","FL 080 STD / GND","FL 220 STD / 6000 FT AMSL"];
 for(let j=1;j<=8;j++){const id=`VYR${j<=4?29:30}-S${j}`,b1=(j-1)*45,b2=j*45,r2=j<=4?30:50;const check=residual(ptn,pts(t.ptnVertices[j-1]),b1,b2,10,r2);assert(Math.abs(check.maxBoundaryResidualNM-report.boundaryResidualsNM[id])<=0.0001,"residual changed "+id);extra[id]=check;sector(id,"5.1",j<=5?15:16,ptn,b1,b2,10,r2,lims[j-1],"Radial-model candidate only: printed points differ from ideal radial boundaries; both retained for independent review.",{boundaryCheck:check});}
 add("VYR53","5.1",16,"FL 360 STD / FL 150 STD",{shape:"polygon",points:pts(t.vyr53)},"Published order retained; closing duplicate removed.");
 add("VYD21","5.1",18,"FL 150 STD / GND",{shape:"polygon",points:pts(t.vyd21)},"Published order retained; ENR 5.2 corroborates.");
 sector("VYR40A","5.2",19,hgu,286,306,35,50,"FL 100 STD / 7000 FT AMSL","ENR 5.2 table only; also labeled on older ENR 5.1-TRNG chart.");
 sector("VYR40B","5.2",19,hgu,279,294,50,65,"FL 100 STD / 8000 FT AMSL","ENR 5.2 table only; also labeled on older ENR 5.1-TRNG chart.");
 extra.VYD10=residual(c(t.mc),pts(t.vyd10),180,260,20,120);assert(Math.abs(extra.VYD10.maxBoundaryResidualNM-report.boundaryResidualsNM.VYD10)<=.0001,"VYD10 residual mismatch");
 const zones=old.concat(added), covered=new Set(zones.map(z=>z.parentId??z.id));
 const withheld=report.inventory.filter(x=>x.status==="withheld");
 assert(old.length===74&&added.length===24&&zones.length===98&&covered.size===43&&withheld.length===12,"bad counts");
 assert(new Set(zones.map(x=>x.id)).size===zones.length,"duplicate record");
 assert(report.inventory.every(x=>covered.has(x.id)===(x.status!=="withheld")),"inventory mismatch");
 db.airspace.airspace=zones;db.omittedAirspace=withheld.map(x=>({id:x.id,reason:x.reason,sourceReferences:[...x.enr51StartingPages.map(p=>coordRef("5.1",p)),...x.enr52StartingPages.map(p=>coordRef("5.2",p))]})).concat([{id:"ENR 2 ATS airspace",reason:"Inventoried, not yet consolidated/validated against AD 2.17"}]);
 db.sectorExtractionReview.rejected=db.sectorExtractionReview.rejected.filter(x=>!covered.has(x.id));
 db.airspaceCrossSectionReview={enr51:53,enr52:52,union:55,covered:43,withheld:12,records:98,new:24};
 db.limitations=["Review only; do not import as a live pack. No independent aeronautical certification or actual app/Watch testing.","Static scope excludes live NOTAM; check official AIP/SUP/NOTAM separately before flight.","Aerodrome and airspace geometries only candidates; twelve ENR5.1/5.2 identifiers withheld; ENR2 not consolidated."];
 garmin.as=garmin.as.filter(z=>old.some(x=>x.id===z[1])).concat(added.map(z=>{const head=[z.type,z.id,z.limits];return z.shape==="sector"?[...head,"S",[rnd(z.lat,4),rnd(z.lng,4),rnd(z.radiusNM,2),z.startBearing,z.endBearing]]:[...head,"P",z.points.flatMap(p=>p.map(v=>rnd(v,4)))];}));
 garmin.v=db.effectiveDate;garmin.releaseReady=false;garmin.notForNavigation=true;
 report.status="review geometry regenerated; no operational approval";
 report.counts={...db.airspaceCrossSectionReview,existingGeometryRecords:74};
 report.inventory=report.inventory.map(x=>({...x,status:covered.has(x.id)?"candidate":"withheld",candidateRecords:zones.filter(z=>(z.parentId??z.id)===x.id).map(z=>z.id)}));
 report.boundaryEvidence=extra;report.vyd9LateralOnly={shape:"circle",center:c(["171100.0","0960100.0"]),radiusNM:5,verticalLimits:null,source:coordRef("5.1",18)};
 report.notes=report.notes.filter(x=>!x.includes("Local intermediate generation")&&!x.startsWith("Regenerated from manually reviewed")).concat(["Regenerated from manually reviewed source transcription; candidate geometries and Garmin records included. No production activation."]);
 return {db,garmin,report};
}
const dir=process.argv[2]; if(!dir)throw Error('Usage: node tools/rebuild_mm_cross_section_review.cjs <review-pack-dir>');
const read=n=>JSON.parse(fs.readFileSync(path.join(dir,n),'utf8'));
const write=(n,v)=>fs.writeFileSync(path.join(dir,n),JSON.stringify(v,null,2)+'\n');
const o=rebuild(read('database.review.json'),read('garmin.review.json'),read('airspace-cross-section-findings.review.json'),t);
write('database.review.json',o.db);write('garmin.review.json',o.garmin);write('airspace-cross-section-findings.review.json',o.report);
console.log(o.report.counts);
