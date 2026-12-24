/* Every picture of the city, drawn from a name: the same name always gives the same face and the
   same houses, so a new player or neighborhood needs no new drawing. Strings in, SVG out. */

export const fa=n=>String(n).replace(/\d/g,d=>'۰۱۲۳۴۵۶۷۸۹'[d]);
export const esc=s=>String(s??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt()+';');
const hash=s=>{let h=2166136261;for(const c of s)h=Math.imul(h^c.codePointAt(),16777619);h^=h>>>13;h=Math.imul(h,0x5bd1e995);return(h^h>>>15)>>>0};
const pick=(a,h)=>a[h%a.length];

const svg=(w,h,body,px)=>`<svg width="${w*px}" height="${h*px}" viewBox="0 0 ${w} ${h}" aria-hidden="true">${body}</svg>`;
const rect=(x,y,w,h,c)=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${c}"/>`;
function grid(g,pal,px){let o='';g.forEach((r,y)=>{for(let x=0;x<r.length;){const c=r[x];let n=1;while(r[x+n]===c)n++;if(c!=='.')o+=rect(x,y,n,1,pal[c]||'currentColor');x+=n}});return svg(g[0].length,g.length,o,px)}
const HEAD={
point:['........','.kk.....','.kbk....','.kpbkkkk','.kpbbbbb','.kbbbbbb','kbbbbbbb','kbbeebbb','kbbeebbl','kbbbblll','kcbblllk','.kbbllkl','..kbblll','...kkkkk'],
round:['.kkkk...','kbbbbk..','kbppbk..','kbppbkkk','kbbbbbbb','.kkbbbbb','..kbbbbb','..kbeebb','..kbeebb','..kcbblb','..kbbllk','...kblkl','....kbll','.....kkk'],
owl:['.kk.....','.kbk....','.kbbkkkk','.kbbbbbb','.kbwwwwb','.kwwwwww','.kwweeww','.kwweewn','.kbwwwwn','.kbbwwbn','.kdbdbdb','.kbdbdbd','..kbbbbb','...kkkkk'],
crow:['........','...kkkkk','..kbbbbb','.kbbbbbb','.kbbbbbb','.kbwwbbb','.kbweebb','.kbweebn','.kbbbbnn','.kbbbnnn','.kbbbbkn','.kdbbbbk','..kdbbbb','...kkkkk'],
lizard:['.kkk....','kwwbk...','kweek...','kweekkkk','kbbbbbbb','kbdbbbbb','kbbbbdbb','kbdbbbbb','kbbbbbbk','kbbbbbbb','kkkkkkkk','klllllll','.kllllll','..kkkkkk'],
crab:['kkk.....','kbkk....','kbbk.kk.','kkk..kwk','.k...kek','.kk.kkkk','..kkbbbb','..kbbbbb','..kbbbbb','..kbbcbb','..kbbbkk','..kkbbbb','.k.kkkkk','k..k.k..']};
const BEAST={'گربه':['point','#e9b06a','#fff1d6'],'روباه':['point','#e2702c','#fff3e0'],'گرگ':['point','#8b95a3','#e8ecef'],'شغال':['point','#c99a5b','#f7e6c6'],'کفتار':['point','#a58a6b','#5d4a3b'],'موش':['round','#b3a7b8','#f1e6ee'],'کلاغ':['crow','#3d4152','#5a6078'],'جغد':['owl','#a5774a','#f4dfb8'],'مارمولک':['lizard','#6fae5a','#e2edb4'],'خرچنگ':['crab','#d9523c','#f7b9a0']};
const mirror=r=>r+[...r].reverse().join('');
function beast(name,px=3){
 const h=hash(name),key=Object.keys(BEAST).find(k=>name.startsWith(k))||pick(Object.keys(BEAST),h),[kind,b,l]=BEAST[key];
 const g=HEAD[kind].map(r=>[...mirror(r)]),eye=g.findIndex(r=>r.includes('e')),extra=h%5;
 if(extra===0&&kind!=='crab')for(let y=eye;y<eye+2;y++)g[y]=g[y].map(c=>c==='e'?'w':'.k'.includes(c)?c:'m');
 if(extra===1)[[10,eye-2],[11,eye-2],[12,eye-2],[11,eye-3],[11,eye-1]].forEach(([x,y])=>{if('bl'.includes(g[y]?.[x]))g[y][x]='t'});
 if(extra===2&&kind!=='crab')g[12]=g[12].map(c=>'.k'.includes(c)?c:'r');
 if(extra===3){for(let x=4;x<12;x++)g[0][x]='r';for(let x=3;x<13;x++)g[1][x]='r';for(let x=2;x<14;x++)g[2][x]='k'}
 return grid(g.map(r=>r.join('')),{k:'#1b1f2a',b,l,d:'#00000040',p:'#f0a0a0',c:'#f08f84',e:'#1b1f2a',w:'#fff',n:'#f2a52b',m:'#22283a',t:'#fff4d8',r:pick(['#c23b2a','#19737a','#7a5ca3','#2c7a4b'],h>>>4)},px)}
function person(name,px=3){
 const h=hash(name),mo=h%3,hat=(h>>>3)%4;
 const g=['........','....kkkk','..kkhhhh','..khhhhh','.khhhhhh','.khsssss','.kssqqss','.ksseess','.kssesss','.kscssnn',mo?'..ksmmmm':'..ksssss',mo===2?'..kmmskk':'..ksskkk','...kssss','..kktttt','.kttttuu','.kttttuu'].map(r=>[...mirror(r)]);
 if(hat===1){for(let y=0;y<4;y++)for(let x=4;x<12;x++)g[y][x]=y?'a':'k';for(let x=1;x<15;x++)g[4][x]='k'}
 if(hat===2)for(const y of[2,3,4])g[y]=g[y].map(c=>c==='h'?'s':c);
 if(hat===3){for(const y of[1,2])for(let x=3;x<13;x++)g[y][x]='a';for(let x=2;x<14;x++)g[3][x]='k'}
 return grid(g.map(r=>r.join('')),{k:'#1b1f2a',h:pick(['#2a211f','#5a3a22','#8d8f96','#e8e4da'],h>>>5),q:'#2a211f',m:pick(['#2a211f','#5a3a22','#8d8f96'],h>>>5),s:pick(['#f0c096','#dba475','#c08657'],h>>>7),c:'#e98a78',n:'#c97f5a',e:'#1b1f2a',a:pick(['#c23b2a','#19737a','#6b4a86','#3f4757'],h>>>9),t:pick(['#c23b2a','#19737a','#6b4a86','#e0a22c','#2c7a4b'],h>>>11),u:'#fff4d8'},px)}
export const face=(n,px)=>`<span class="av">${beast(n,px)}</span>`;
export const npc=(n,px)=>`<span class="av">${person(n,px)}</span>`;
const IC={
city:['............','....##......','....##..###.','.######.###.','.#.##.#.#.#.','.######.###.','.#.##.#.#.#.','.######.###.','.#.##.#.#.#.','.###########','.###########','............'],
hood:['............','...##.......','..####...##.','.######.####','########.###','.#.##.#.#.##','.######.####','.##..##.#..#','.##..##.#..#','.##..##.#..#','############','............'],
pen:['.........##.','........####','.......##.##','......##.##.','.....##.##..','....##.##...','...##.##....','..##.##.....','.####.......','.###........','##..........','............'],
folk:['............','..###..###..','..###..###..','..###..###..','............','.##########.','############','############','############','.####..####.','............','............'],
me:['............','....####....','...######...','...######...','...######...','....####....','............','..########..','.##########.','.##########.','.##########.','............'],
coin:['...####...','.##aaaa##.','.#a##aaa#.','#aa#aaaaa#','#aa#aaaaa#','#aa#aaaaa#','#aaaaaaaa#','.#aaaaaa#.','.##aaaa##.','...####...'],
bolt:['.....aa...','....aaa...','...aaa....','..aaa.....','.aaaaaaa..','....aaa...','...aaa....','..aaa.....','..aa......','..a.......'],
scout:['..#####...','.#.....#..','#.......#.','#.......#.','#.......#.','.#.....#..','..#####...','.......##.','........##','.........#'],
gym:['..........','.##....##.','.##....##.','###....###','##########','###....###','.##....##.','.##....##.','..........','..........'],
shop:['...####...','..#....#..','.#......#.','##########','#.##.##.##','##########','.#.##.##.#','.########.','..######..','..........'],
flag:['.#........','.######...','.#######..','.########.','.#######..','.######...','.#........','.#........','.#........','.#........'],
tick:['.........#','........##','.......##.','#.....##..','##...##...','.##.##....','..###.....','...#......'],
star:['....##....','....##....','##########','.########.','..######..','..######..','.###..###.','.#......#.']};
export const icon=(n,px=2)=>grid(IC[n],{a:'#f5ad27'},px);
export function die(n){const s={1:[[5,5]],2:[[2,8],[8,2]],3:[[2,8],[5,5],[8,2]],4:[[2,2],[8,2],[2,8],[8,8]],5:[[2,2],[8,2],[5,5],[2,8],[8,8]],6:[[2,2],[8,2],[2,5],[8,5],[2,8],[8,8]]}[n];return svg(12,14,rect(1,0,10,14,'#1b1f2a')+rect(0,1,12,12,'#1b1f2a')+rect(1,1,10,12,'#fffdf3')+rect(1,11,10,2,'#d9d2bd')+s.map(([x,y])=>rect(x,y,2,2,n===1?'#c23b2a':'#1b1f2a')).join(''),6)}

/* ---------- the street: places are fixed, neighborhoods grow from their name ---------- */
const K='#1b1f2a';
const frame=(x,y,w,h,c)=>rect(x,y,w,h,K)+rect(x+1,y+1,w-2,h-1,c)+rect(x+w-4,y+1,3,h-1,'#0002');
const cloud=(x,y)=>rect(x+2,y,6,1,'#fff')+rect(x,y+1,11,2,'#fff')+rect(x+1,y+3,9,1,'#ffffff90');
export function place(kind,name,inmate){
 const h=hash(name),W=58,G=50;let o=cloud(h%36,4+h%9);
 const inside=(who,x,y)=>`<g transform="translate(${x} ${y})">${beast(who,1).replace(/<svg[^>]*>|<\/svg>/g,'')}</g>`;
 if(kind==='cafe'){o+=frame(6,24,46,26,'#d98f4e')+rect(9,34,14,16,K)+rect(10,35,12,15,'#5b2f1d')+rect(28,33,20,11,K)+rect(29,34,18,9,'#ffe08a');for(let i=0;i<8;i++)o+=rect(5+i*6,26,6,5,i%2?'#fffdf3':'#c23b2a');o+=rect(36,16,6,8,'#f5ad27')+rect(37,13,4,3,'#f5ad27')+rect(42,18,3,2,'#f5ad27')+rect(38,9,1,3,'#fff')+rect(40,7,1,3,'#fff')+rect(33,38,3,5,'#a3401f')+rect(40,38,3,5,'#a3401f')}
 if(kind==='bazaar'){[[4,17],[21,16],[37,17]].forEach(([x,w],i)=>{o+=rect(x+3,18,w-6,2,K)+rect(x+1,20,w-2,3,K)+rect(x+4,19,w-8,2,'#e8c48c')+rect(x+2,21,w-4,3,'#e8c48c')+frame(x,24,w,26,'#e8c48c')+rect(x+3,33,w-6,17,K)+rect(x+4,32,w-8,18,'#7b4b2a')+rect(x+3,42,w-6,3,pick(['#c23b2a','#2c7a4b','#f5ad27'],i))+rect(x+4,40,w-8,2,pick(['#f08f84','#8fd08a','#ffe08a'],i))+rect(x+4,27,w-8,2,'#19737a')})}
 if(kind==='gym'){o+=frame(7,18,44,32,'#7a5ca3')+rect(12,22,34,9,K)+rect(13,23,32,7,'#fffdf3')+rect(19,26,20,1,K)+rect(17,24,3,5,K)+rect(38,24,3,5,K)+rect(24,36,11,14,K)+rect(25,37,9,13,'#f5ad27')+rect(11,37,9,7,K)+rect(12,38,7,5,'#9fd9d6')+rect(39,37,9,7,K)+rect(40,38,7,5,'#9fd9d6')}
 if(kind==='jail'){o+=frame(5,14,48,36,'#9aa3a6');for(let i=0;i<6;i++)o+=rect(5+i*9,11,5,4,K);o+=rect(18,24,22,18,K)+rect(19,25,20,16,'#e9dcc0')+(inmate?inside(inmate,21,27):'');for(let i=0;i<5;i++)o+=rect(21+i*4,24,1,18,K);o+=rect(9,29,5,6,K)+rect(44,29,5,6,K)}
 if(kind==='clinic'){o+=frame(8,16,42,34,'#fffdf3')+rect(24,20,8,2,'#c23b2a')+rect(22,22,4,6,'#c23b2a')+rect(24,28,8,2,'#c23b2a')+rect(24,37,11,13,K)+rect(25,38,9,12,'#9fd9d6');[12,40].forEach(x=>o+=rect(x,32,7,6,K)+rect(x+1,33,5,4,'#ffe08a'))}
 if(kind==='hood'){const n=3+h%2;for(let i=0;i<n;i++){const q=hash(name+i),w=Math.floor(54/n)-1,x=3+i*(w+1),t=18+q%14,c=pick(['#e8a06a','#e9c98a','#d77a63','#9cc5a8','#c9b3d6','#8fb7c9'],q>>>4);o+=frame(x,t,w,50-t,c);if(q%2)o+=rect(x-1,t-2,w+2,3,K);else o+=rect(x+2,t-5,5,5,K)+rect(x+3,t-4,3,3,'#dfe7e8');for(let y=t+4;y<40;y+=8)o+=rect(x+3,y,4,5,K)+rect(x+4,y+1,2,3,(q>>y%7)%3?'#ffe08a':'#45606b');o+=rect(x+w-6,42,4,8,K)}o+=rect(4,16,50,1,'#1b1f2a80')+rect(14,17,4,4,'#fff')+rect(21,17,3,5,'#c23b2a')+rect(39,17,5,3,'#f5ad27')}
 o+=rect(0,G,W,1,K)+rect(0,G+1,W,14,'var(--road)')+rect(0,G+1,W,2,'#ffffff40');
 return svg(W,65,o,2.7)}
