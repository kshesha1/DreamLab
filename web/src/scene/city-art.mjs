// Standalone orthographic asset generator. No DOM, input text, computation of scores or network.
// Use the returned SVG as an image source. Give repeated inline instances distinct ID namespaces.
const n=x=>+x.toFixed(2);
const rng=s=>()=>((s=(1664525*s+1013904223)>>>0)/4294967296);
function tint(a,b,t){
 const rgb=[1,3,5].map(i=>Math.round(parseInt(a.slice(i,i+2),16)*(1-t)+parseInt(b.slice(i,i+2),16)*t));
 return "#"+rgb.map(x=>x.toString(16).padStart(2,"0")).join("")
}

export function citySvg(city, lighting="night", yaw=25, tilt=20, glow=1){
 const k=["tower","pagoda","bridge"].indexOf(city);
 if(k<0||!["night","day"].includes(lighting))throw new Error("Unknown city or lighting");
 if(![yaw,tilt,glow].every(Number.isFinite))throw new Error("Expected finite controls");
 const night=lighting==="night", theme={tilt:Math.max(15,Math.min(tilt,25)),glow:Math.max(0,Math.min(glow,1.8))};
 yaw=Math.max(8,Math.min(50,yaw));
 const rnd=rng(88+41*k),mix=tint;
 const ax=yaw*Math.PI/180,el=theme.tilt*Math.PI/180,c=Math.cos(ax),s=Math.sin(ax),v=Math.sin(el),u=Math.cos(el);
 const P=(x,y,z=0)=>[176+x*c-y*s,219+(x*s+y*c)*v-z*u],elements=[];
 const pre="ky26"+k+"_",url=id=>"url(#"+pre+id+")";
 const nightPalette=[
  ["#53caff","#7475ff","#132453","#396bd0","#a5f5ff"],
  ["#ffac99","#bb76ff","#391d54","#a451a2","#ffe197"],
  ["#72ffda","#3a9be6","#103455","#177d95","#adfffe"]
 ];
 const dayPalette=[
  ["#58adff","#665be1","#263970","#557dd4","#9beaff"],
  ["#ff9989","#a651c4","#502862","#bb65a0","#ffe29d"],
  ["#33dfd0","#338de4","#114775","#308da3","#a0fff5"]
 ];
 const [ice,accent,deep,mid,hot]=(night?nightPalette:dayPalette)[k];
 const white=night?"#f1fcff":"#ffffff",nightBlue=mix(deep,"#080e28",.62),linecolor=mix(ice,white,.58);
 const deckColor=night?mix(deep,mid,.35):mix(mid,white,.45);
 const glass=mix(mid,white,night?.36:.7);
 let out="",defs="";
 const a=(x)=>x<.999?' opacity="'+n(x)+'"':"";
 const pt=b=>b.map(x=>n(x)).join(",");
 function path(pts,f,op=1,stroke="none",width=.7,close=true){
  out+='<path d="M'+pts.map(pt).join("L")+(close?"Z":"")+'" fill="'+f+'"'+(stroke==="none"?"":' stroke="'+stroke+'" stroke-width="'+n(width)+'"')+a(op)+'/>';
 }
 const line=(pts,col,th=1,o=1)=>path(pts,"none",o,col,th,false);
 const oval=(x,y,rx,ry,col,o=1,edge="none",w=1)=>{
  out+='<ellipse cx="'+n(x)+'" cy="'+n(y)+'" rx="'+n(rx)+'" ry="'+n(ry)+'" fill="'+col+'"'+a(o)+(edge==="none"?"":' stroke="'+edge+'" stroke-width="'+w+'"')+'/>';
 };
 const lamp=(x,y,r,col)=>{oval(x,y,r*4,r*4,url(col||"sun"),Math.min(1,.86*theme.glow));oval(x,y,r,r,white,.96)};
 const gradient=(name,colors,side=false)=>{
   defs+='<linearGradient id="'+pre+name+'" x1="0%" y1="0%" x2="'+(side?100:0)+'%" y2="'+(side?0:100)+'%">'+colors.map((f,i)=>'<stop offset="'+n(100*i/(colors.length-1))+'%" stop-color="'+f+'"/>').join("")+'</linearGradient>'
 };
 const haze=(name,col)=>{defs+='<radialGradient id="'+pre+name+'"><stop offset="0%" stop-color="'+col+'"/><stop offset="100%" stop-color="'+col+'" stop-opacity="0"/></radialGradient>'};
 const add=(x,y,draw,extra=0)=>elements.push({z:x*s+y*c+extra,draw});
 const flush=()=>{elements.sort((x,y)=>x.z-y.z);elements.forEach(e=>e.draw());elements.length=0};
 const ring=(r,z,C,o,t=1)=>oval(176,219-z*u,r,r*v,"none",o,C,t);
 const geo=(x,y,z,width,length)=>[[x-width/2,y-length/2],[x+width/2,y-length/2],[x+width/2,y+length/2],[x-width/2,y+length/2]].map(([a,b])=>P(a,b,z));
 function box(x,y,z,w,d,h,front,right,top,edge=false){
   const b=geo(x,y,z,w,d),t=geo(x,y,z+h,w,d);
   path([b[1],b[2],t[2],t[1]],right);
   path([b[2],b[3],t[3],t[2]],front);
   path(t,top);if(edge)line([t[1],t[2],t[3]],white,.85,.67);
 }
 function cyl(x,y,z,rad,h,colors,top){
   const [px,py]=P(x,y,z),yy=py-u*h,ry=rad*v;
   oval(px,py,rad,ry,colors);path([[px-rad,py],[px+rad,py],[px+rad,yy],[px-rad,yy]],colors);
   oval(px,yy,rad,ry,top,1,linecolor,.48)
 }
 function pole(x,y,z,h,col,width){
  line([P(x,y,z),P(x,y,z+h)],col,width)
 }
 gradient("sides",[deep,mid,deep,accent,nightBlue,mid,deep],true);
 gradient("ground",[glass,mid,deckColor]);
 gradient("window",[glass,mid,deep]);
 gradient("side",[mid,deep,nightBlue]);gradient("wall",[linecolor,glass,mid]);
 gradient("deck",[mix(ice,white,.35),mid,deep]);gradient("water",[mid,ice,mid,deep]);
 gradient("spark",[white,ice,accent,white],true);
 gradient("metal",[deep,mid,ice,white,mid,deep],true);
 gradient("skyline",[glass,mix(glass,mid,.52),deep]);
 gradient("amber",["#fffbd2","#ffd885","#fa8263"]);
 haze("sun",hot);haze("mist",ice);haze("shadow",nightBlue);haze("white",white);
 oval(176,244,171,70,url("shadow"),night?.9:.54);
 oval(176,256,146,63,url("mist"),Math.min(1,.49*theme.glow));
 oval(176,148,178,150,url("mist"),night?.27:.29);
 const moonX=[222,215,118][k],moonY=[87,91,99][k];
 oval(moonX,moonY,67,67,url("sun"),night?.23:.2);
 oval(moonX,moonY,31,31,k===1?url("amber"):linecolor,night?.32:.5);
 for(let i=0;i<45;i++){
   const x=32+rnd()*285,y=23+rnd()*169;
   if(i%11===0){line([[x-2.5,y],[x+2.5,y]],ice,.9);line([[x,y-2.5],[x,y+2.5]],ice,.9)}
   else oval(x,y,.5+rnd()*.65,.8,night?white:mid,.18+rnd()*.52)
 }
 for(const [r,z,h] of [[104,-28,5],[125,-23,8],[137,-15,6],[146,-8,7],[150,-1,3]]){
   cyl(0,0,z,r,h,url("sides"),deep);
   ring(r,z,ice,.75,.8);
 }
 const theta=(r,angle,z)=>[176+r*Math.cos(angle),219+r*v*Math.sin(angle)-z*u];
 for(let i=0;i<112;i++){
   const t=i*Math.PI/112;
   line([theta(137,t,-15),theta(137,t,-10)],i%4?mid:hot,i%4?.6:1.9,.9);
 }
 out+='<g class="klelectric">';
 for(let i=0;i<17;i++){
   let t=i*.182+.06;
   line(Array.from({length:9},(_,j)=>theta(146,t+j*.016,-6)),i%4===0?hot:linecolor,1.6,.94)
 }
 ring(125,-21,ice,.95,2);ring(151,0,linecolor,.8,1.5);
 out+='</g>';
 oval(176,219-2*u,149,149*v,k===2?url("water"):url("ground"));
 ring(146,2,white,.75,.9);ring(138,2,hot,.84,.85);
 for(let j=0;j<66;j++){
   const x=rnd()*264-132,dy=(rnd()*2-1)*Math.sqrt(132**2-x*x);
   let xx=176+x,yy=217+dy*v;
   line([[xx-3,yy],[xx+3,yy]],j%5===0?hot:white,.4+rnd()*.75,.3+rnd()*.5)
 }
 const street=(x,y,xx,yy,z,width)=>{
  line([P(x,y,z),P(xx,yy,z)],deep,width);
  line([P(x,y,z),P(xx,yy,z)],mid,width-.95);
  line([P(x,y,z),P(xx,yy,z)],hot,.85,.84);
 };
 if(k!==2){
   for(let j=-4;j<=4;j++){
    let dist=28*j,m=Math.sqrt(135**2-dist**2);
    street(dist,-m,dist,m,2.4,4);street(-m,dist,m,dist,2.5,4);
   }
 }
 function highrise(x,y,w,d,h,mode=0){
   const cx=rng(Math.round((x+200)*53+(y+200)*7));
   const z=3, bright=mode===1;
   box(x,y,z,w,d,h,bright?url("wall"):url("window"),url("side"),glass,true);
   const floors=Math.floor(h/5.6),cols=Math.max(1,Math.floor(w/5));
   let dots=["","",""];
   for(let i=1;i<=floors;i++){
     const zz=z+h-i*5.4+1;
     if(mode===2){
       line([P(x-w/2,y+d/2,zz),P(x+w/2,y+d/2,zz),P(x+w/2,y-d/2,zz)],i%4===0?hot:glass,1.25,.92);
     }else for(let j=0;j<cols;j++){
       const pos=x-w/2+(j+.5)*w/cols;
       const q=cx(),ch=q<.42?0:q>.86?1:2;
       dots[ch]+="M"+pt(P(pos-1.24,y+d/2,zz))+"l2.32,"+n(2.32*s*v);
     }
   }
   if(mode!==2)dots.forEach((d,i)=>{if(d)out+='<path d="'+d+'" stroke="'+[deep,hot,linecolor][i]+'" stroke-width="1.65" fill="none" opacity="'+(i===0?.38:.95)+'"/>'});
   for(let q=1;q<4;q++){
     const b=y-d/2+d*q/4;
     line([P(x+w/2,b,z+1),P(x+w/2,b,z+h)],q===2?ice:glass,.7,.6)
   }
   line([P(x+w/2,y+d/2,z),P(x+w/2,y+d/2,z+h)],linecolor,.8,.92);
   box(x,y,z+h,w*.68,d*.65,2.4,mid,deep,linecolor);
   if(h>49&&cx()>.38){
    pole(x,y,h+5,11,hot,.85);lamp(...P(x,y,h+16),.9)
   }
 }
 function tree(x,y,h,plum=false){
   const r=rng(Math.round(500+x*29+y*3)),[a,b]=P(x,y,2);
   const colors=plum?["#a44982","#ea78a2","#ffadba","#ffe0cc"]:k===2?["#086675","#009793","#47d5ad","#cdfbe3"]:[deep,mid,mix(mid,ice,.7),linecolor];
   oval(a,b,h*.52,h*.25,nightBlue,.28);
   pole(x,y,2,h*.77,deep,1.4);
   for(let m=0;m<11;m++){
    const rad=(.17+.14*r())*h;
    const xx=a+(r()-.5)*h*.74,yy=b-h*(.34+m*.052+r()*.12);
    oval(xx,yy,rad,rad,colors[Math.min(3,Math.floor(m/3.4+r()*.45))]);
   }
 }
 for(let i=-4;i<=4;i++)for(let j=-4;j<=4;j++){
   let x=i*27,y=j*27,dist=Math.hypot(x,y),rel=y*c+x*s;
   if(dist>125||dist<39)continue;
   let h=(11+rnd()**1.42*72)*Math.max(.15,Math.min(1,(78-rel)/96));
   if(k===1)h*=.63;
   if(k===2)h*=1.15;
   if(k===2&&y>=-26)continue;
   if(k===0&&y>30)continue;
   if(k===1&&rel>28&&Math.abs(x)<58)continue;
   const w=12+rnd()*12,d=12+rnd()*10,mode=Math.floor(rnd()*3);
   if(k===2)box(x,y,2,26,26,2,mid,deep,deckColor);
   if(rnd()>.09)add(x,y,()=>highrise(x,y,w,d,h,mode))
 }
 if(k===0){
   add(-14,-14,()=>{
    box(-14,-14,3,45,41,15,glass,mid,linecolor);
    cyl(-14,-14,18,18,14,url("metal"),hot);
    const [x,y]=P(-14,-14,32);
    const cone=[[x-14,y],[x-8,y-29],[x-4.5,y-77],[x+4.5,y-77],[x+8,y-29],[x+14,y]];
    path(cone,url("metal"));line([[x-11,y],[x-3,y-77]],white,1.35);
    for(let i=0;i<4;i++)cyl(-14,-14,111+i*6,11+(i===1||i===2?5:1),5.8,i===1?url("amber"):url("metal"),i===3?hot:mid);
    cyl(-14,-14,135,5,12,url("amber"),white);
    for(let i=0;i<6;i++)cyl(-14,-14,146+i*6,3-i*.32,6,i%2?white:"#fc8055",white);
    pole(-14,-14,182,9,white,1.4);
    lamp(...P(-14,-14,191),2);
   });
   add(19,-6,()=>highrise(19,-6,25,22,61,2));
   add(-92,36,()=>highrise(-92,36,25,19,46,1));
   add(-18,37,()=>{
    box(-18,37,2,110,25,27,deep,mid,hot);
    for(let i=-5;i<=5;i++)box(i*9-18,48,6,6,4,20,url("wall"),mid,white);
    for(let i=0;i<5;i++)box(-18,26+5*i,29,114,4.7,3,mid,deep,i%2?glass:white,true);
    box(-18,47,17,114,9,2.4,hot,accent,white)
   });
   flush();
   for(let i=-4;i<=4;i++)box(i*24,76,2,4,7,11,mid,deep,linecolor);
   box(0,76,12,219,15,4,deep,mid,glass);
   for(let dy of [70,78,83])line([P(-108,dy,17),P(108,dy,17)],white,1.32);
   for(let i=0;i<4;i++){
     const x=i*42-69;
     box(x,77,18,41,11,9,white,glass,"#effbff",true);
     box(x,83,19.8,41,1,1.5,accent,mid,mid);
     for(let j=-2;j<=2;j++)box(x+j*7,82.6,22,4.8,.4,3,deep,mid,mid)
   }
   path([P(77,83,27),P(91,83,24),P(99,83,18),P(77,83,18)],white);
   path([P(77,83,27),P(77,71,27),P(91,71,24),P(99,71,18),P(99,83,18),P(91,83,24)],glass);
   path([P(83,83,26),P(83,72,26),P(92,72,23),P(92,83,23)],deep);
   lamp(...P(98,82,20),1.3);
   for(let j=-6;j<7;j++)tree(j*13,97+rnd()*10,7+rnd()*8,j%4===0)
 }
 if(k===1){
   add(0,0,()=>{
     box(0,0,3,93,87,7,mid,deep,white);
     box(0,0,10,82,76,6,accent,deep,hot);
     for(let floor=0;floor<5;floor++){
       const ww=66-7.3*floor,z=16+floor*25,d=ww*.85;
       box(0,0,z,ww,d,17,url("amber"),"#d96157","#ffc478",true);
       for(let j=-3;j<=3;j++){
         pole(ww*j/6,d/2+.5,z,17,"#833454",2.3);
         pole(ww/2+.5,d*j/6,z,17,"#702f57",1.85);
       }
       box(0,0,z+2,ww+12,d+12,2,deep,deep,hot);
       const roof=geo(0,0,z+17,ww+26,d+27),ridgetop=geo(0,0,z+29,ww*.54,d*.48);
       for(let j=1;j<=2;j++){
         const e=roof[j],f=roof[j+1],b=ridgetop[j],d1=ridgetop[j+1];
         const knots=[];
         for(let t=0;t<=16;t++){
           const q=t/16;
           knots.push([e[0]+(f[0]-e[0])*q,e[1]+(f[1]-e[1])*q-6*Math.pow(2*q-1,6)]);
         }
         path([...knots,d1,b],j===1?deep:nightBlue);
         for(let t=0;t<=16;t+=2)line([knots[t],[b[0]+(d1[0]-b[0])*t/16,b[1]+(d1[1]-b[1])*t/16]],glass,.78,.53);
         line(knots,hot,1.55);line(knots.map(([a,b])=>[a,b+1.9]),"#fe835e",1.2);
         lamp(...e,.94);
       }
       path(ridgetop,mid);
     }
     pole(0,0,144,47,"#eeae65",2.5);
     for(let i=0;i<9;i++)cyl(0,0,146+i*3.8,6-i*.45,1.25,hot,hot);
     lamp(...P(0,0,191),1.8)
   });
   flush();
   for(let j=0;j<8;j++)box(0,44+6*j,1,29,7,13-j*1.5,deep,mid,mix(glass,white,.52));
   for(const dir of [-1,1])for(let j=0;j<7;j++){
     const t=.13+j*.193;
     tree(dir*Math.cos(t)*107,Math.sin(t)*105,15+rnd()*18,true);
   }
   for(const dir of [-1,1]){
    for(let j=0;j<5;j++){pole(19*dir,56+12*j,2,13,deep,1.6);lamp(...P(19*dir,56+12*j,15),1.9)}
   }
 }
 if(k===2){
   for(let i=-2;i<=2;i++)add(i*25,-21,()=>highrise(i*25,-21,20,18,i===-1?102:35+Math.abs(i)*8,2));
   flush();
   for(let i=-4;i<=4;i++){
    const x=24*i;
    box(x,-4,2,23,13,5,deep,mid,glass);
    tree(x,-5,9+5*rnd())
   }
   const ruby="#f47b53",shade="#ab4e58";
   for(const p of [-1,1])box(p*64,48,2,13,24,25,deckColor,deep,glass);
   for(let j of [40,56]){
    if(j===56){
      box(0,48,25,255,19,4,deep,mid,glass);
      line([P(-127,48,30),P(127,48,30)],white,1.45)
    }
    for(let f of [-1,1]){
      let x=f*64;
      box(x,j,22,5.3,5.3,82,ruby,shade,hot,true);
      if(j===40)for(let q=0;q<3;q++)box(x,48,64+q*16,4,19,4,ruby,shade,hot);
      lamp(...P(x,j,104),1.6)
    }
    for(const [a,b,start,end,sag] of [[-127,-64,30,99,15],[-64,64,99,99,52],[64,127,99,30,15]]){
      const cord=[];
      for(let i=0;i<=32;i++){
        const t=i/32,x=a+t*(b-a),z=start+t*(end-start)-4*sag*t*(1-t);
        cord.push(P(x,j,z));
        if(i%2===0)pole(x,j,29,z-29,linecolor,.82)
      }
      line(cord,ruby,2.4);line(cord,hot,.85);
    }
    line([P(-127,j,31),P(127,j,31)],ruby,2)
   }
   for(let i=-2;i<=2;i++){
     const x=43*i+6;
     box(x,49,30,10,5,3,i%2?hot:white,deep,white);
     lamp(...P(x+5,50,31),.75)
   }
   for(let j=-2;j<=2;j++){
      let x=j*29-7,y=87+14*rnd();
      let [px,py]=P(x,y,3);
      path([[px-11,py-3],[px+10,py+2],[px+6,py+5],[px-9,py]],white);
      path([[px,py-16],[px,py],[px+7,py-1]],linecolor)
   }
 }
 out+='<g class="klelectric">';
 for(let i=0;i<24;i++){
  const [x,y]=theta(143,Math.PI*i/24,3);
  lamp(x,y,i%4===0?1.25:.7,"mist");
 }
 out+='</g>';
 return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 352 320" aria-hidden="true" preserveAspectRatio="xMidYMid meet" stroke-linejoin="round" stroke-linecap="round"><defs>'+defs+'</defs>'+out+'</svg>'
}
