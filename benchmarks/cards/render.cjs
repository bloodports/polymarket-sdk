// Generate outlined campaign artwork from the measured comparison only.
"use strict"
const fs = require("node:fs")
const path = require("node:path")
const {execFileSync} = require("node:child_process")
const ot = require("opentype.js")
const {Resvg} = require("@resvg/resvg-js")
const font = weight => ot.loadSync(path.join(__dirname,
  "node_modules/@ibm/plex-mono/fonts/complete/woff/IBMPlexMono-" + weight + ".woff"))
const regular = font("Regular"), semi = font("SemiBold")
const red = "#DC1F3A", ink = "#090909", light = "#E3E1DD", gray = "#AAAAAA"
const hair = "#363636", rail = "#202020"
const names = ["Blood", "Go", "Rust", "TypeScript", "Python"]
const native = names.slice(0, 3)
const [runtimeFile, buildsFile, destination, assetDir] = process.argv.slice(2)
if (!destination) throw Error("Pass runtime.json, builds.json, destination and optionally the SDK assets folder.")
const read = name => fs.readFileSync(name,"utf8")
const assets = assetDir || path.resolve(__dirname, "../../assets")
const parent = read(path.join(assets, "svg/ecosystem-dark.svg")).split("</desc>")[1].split("</svg>")[0]
const sculpture = fs.readFileSync(path.join(assets, "artwork/sculpture-dark.png")).toString("base64")
const digits = x => +x.toFixed(4)
const color = lang => lang === "Blood" ? red : gray
const attr = text => String(text).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll('"',"&quot;")
const group = (id, content) => '<g id="'+id+'">\n'+content+'\n</g>\n'
const rect = (x,y,w,h,fill) =>
  '<rect x="'+digits(x)+'" y="'+digits(y)+'" width="'+digits(w)+'" height="'+digits(h)+'" fill="'+fill+'"/>\n'
const line = (x,y,w,h=1.6) => rect(x,y,w,h,hair)
const mark = (x,y,r,c) => '<circle cx="'+digits(x)+'" cy="'+digits(y)+'" r="'+r+'" fill="'+c+'"/>\n'

function type(text, x, y, size, fill=light, face=regular, tracking=-.025, right=false, limit=Infinity) {
  const chars = [...text]
  function advance(px) { return px*(chars.length*.6+tracking*(chars.length-1)) }
  if (advance(size)>limit) size *= limit/advance(size)
  let at = x - (right ? advance(size) : 0)
  const glyphs = []
  for (const c of chars) {
    const g = face.charToGlyph(c)
    if (g.index===0) throw Error("Unsupported character "+c)
    if (c!==" ") glyphs.push(g.getPath(at,y,size).toPathData(2))
    at += size*(g.advanceWidth/face.unitsPerEm+tracking)
  }
  return '<path aria-label="'+attr(text)+'" fill="'+fill+'" d="'+glyphs.join("")+'"/>\n'
}

function hero(a,b,sz) {
  return group("masthead", rect(0,0,1024,400,"#000000")+
    '<image x="612" y="-12" width="422" height="422" xlink:href="data:image/png;base64,'+sculpture+'"/>\n'+
    '<g id="lockup" transform="translate(50 45) scale(.61)">'+parent+'</g>\n'+
    type(a,45,207,sz,light,semi,-.061,false,593)+
    type(b,45,311,sz,red,semi,-.061,false,593))
}

function footer(caption) {
  return group("method", line(51,1119,922)+
    type(caption,50,1181,31,gray,regular,-.026,false,925)+
    type("AMD EPYC 9V74 · * community Go SDK",50,1240,27,gray,regular,-.03,false,600)+
    type("bloodports.org",944,1240,31,light,semi,-.028,true)+
    rect(957,1219,13,23,red))
}

function score(name,value,x,end,baseline,sz=31) {
  const isBlood = name==="Blood"
  const tag = name === "Go" ? "Go*" : name
  return type(tag,x,baseline,sz-2,isBlood?light:"#CECECE",isBlood?semi:regular,-.05)+
         type(value,end,baseline,sz,light,semi,-.042,true)
}

function bar(x,y,w,h,name,fraction) {
  if (!(fraction>0 && fraction<=1)) throw Error("Bar ratio outside (0,1]")
  return rect(x,y,w,h,rail) + rect(x,y,w*fraction,h,color(name))
}

function panel(i,key,headline,caption,data,labels,format) {
  const x = i%2===0 ? 51 : 542, y = i<2 ? 0 : 359
  const compiled = labels.length===3, width = compiled?169:147
  const max = Math.max(...labels.map(k=>data[k][key].median))
  const start = x + (compiled?120:172)
  let content = type(headline,x,y+457,compiled?38:36,light,semi,-.04,false,431)+
     type(caption,x,y+495,compiled?27:28,gray,regular,-.035,false,430)
  labels.forEach((name,j)=>{
    const value = data[name][key].median, label = format(value)
    const baseline = y+(compiled?571+72*j:543+46*j)
    const h = compiled?25:20
    content += group(key+"-"+name, bar(start,baseline-(compiled?25:20),width,h,name,value/max)+
      score(name,label,x,x+431,baseline,compiled?35:30))
  })
  return group(key,content)
}

function grid() {
  return line(51,759,922)+line(511.2,439,1.6,289)+line(511.2,799,1.6,289)
}

function memory(data) {
  const max = Math.ceil(Math.max(...names.map(n=>data[n].peak_mib.median))/10)*10
  let body = type("peak RSS",51,460,40,light,semi,-.04)+
     type("full workload · MiB",973,460,29,gray,regular,-.03,true)
  names.forEach((name,i)=>{
    const baseline = 524+50*i, value = data[name].peak_mib.median
    body += group("peak-"+name,bar(285,baseline-25,480,25,name,value/max)+
      score(name,value.toFixed(2),51,973,baseline,35))
  })
  return group("peak-rss",body)
}

function startup(data) {
  const times = names.map(n=>data[n].startup_ms.median)
  const lo = Math.min(-1,Math.floor(Math.log10(Math.min(...times))))
  const hi = Math.max(3,Math.ceil(Math.log10(Math.max(...times))))
  const col = x => 285+(x-lo)*480/(hi-lo)
  let body = type("process startup",51,819,40,light,semi,-.04)+
    type("incl. imports · ms",973,819,29,gray,regular,-.03,true)+
    type("log scale",51,861,23,gray,regular,-.02)
  for(let k=lo;k<=hi;k++) {
    const txt = (10**k).toLocaleString("en-US",{maximumFractionDigits:5})
    body += line(col(k),871,1.35,209)+type(txt,col(k)-txt.length*6.45,861,22,gray,regular,-.015)
  }
  names.forEach((name,i)=>{
    const y = 887+i*47, t = times[i]
    body += group("startup-"+name,line(285,y,480,1.6)+mark(col(Math.log10(t)),y,11.4,color(name))+
      score(name,formatMillis(t),51,973,y+10,35))
  })
  return group("startup",body)
}
function formatMillis(value) {
  const decimalPlaces = value < 100 ? 3 : 2
  return value.toLocaleString("en-US", {minimumFractionDigits:decimalPlaces, maximumFractionDigits:decimalPlaces})
}
function formatRate(v) {
  if (v>=1e6) return (v/1e6).toFixed(2)+"M"
  if (v>=999500) return "1.00M"
  if (v>=100000) return Math.round(v/1e3)+"k"
  if (v>=10000) return (v/1e3).toFixed(1)+"k"
  if (v>=1000) return (v/1e3).toFixed(2)+"k"
  return String(Math.round(v))
}
function write(id,title,details,heading,body,caption) {
  let description=details+". "+caption+". AMD EPYC 9V74. Go uses the community GoPolymarket SDK."
  const svg='<?xml version="1.0" encoding="UTF-8"?>\n'+
    '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '+
    'role="img" width="1024" height="1280" viewBox="0 0 1024 1280">\n'+
    '<title>'+attr(title)+'</title>\n<desc>'+attr(description)+'</desc>\n'+
    heading+rect(0,399,1024,881,ink)+line(0,398.5,1024,1.75)+body+footer(caption)+'</svg>\n'
  const name=path.join(destination,"polymarket-"+id)
  fs.writeFileSync(name+".svg",svg)
  for (const width of [1024,2048]) {
    const image=new Resvg(svg,{fitTo:{mode:"width",value:width}}).render()
    if (image.height!==width*1.25) throw Error("wrong aspect ratio")
    fs.writeFileSync(name+(width===1024?"":"@2x")+".png",image.asPng())
  }
  console.log(name)
}

function description(data,labels,metrics) {
  return metrics.map(([key,name,format])=>name+". "+labels.map(n=>n+" "+format(data[n][key].median)).join(", ")).join(". ")
}

function render(runtime,builds) {
  if(runtime.kind!=="runtime"||builds.kind!=="builds"||runtime.cpu!==builds.cpu||
      !runtime.cpu.includes("AMD EPYC 9V74")||runtime.cpus.length!==1||builds.cpus.length!==2||
      runtime.rounds!==15||builds.rounds!==3) throw Error("Adapt hardware or sampling labels to the inputs")
  const r=runtime.summary,b=builds.summary
  const speed=[
    ["best_bid_ask","best bid + ask","quotes/s"],
    ["last_trade_price","last trade","trade events/s"],
    ["price_change","price change","2 updates · frames/s"],
    ["book","order book","128 levels · books/s"]
  ]
  const dev=[
    ["clean_s","clean build","empty cache · s",v=>v.toFixed(v>=100?1:2)],
    ["unchanged_ms","rebuild","no changes · ms",v=>String(Math.round(v))],
    ["edit_ms","one-line edit","rebuild · ms",v=>Math.round(v).toLocaleString("en-US")],
    ["disk_mib","disk usage","cache + output · MiB",v=>v.toFixed(1)]
  ]
  const median="JSON decoding · offline medians · 15 runs/SDK"
  fs.mkdirSync(destination,{recursive:true})
  write("benchmarks","Polymarket CLOB decoding on one CPU",
    description(r,names,speed.map(([k,t,u])=>[k,t+" in "+u,formatRate])),
    hero("five SDKs.","one CPU.",98),
    grid()+speed.map(([key,title,unit],i)=>panel(i,key,title,unit,r,names,formatRate)).join(""),median)
  write("memory-startup","Polymarket SDK peak memory and startup",
    description(r,names,[["peak_mib","Peak RSS in MiB",v=>v.toFixed(2)],
               ["startup_ms","Startup in milliseconds",formatMillis]]),
    hero("peak memory.","startup time.",82),
    line(51,759,922)+memory(r)+startup(r),"offline medians · 15 runs per SDK per metric")
  write("builds","Polymarket SDK build time and disk usage",
    description(b,native,dev.map(([k,t,u,f])=>[k,t+" in "+u,f])),
    hero("build time.","disk usage.",93),
    grid()+dev.map(([key,title,unit,fmt],i)=>panel(i,key,title,unit,b,native,fmt)).join(""),
    "dev builds · median of 3 trials · 2 CPUs")
}

execFileSync("python3",["-B",path.join(__dirname,"../run.py"),"verify",runtimeFile,buildsFile],{stdio:"inherit"})
render(JSON.parse(read(runtimeFile)), JSON.parse(read(buildsFile)))
