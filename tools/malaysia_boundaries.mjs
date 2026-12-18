// Fetch a pinned, attributed Malaysian state/territory boundary dataset for visual planning.
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
const root=resolve(dirname(fileURLToPath(import.meta.url)),'..');
const source=JSON.parse(await readFile(resolve(root,'AirNavFlow/packs/MY/boundaries-source.json'),'utf8'));
const output=resolve(process.argv[2]||'malaysia-assets');
const url=new URL(source.url);
if(url.protocol!=='https:'||url.hostname!=='www.geoboundaries.org'||!url.pathname.includes('/gbOpen/MYS/ADM1/'))throw Error('Unexpected boundary source');
const response=await fetch(url,{signal:AbortSignal.timeout(90000)});
if(!response.ok)throw Error('Boundary download HTTP '+response.status);
const data=await response.json();
if(data.type!=='FeatureCollection'||data.features?.length!==source.admUnitCount)throw Error('Expected 16 ADM1 features');
const names=new Set();
for(const f of data.features){
  const p=f.properties;
  if(f.type!=='Feature'||!['Polygon','MultiPolygon'].includes(f.geometry?.type)||!p?.shapeName||
    (p.shapeGroup&&p.shapeGroup!=='MYS')||names.has(p.shapeName))throw Error('Unexpected state feature');
  names.add(p.shapeName);
  p.name=p.shapeName; // AirNavFlow draws the label from properties.name.
}
data.attribution='© OpenStreetMap contributors (ODbL 1.0), Wambacher via geoBoundaries';
data.sourceMetadata=source;
await mkdir(output,{recursive:true});
await writeFile(resolve(output,'provinces.json'),JSON.stringify(data)+'\n');
console.log('Prepared '+names.size+' states/federal territories from pinned ADM1 dataset; geographic reference only.');
