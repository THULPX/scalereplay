import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const nodeModules = process.env.RUNTIME_NODE_MODULES;
const {Presentation,PresentationFile} = await (nodeModules
 ? import(pathToFileURL(path.join(nodeModules,'@oai/artifact-tool/dist/artifact_tool.mjs')))
 : import('@oai/artifact-tool'));
const skill=process.env.PPT_SKILL, root=process.cwd();
const util=await import(pathToFileURL(path.join(skill,'container_tools/artifact_tool_utils.mjs')));
const {defineLayoutSlot,fillLayoutSlot,addSlideNumber}=await import(pathToFileURL(path.join(skill,'container_tools/native_layout_slots.mjs')));
const pres=Presentation.create({slideSize:{width:1280,height:720}});
const font='Microsoft YaHei',fontPolicy={basis:'design',families:[font]};
const ink='#25405A',muted='#49657A',teal='#267467',blue='#437398',purple='#695E91';
const fills=['#E6F0FB','#DDF3EE','#F0ECFA','#FCF1E1','#F2F6F9'],edges=['#9CBEDC','#92C9BF','#BCAEDB','#DDC49F','#C5D5DE'];
const frame=(left,top,width,height)=>({left,top,width,height});
const none={fill:'none',width:0};
const style=(pt,bold=false,color=ink,alignment='left')=>({typeface:font,fontSize:pt+'pt',bold,color,alignment,verticalAlignment:'middle',insets:0,wrap:'square',autoFit:'none'});
const master=pres.masters.add('正文母版'),layout=pres.layouts.add('实验结果');
layout.setParentLayoutId(master.id);
const title=defineLayoutSlot(layout,{name:'Title',index:0,type:'title',position:frame(62,53,1165,59),style:style(29,true)});
const sub=defineLayoutSlot(layout,{name:'Subtitle',index:1,type:'subtitle',position:frame(64,122,1160,48),style:style(16,false,muted)});
addSlideNumber(master,{position:frame(1175,663,48,30),style:style(11,false,muted,'right')});
const coverM=pres.masters.add('封面母版'),cover=pres.layouts.add('学术报告封面');
cover.setParentLayoutId(coverM.id);
const coverT=defineLayoutSlot(cover,{name:'Title',index:0,type:'title',position:frame(75,238,1130,110),style:style(42,true)});
const coverS=defineLayoutSlot(cover,{name:'Subtitle',index:1,type:'subtitle',position:frame(79,375,1110,82),style:style(19,false,muted)});
const sim='https://github.com/tiberiuiancu/Simulon/tree/dc6235cc043a819a82f8d5e47772a7be9beb80cc/experiments/validate_e2e';
const dl='https://github.com/argonne-lcf/dlio_benchmark/tree/6ab539d2ef964a718d8f55980575b7cfce227631';
const ph='https://github.com/QDelta/Phantora/blob/301d9d976a13067cc0f5438912395a11efba5f8e/tests/perfdb/l40s/compute.csv';
const icons='图标来自 Lucide，https://github.com/lucide-icons/lucide';
function notes(s,cues,sources){s.speakerNotes.text=util.makeSpeakerNotesParagraphs({cues,sources})}
function page(t,u,foot){
 const s=pres.slides.add({layoutId:layout.id});s.background.fill='#FFFFFF';fillLayoutSlot(s,title,t);fillLayoutSlot(s,sub,u);
 txt(s,section,64,14,940,32,12,true,accent);txt(s,foot,62,660,1095,32,10.5,false,muted,'left','Source');return s;
}
function txt(s,text,x,y,w,h,pt=17,b=false,c=ink,a='left',name='正文'){
 const sh=s.shapes.add({geometry:'textbox',name,position:frame(x,y,w,h),fill:'none',line:none});sh.text=text;sh.text.style=style(pt,b,c,a);return sh
}
function icon(s,id,x,y,size,col=blue){
 const raw=fs.readFileSync('tools/icons/'+id+'.svg','utf8').replace('currentColor',col).replace('stroke-width="2"','stroke-width="1.55"');
 s.images.add({blob:Buffer.from(raw),contentType:'image/svg+xml',position:frame(x,y,size,size),fit:'contain',alt:id})
}
function box(s,text,x,y,w,h,i=0,ic='',pt=15){
 const sh=s.shapes.add({geometry:'rect',name:text||'模块边界',position:frame(x,y,w,h),fill:fills[i],line:{fill:edges[i],width:1.3,style:'solid'}});
 if(text){sh.text=text;sh.text.style={...style(pt,true,ink,'center'),insets:{left:ic?34:3,top:0,bottom:0,right:3}}}
 if(ic)icon(s,ic,x+13,y+(h-28)/2,28,[blue,teal,purple,'#A27D47',muted][i]);
 return sh
}
function arr(s,a,b,fromSide='right',toSide='left',color='#7392A8',dash=false,elbow=false){
 const k=s.shapes.connect(a,b,{fromSide,toSide,kind:elbow?'elbow':'straight',line:{fill:color,width:2.3,style:dash?'dashed':'solid'},tail:{type:'triangle',width:'med',length:'med'}});k.bringToFront();return k
}
function down(s,a,b,c){arr(s,a,b,'bottom','top',c)}
function head(s,t,x,y,w){return txt(s,t,x,y,w,42,18,true,ink,'left','Panel heading')}
function pair(s,t,body,x,y,w,h=112){head(s,t,x,y,w);txt(s,body,x,y+51,w,h,16,false,muted)}
function table(s,values,x,y,widths,h,pt=15,align=[]){
 const rows=values.length,columns=widths.length;
 const t=s.tables.add({rows,columns,left:x,top:y,width:widths.reduce((a,b)=>a+b),height:h,columnWidths:widths,values});
 t.styleOptions={headerRow:false,bandedRows:false,firstColumn:false};
 for(let i=0;i<rows;i++){
 t.rows[i].height=h/rows;
 for(let j=0;j<columns;j++){
 const c=t.getCell(i,j);c.fill=!i?'#DEECF7':i%2?'#F3F7FA':'#FFFFFF';
 c.margins={left:12,right:12,top:5,bottom:5};c.anchor='center';
 c.text.style=style(pt,!i,!i?ink:j===columns-1?teal:ink,align[j]||(j?'right':'left'));
 }}
 t.borders.assign({style:'solid',width:1.2,fill:'#FFFFFF'});return t
}
const data=f=>JSON.parse(fs.readFileSync('results/'+f,'utf8'));
const csv=f=>{let [a,...rows]=fs.readFileSync('results/'+f,'utf8').trim().split(/\r?\n/).map(x=>x.split(','));return rows.map(r=>Object.fromEntries(a.map((k,i)=>[k,isNaN(+r[i])?r[i]:+r[i]])))};
const A=csv('accuracy.csv'),B=csv('summary.csv'),D=[6,20].map(x=>data('dlio'+x+'/summary.json').metric),P=data('prefetch.json').windows;
const names=['GPT-OSS 双级流水线','Qwen3 32B','GPT-OSS 四级流水线','GPT-OSS 八位浮点'];
const chartSources=[];
function chart(s,cats,series,x,y,w,h,src,format='0.0',max,labels=true){
 const tf={typeface:font,color:ink,fontSize:18};
 const ch=s.charts.add('bar',{position:frame(x,y,w,h),categories:cats,series:series.map(([name,values],i)=>({name,values:values.map(v=>Number(v.toFixed(9))),fill:['#A6C5E6','#84C7B8'][i],valuesFormatCode:format})),barOptions:{direction:'column',grouping:'clustered',gapWidth:65,overlap:0},hasLegend:true,legend:{position:'top',textStyle:tf},xAxis:{textStyle:tf},yAxis:{min:0,max,numberFormatCode:format.includes('%')?'0%':'0',textStyle:tf,majorGridlines:{fill:'#DCE6EE',style:'solid',width:1}},dataLabels:{showValue:labels,showLegendKey:false,showCategoryName:false,showPercent:false,showSeriesName:false,showBubbleSize:false,numberFormatCode:format,numberFormatSourceLinked:false,position:'outEnd',textStyle:{...tf,fontSize:16}},chartFill:'#FFFFFF',plotAreaFill:'#FFFFFF'});
 util.applyPresentationChartFont(ch,{fontFamily:font});chartSources.push(src)
}
const v=f=>data('release/'+f),entries=v('source/summary.json'),io=v('joint/s3/report.json');
const upstream='https://github.com/pytorch/examples/tree/acc295dc7b90714f1bf47f06004fc19a7fe235c4/distributed/ddp-tutorial-series';
const nano='https://github.com/karpathy/nanoGPT/tree/3adf61e154c3fe3fca428ad6bc3818b27a3b8291';
const s3='S3rver 3.7.1，本机回环服务。tools/v2/s3.cjs 和 tools/v2/package-lock.json';
const base='results/release/';
let section='原版架构',accent=blue;
const col=['#D7E9FA','#CFECE5','#E6E1F6','#FAE7CD','#E9EFF5'],pen=[blue,teal,purple,'#916428',muted],pale=['#F0F6FD','#EFF9F6','#F6F3FC','#FFF7EC','#F5F8FB'];
function rect(s,x,y,w,h,fill,edge='none',width=1,n='区域'){
 return s.shapes.add({name:n,geometry:'rect',position:frame(x,y,w,h),fill,line:{fill:edge,width:edge==='none'?0:width,style:'solid'}})}
function wire(s,x,y,X,Y,c='#66859B',end=true,dash=false,weight=2){
 const rev=X<x||Y<y;
 return s.shapes.add({name:'数据连线',geometry:'connector',kind:'straight',position:frame(Math.min(x,X),Math.min(y,Y),Math.abs(X-x),Math.abs(Y-y)),line:{fill:c,width:weight,style:dash?'dashed':'solid'},[rev?'head':'tail']:{type:end?'triangle':'none',width:'med',length:'med'}})}
function label(s,t,x,y,w,h=36,size=14,c=ink,b=true,a='center'){return txt(s,t,x,y,w,h,size,b,c,a)}
function module(s,t,id,x,y,w,h,i=0){
 rect(s,x,y,w,h,col[i],'none',0,t);icon(s,id,x+13,y+(h-27)/2,27,pen[i]);label(s,t,x+44,y,w-49,h,14,ink,true)}
function band(s,t,id,x,y,w,h,i=0){
 rect(s,x,y,w,h,pale[i],edges[i],1,t);icon(s,id,x+17,y+14,28,pen[i]);label(s,t,x+55,y+10,w-65,37,15,pen[i],true,'left')}
function cell(s,t,x,y,w,h,i=0,pt=14){rect(s,x,y,w,h,'#FFFFFF',edges[i],1,t);label(s,t,x,y,w,h,pt,pen[i])}
function item(s,x,y,w,t,body,i=0){
 txt(s,t,x,y,w,42,18,true,pen[i],'left','Panel heading');txt(s,body,x,y+53,w,92,15.5,false,muted).text.style={...style(15.5,false,muted),verticalAlignment:'top'}}
function metric(s,x,y,w,num,cap,i=1){txt(s,num,x,y,w,75,36,true,pen[i]);txt(s,cap,x+1,y+82,w,50,15,false,muted)}
function strip(s,x,y,w,h,cells){
 const sum=cells.reduce((a,b)=>a+b[1],0)
 for(const [t,n,i] of cells){const dx=w*n/sum;rect(s,x,y,dx-2,h,col[i],'none',0,t||'时间片');if(t) label(s,t,x,y,dx-2,h,13,pen[i]);x+=dx}}
let s=pres.slides.add({layoutId:cover.id});s.background.fill='#FFFFFF';
icon(s,'circuit-board',75,95,70,teal);txt(s,'ScaleReplay',168,100,650,60,26,true,teal);
fillLayoutSlot(s,coverT,'无显卡环境下的分布式训练负载仿真');
fillLayoutSlot(s,coverS,'从训练脚本到文件与对象存储回放');
txt(s,'原版与优化版对照实验',80,568,770,45,17,true,blue);
txt(s,'单机验证　　英特尔 i7-11800H　　16 GB 内存',80,618,960,42,13.5,false,muted);
notes(s,['今天讨论如何在没有可用显卡的机器上复查训练节奏和存储压力。我会先展示原版怎样工作，以及它在哪些脚本上停了下来。随后再看优化版如何保留控制流，如何验证每次读写。','实验都在同一台配有 RTX 3050 的笔记本上完成，软件使用纯 CPU 版 PyTorch。模型规模缩小，物理主机始终只有一台。'],['README.md，results/release/verified.json',icons]);
s=page('原版分别加载计算时间轴和文件清单','计算与通信共用一条时间轴。工作进程在阶段边界同步，文件请求由独立的线程池执行。','蓝色表示计算事件，紫色表示控制信号，绿色表示文件请求。');
{
 band(s,'负载描述','layers',62,192,267,414,0);
 module(s,'训练轨迹','file-clock',81,260,228,53,0);
 module(s,'张量形状','blocks',81,326,228,53,0);
 cell(s,'算子耗时表',81,405,228,48,0);
 module(s,'手写文件清单','files',81,518,228,58,1);
 wire(s,195,405,195,380,blue);
 band(s,'单机回放运行时','cpu',400,192,520,414,4);
 module(s,'协调进程与阶段屏障','network',425,254,470,52,2);
 for(const [j,x] of [425,673].entries()){
 rect(s,x,347,222,141,'#FFFFFF',edges[0],1,'工作进程');
 label(s,j?'工作进程乙':'工作进程甲',x,353,222,35,14,blue);
 strip(s,x+14,399,196,30,[['计算',5,0],['通信',4,2],['计算',5,0]]);
 strip(s,x+14,437,196,30,[['通信',4,2],['计算',6,0],['',4,4]]);
 wire(s,x+111,306,x+111,346,purple);wire(s,x+111,488,x+111,518,teal)}
 module(s,'进程内读写线程池','layers',425,519,470,57,1);
 band(s,'本地文件系统','server-nas',991,192,227,414,1);
 icon(s,'database',1067,264,74,teal);label(s,'样本文件',1000,344,209,37,15,teal);
 cell(s,'定长模拟分片',1009,403,191,55,1);cell(s,'重新打开校验',1009,518,191,58,1);
 wire(s,1104,458,1104,517,teal);
 wire(s,309,285,425,285,blue);wire(s,309,352,425,352,blue);wire(s,309,548,425,548,teal);wire(s,895,548,1009,548,teal);
}
notes(s,['左边的训练轨迹可以直接描述计算和通信时间，另一条入口从张量形状查询算子表。两种方式都不启动显卡内核。','中间展开两个工作进程作为示意。每个进程合并自己负责的时间点，阶段切换由协调进程统一下发。下方的读写线程池由各工作进程分别创建，供其内部逻辑进程共享。','训练代码没有自动提供文件清单。用户要另行指定读哪些文件，检查点则由回放器按预定长度生成。'],['scalereplay/capture.py、plan.py 和 runtime.py 的原版路径',ph,icons]);
section='原版原理';
s=page('校准器修正迭代时长，调度器控制事件何时触发','两种误差需要分开测量。预测误差以公开训练记录为基准，回放偏差以计划时间为基准。','时间带取自双级流水线第 4 轮的逻辑进程 0，蓝色表示计算，绿色表示通信。');
{
 const {gunzipSync}=await import('node:zlib');
 const clock=id=>new Map(gunzipSync(fs.readFileSync('results/trials/'+id+'/clock-0.csv.gz')).toString().trim().split(/\r?\n/).slice(1).map(r=>r.split(',').map(Number)));
 const maps=[null,clock('0fe3fc0673fa'),clock('dcbf98c66ecb')];
 const ev=data('gptoss-bf16.plan').lanes['1000'].slice(0,15);
 head(s,'前 15 个事件的时间分布（毫秒）',64,205,706);
 for(let j=0;j<=25;j+=5)label(s,String(j),190+j*20-20,277,40,30,12,muted,false);
 maps.forEach((m,i)=>{const y=321+i*79,at=t=>(m?m.get(t):t)/1e6;
 label(s,['计划时刻','逐段等待','绝对时间'][i],58,y,117,45,14,ink,true,'left');
 for(const [a,b,n] of ev)rect(s,190+at(a)*20,y,(at(b)-at(a))*20,45,n.includes('compute')?'#A5C8EC':'#89CDBF','none',0,'实测事件区间');
 const end=at(ev.at(-1)[1]); label(s,end.toFixed(2),200+end*20,y,73,45,14,i===2?teal:ink,true,'left')})
 item(s,827,213,390,'按配置更新校准系数','积累 3 条记录后，用最近 31 条以内的实测与预测比值取中位数。',2);
 item(s,827,418,390,'按绝对时刻唤醒','每次只等待距离目标时刻剩余的时间。前一次唤醒稍晚，下一次等待就会缩短。',1);
}
notes(s,['校准器接收同一配置的实际训练记录，对整条时间轴做比例缩放。这里把校准窗口限制为三十一条，这次实验每个配置使用十五条。','看左图，目标时长约二十毫秒。逐段等待会把上一次唤醒产生的延迟带到下一段。使用固定起点以后，第十五个边界只晚了约零点三三毫秒。','这能减小调度漂移。若模型本身估错了时间，准时唤醒依然会复现错误的计划。'],['results/gptoss-bf16.plan、results/trials/0fe3fc0673fa 和 dcbf98c66ecb 的 clock-0.csv.gz','scalereplay/plan.py 的 learn 与 runtime.py 的 replay']);
section='原版实验';
s=page('原版校准把四组平均预测误差从 8.38% 降至 4.64%','四种训练配置各用 15 条记录校准、15 条留出评估。慢迭代仍是最大误差来源。','来源为 Simulon 的公开训练记录与首次实验结果。千问三代采用二路张量并行和四级流水线。');
head(s,'留出集平均绝对百分比误差',64,199,730);
chart(s,['四级流水线','双级流水线','千问三代','八位浮点'],[['校准前',[2,0,1,3].map(i=>A[i].raw_mape/100)],['校准后',[2,0,1,3].map(i=>A[i].new_mape/100)]],55,249,722,355,'results/accuracy.csv, raw_mape and new_mape','0.00%',.20);
metric(s,833,203,365,'61.43%','最差单次预测误差',2);
item(s,833,397,374,'计时精度的适用范围','双级和四级流水线各复跑 5 次，回放结束偏差中位数为 0.460 和 0.513 毫秒。',0);
notes(s,['上游双级训练记录包含重复的三段，我们先核对，再保留一个完整的三十条样本块。左图展示相同配置的后续样本，四级流水线改善最明显。','右侧的毫秒数来自本机复跑，只描述按计划唤醒的误差。图上百分比来自公开的显卡集群数据。后面新增的脚本没有对应的独立显卡测量，不能借用这里的精度。'],[sim,'results/accuracy.csv、results/observations.csv、reruns/20261226-122922-544/results/summary.csv']);
s=page('原版仅通过 1 个脚本，手写清单也漏掉了中途存档','8 个入口使用相同参数逐一测试。存储对照单独提供全部读取范围和最后一次存档的大小。','脚本通过条件为源码不变、入口正常退出、时间轴编译成功且工作进程完成回放。');
metric(s,64,196,401,'1 / 8','原版成功转换的脚本数',0);
item(s,64,388,399,'严格查表的限制','只有矩阵投影示例通过。其余入口在参数初始化、设备选择或检查点加载时停止。',0);
head(s,'缩小版语言模型的文件操作',520,197,696);
table(s,[['核对项','原脚本','原版手写清单'],['范围读取','128 次','128 次'],['检查点写入','2 次','1 次'],['匹配原内容的写入','2 次','0 次']],518,261,[276,157,262],255,14);
txt(s,'原版只在末尾生成一个等长的模拟分片。',521,535,686,56,15.5,true,teal);
notes(s,['八个入口中，四个来自公开仓库，另四个是本地功能用例。我们只改启动方式，保留脚本里的设备声明。旧版只接受覆盖表中的签名，遇到其他算子会显式报错。','为了单独评价存储层，即使原版没有跑通训练脚本，仍给它完整的读取清单。全部读取都匹配。但原脚本先后两次写同一条路径，原版只生成一个定长分片，内容和两次写入都不同。'],[base+'compatibility.csv、joint/compare.json、joint/manual.plan',nano,upstream]);

section='优化版架构';accent=teal;
s=page('优化版把算子与存储请求放进同一份回放计划','采集阶段保留张量数值和控制分支。回放阶段为每个逻辑进程维护独立时钟与读写顺序。','蓝色表示计算，绿色表示读写，紫色表示同步与校准。虚线表示校准参数。');
{
 band(s,'源码采集进程','code-xml',62,185,306,436,0);
 module(s,'原始训练脚本','file-code',82,246,266,52,0);
 wire(s,215,298,215,329,blue);
 rect(s,81,330,268,178,'#FFFFFF',edges[0],1,'运行时适配层');
 label(s,'运行时适配层',90,340,250,34,15,blue);
 cell(s,'设备映射',94,385,113,43,0,13);cell(s,'梯度同步',221,385,113,43,2,13);
 cell(s,'算子跟踪',94,448,113,43,0,13);cell(s,'读写采集',221,448,113,43,1,13);
 wire(s,150,508,150,545,blue);wire(s,278,508,278,545,teal);
 module(s,'统一回放计划','file-stack',82,546,266,54,2);
 band(s,'分布式回放运行时','network',421,185,485,436,4);
 module(s,'协调进程与启动屏障','server-cog',441,246,445,52,2);
 for(let j=0;j<2;j++){
 const x=441+j*233;
 wire(s,x+106,298,x+106,329,purple);
 rect(s,x,330,212,178,'#FFFFFF',edges[0],1,'工作进程内部');
 label(s,'工作进程'+(j?'乙':'甲'),x,339,212,32,14,ink);
 strip(s,x+12,382,188,31,[['算子',5,0],['读取',5,1],['算子',5,0]]);
 strip(s,x+12,423,188,31,[['读取',4,1],['计算',7,0],['写入',4,1]]);
 label(s,'独立时钟',x+4,463,204,34,13,purple);
 wire(s,x+106,546,x+106,509,purple)}
 module(s,'逻辑编号分配与计划校验','combine',441,546,445,54,2);
 wire(s,348,573,441,573,purple);
 band(s,'校准参数','sliders-horizontal',958,185,260,132,2);
 cell(s,'实测与预测的比值',974,246,228,49,2,13);
 wire(s,974,271,886,271,purple,true,true);
 band(s,'存储后端','database',958,348,260,273,1);
 module(s,'本地文件','folder-open',975,410,225,48,1);
 module(s,'对象存储','cloud',975,474,225,48,1);
 module(s,'请求与摘要日志','file-check',975,550,225,48,4);
 wire(s,886,434,975,434,teal);
 wire(s,886,492,975,492,teal);
 wire(s,1087,522,1087,549,teal);
}
notes(s,['左栏是采集时真正执行的程序。设备映射把受支持的显卡设备参数转换到处理器，双进程训练用 Gloo 完成实际梯度同步。算子事件和文件请求以同一条逻辑时钟标记。','中间是后续回放的工作进程。每个进程维护多条时间线，遇到阻塞读写时只推迟相关逻辑进程。右边展示两种可选存储后端。','顶端的校准参数来自外部实测，编译时应用于计算时间轴。文件读写按本次实际用时计入。协调进程负责计划校验和同步，不参与模型运算。'],['scalereplay/bridge.py、convert.py、runtime.py、storage.py',icons]);
section='优化版原理';
s=page('数值采集让原脚本保留反向传播和动态分支','启动器在独立进程中映射设备。采集时用处理器执行算子，回放时按计划等待。','示意取自 PyTorch 官方双进程训练示例与本地动态路由用例。');
{
 band(s,'双进程训练','network',64,196,674,401,0);
 for(let j=0;j<2;j++){
 const x=90+j*326;
 rect(s,x,259,295,213,'#FFFFFF',edges[0],1,'训练进程');
 label(s,'训练进程 '+j,x,270,295,38,16,blue);
 module(s,'本地数据分片','files',x+16,320,263,51,0);
 module(s,'前向与反向传播','activity',x+16,396,263,51,1);
 wire(s,x+148,371,x+148,395,teal);
 wire(s,x+130,472,x+130,514,purple);
 wire(s,x+165,514,x+165,472,purple)}
 module(s,'处理器通信组　　梯度归约与广播','waypoints',90,515,621,57,2);
 item(s,792,202,415,'保留张量数值','路由示例按实际得分选择专家。采集器跟随程序执行的分支，记录本次调用。',1);
 item(s,792,404,415,'区分查表和估算','命中计时表时使用记录值。其余事件按启动开销和数据量估算，矩阵乘还计入运算量。',2)
}
notes(s,['原版用元张量传播形状，无法从张量值判断分支。这里改为一次受控的处理器数值执行，能保留真实的判断和梯度。代价是采集需要足够内存，大模型可能要先缩小参数。','在官方双进程用例里，两个进程各记录到八次梯度归约。回放时只模拟通信耗时，不会再发送梯度。对没有对应计时的算子，估算参数可配置，输出也标记了时间来源。'],[upstream,'results/release/source/ddp/bridge/rank0.json 和 rank1.json、examples/v2/routing.py',icons]);
s=page('存储链路保留读取范围、写入内容和先后依赖','检查点用独立目录保存。后续读取优先访问本轮写入的版本，原输入文件保持不变。','对象存储实验使用独立服务进程、回环网络和本机文件目录。图中箭头表示数据与控制信号方向。');
{
 band(s,'请求记录','file-stack',64,186,273,430,1);
 const fields=['计划时刻','逻辑进程与序号','字节数与摘要','路径与偏移量'];
 fields.forEach((k,j)=>cell(s,k,83,247+j*55,235,43,1,13.5));
 module(s,'检查点原始字节','file-box',83,531,235,58,3);
 band(s,'工作进程','server',394,186,377,430,4);
 module(s,'逻辑时钟','clock-3',416,247,333,47,2);
 strip(s,416,316,333,39,[['计算',4,0],['阻塞读写',7,1],['后续计算',6,0]]);
 cell(s,'当前版本索引',416,393,333,50,1);
 wire(s,562,355,562,392,teal);
 module(s,'文件读写','folder-open',416,514,146,61,1,13);
 module(s,'共享连接池','network',594,514,155,61,0);
 wire(s,489,443,489,513,teal);wire(s,670,443,670,513,blue);
 wire(s,318,270,416,270,purple);wire(s,318,418,416,418,teal);wire(s,318,559,416,559,'#AA8658');
 band(s,'对象服务进程','cloud',857,186,358,283,0);
 module(s,'范围读取与对象写入','hard-drive-download',878,247,316,50,0);
 module(s,'服务端请求日志','file-check',878,327,316,48,4);
 module(s,'文件后端','server-nas',878,398,316,48,1);
 wire(s,1036,297,1036,326,blue);wire(s,1036,375,1036,397,teal);
 wire(s,749,544,815,544,blue,false);wire(s,815,544,815,516,blue,false);wire(s,815,478,815,272,blue,false);wire(s,815,272,877,272,blue);
 label(s,'回环网络',774,477,81,40,12,blue);
 module(s,'操作系统与本机磁盘','hard-drive',857,536,358,63,1);
 wire(s,1035,446,1035,535,teal);
 wire(s,489,575,489,636,teal,false);wire(s,489,636,937,636,teal,false);wire(s,937,636,937,599,teal);
}
notes(s,['左侧每条记录都有请求次序、文件位置、长度、摘要和时间。遇到保存模型的调用，采集器还会保留原始字节。写入时使用独立位置，后续读取能找到最新版本。','中间的工作进程按顺序等待每个请求完成，把实际等待时间加入后续事件。下方两条路径分别对应本地文件和对象接口。对象服务通过回环网络传输数据，把对象保存到本地目录。新版每个进程可以共享同一个客户端，线程各自保存请求编号。','核验时把服务端方法、路径、范围、状态码和字节数与独立客户端对齐。采集对象是应用层逻辑读取，内存映射在操作系统里可能只是一次缓存访问。'],['scalereplay/storage.py、bridge.py、bench_reference.py',s3,icons]);
section='优化版实验';
s=page('新版完成全部 8 个入口的转换与回放','4 个开源入口和 4 个本地用例均保持源码不变。每个入口生成 40 条逻辑时间线，由 2 个进程回放。','来源为逐入口退出码、源文件摘要及运行日志。事件数按采集阶段统计，复制前合计 16,209 个。');
{
const cases=['single','ddp','train','sample','projection','vision','routing','decode'];
const labels=['官方单进程训练','官方双进程训练','小型语言模型训练','语言模型采样','矩阵投影','卷积网络训练','动态专家路由','键值缓存解码'];
table(s,[['负载入口','原版','优化版','计时事件'],...cases.map((k,j)=>[labels[j],k==='projection'?'通过':'停止','通过',entries.find(x=>x.case===k&&x.mode==='bridge').events.toLocaleString('en-US')])],63,190,[264,125,127,149],426,13.5);
metric(s,793,191,417,'32 / 16,209','精确命中公开计时表的事件',2);
item(s,793,390,417,'其余 16,177 个事件使用估算','这组测试验证脚本能否运行。新增负载的显卡时序精度仍需独立实测。',1)}
notes(s,['上面四行来自 PyTorch 官方示例和 nanoGPT。我们使用同一份缩小配置，关闭 nanoGPT 编译并使用本地合成语料。下面四行覆盖矩阵投影、卷积反向传播、动态路由和键值缓存。','实际捕获了一百二十五种事件名称。精确查表的三十二条都来自矩阵投影。其余时间是模型估算，不能从八项通过推断对任意程序的兼容率。'],[upstream,nano,base+'compatibility.csv、verified.json、joint/local.json',ph]);
s=page('两次检查点写入都保留了原始内容和位置','对照同一份 nanoGPT 训练记录。原版拿到完整的读取清单，优化版从脚本运行中采集请求。','绿色表示范围读取，浅橙色表示检查点写入。横轴按应用请求次序排列，不表示耗时。');
{
const cap=v('source/train/bridge/rank0.json').io;
const old=Array.from({length:129},(_,i)=>({op:i===128?'write':'read'}));
const newLog=v('storage/'+v('storage/report.json').base+'/pool0.json').log;
const lanes=[cap,old,newLog];
for(const [i,rs] of lanes.entries()){
 const y=248+78*i;
 label(s,['原脚本','原版','优化版'][i],64,y,119,43,15,ink,true,'left');
 for(let j=0;j<rs.length;j++){
 const write=rs[j].op==='write';
 rect(s,197+j*7.6,y,write?7.6:6.65,43,write?'#E7AB61':'#A9DCD0','none',0,write?'检查点':'范围读取')}
}
for(const [j,k] of [[80,'第 81 次'],[121,'第 122 次']]){
 const x=197+j*7.6+3.8;
 label(s,k,x-64,174,128,37,14,'#93652C');wire(s,x,210,x,246,'#B58A55')}
txt(s,'128 次读取共 8,192 字节。两次写入共 2,548,152 字节，回放后重新读取最终检查点并核对摘要。',65,507,1146,84,16.5,true,teal)
}
notes(s,['一条竖线代表一次请求。两次写入发生在第八十一和第一百二十二个位置，写到相同路径。新版记录每个版本的原始字节，依次回放。','旧版读到的内容正确，但写入发生在全部读取结束后，内容也不同。新版除了核对每次写入，还重新读取了最终对象。','训练输入使用合成数据，单次切片仅六十四字节。这个例子能测试非连续小范围访问及覆盖写，不能外推到数百吉字节的生产检查点。'],[base+'source/train/bridge/rank0.json、joint/compare.json、storage/report.json']);

s=page('回放与直连的请求逐条匹配，读取尾延迟高出 0.20 毫秒','两种客户端按相同顺序访问同一个本机对象服务。每轮 128 次读取、2 次写入，共轮换 8 轮。','将输出目录中的轮次前缀对齐后，逐条比较方法、对象名、范围、字节数、状态码及顺序。');
{
 const ref=v('reference/report.json'),order=['disk','direct','resolve','replay'];
 head(s,'读取延迟分布（毫秒）',63,189,714);
 chart(s,['本地文件','客户端直连','逐次解析路径','优化版回放'],[['中位数',order.map(m=>ref.summary[m].p50)],['第 95 百分位',order.map(m=>ref.summary[m].p95)]],53,243,702,368,base+'reference/report.json, summary.p50 and summary.p95','0.00',3);
 metric(s,799,196,408,'1,040 / 1,040','与直连一致的服务端请求',1);
 item(s,799,382,414,'每轮回放多用 18.83 毫秒','直连用时 227.81 毫秒，回放用时 246.65 毫秒。去掉多余的路径解析后，回放耗时下降 20.9%。',0);
}
notes(s,['基准客户端直接调用对象服务，回放器和它使用同一份访问序列。每轮对一百二十八次读取求中位数和第九十五百分位，再对八轮统计量取中位数。右侧整轮还包含两次写入。','从左向右，直接访问文件只用零点四七毫秒就覆盖了百分之九十五的读取。经过对象服务，直连为一点八三毫秒，回放为二点零三毫秒，后者高约百分之十一。','对象名按路径片段做检查，避免每次读取都查询本机文件系统。与保留这次查询的实现相比，整轮从三百一十一点九七降至二百四十六点六五毫秒。服务端逐条相符只证明本机协议层的一致性。'],[base+'reference.csv、reference/report.json、bench_reference.py',s3]);
s=page('复用客户端后，每轮连接数从 130 降至 1','另做 5 轮对照，分别测试客户端复用、服务端延迟和临时故障。每轮均核对 130 次成功请求。','耗时单位为毫秒，表中为 5 轮中位数。重建客户端还包含初始化成本，差值不能全部归因于网络连接。');
{
const a=v('storage/report.json').summary;
table(s,[['实验条件','连接数','重试次数','读取第 95 百分位','整轮耗时'],...['fresh','pool','lag','retry'].map((k,i)=>[['每次重建客户端','复用客户端','服务端延迟 2 毫秒','注入 4 次临时故障'][i],String(a[k].connections),String(a[k].retries),a[k].read_p95.toFixed(2),a[k].ms.toFixed(2)])],64,192,[320,148,164,273,240],270,15);
item(s,65,489,541,'20 次临时错误均在重试后恢复','关闭重试后，同类错误传给调用方。每轮正常结束后都能读回最后一次检查点。',1);
item(s,678,489,523,'延迟受系统调度影响','设定等待 2 毫秒，读取尾延迟达 16.45 毫秒。系统唤醒也会引入等待。',3);
}
notes(s,['这里是单独的压力实验，和前一页的八轮直连对照分开统计。每次都新建客户端会重复支付初始化代价。复用以后，每轮使用一条连接，整轮耗时从三点二四秒降到约零点二八秒。','每轮让四个指定请求首次返回五零三，五轮共二十次。每次都能看到服务端失败记录和后续成功记录。关闭重试时也确认了错误能传回，避免把失败吞掉。','延迟实验设置的是最短等待时间，实测包含运行环境唤醒和请求处理。这里没有模拟跨机拥塞或生产对象系统的副本写入。'],[base+'storage.csv、storage/report.json、bench_storage.py',s3]);
s=page('提前创建客户端，首请求偏差从 537 毫秒降至 2 毫秒','4 个逻辑进程共用 2 个工作进程。客户端在同步前完成初始化，5 组交替实验共核对 5,200 次请求。','时间带取自提前初始化的第 3 轮。横轴为各工作进程启动后的时间，绿色为读取区间，橙色为写入。');
{
const report=v('startup/report.json'),log=[0,1].flatMap(i=>v('startup/'+report.example+'/io-'+i+'.json'));
const end=Math.ceil(Math.max(...log.map(e=>e.end_ns/1e6))/100)*100;
head(s,'四路并发读写（毫秒）',64,198,666);
for(let j=0;j<=4;j++)label(s,String(j*end/4),164+134*j-28,267,56,30,12,muted,false);
for(let i=0;i<4;i++){
 const lane=log.filter(x=>x.rank===i),y=311+i*68;
 label(s,'进程 '+i,64,y,90,38,14,ink,true,'left');
 rect(s,164,y,536,38,'#F1F5F9');
 for(const [a,b] of [[0,79],[80,80],[81,120],[121,121],[122,129]]){
 const start=lane[a].begin_ns/1e6,endMs=lane[b].end_ns/1e6;
 rect(s,164+536*start/end,y,536*(endMs-start)/end,38,a===b?'#E5AA63':'#92D1C0','none',0,'读写区间')}
}
const [lazy,warm]=report.summary;
head(s,'各阶段用时（毫秒）',758,198,457);
table(s,[['测量项','按需创建','提前创建'],...['start_ms','replay_ms','total_ms'].map((k,i)=>[['首请求偏差','回放阶段','含初始化总计'][i],lazy[k].toFixed(2),warm[k].toFixed(2)])],755,267,[182,139,139],212,13.5);
txt(s,'含初始化的总耗时增加约 6 毫秒。改进主要体现在首请求更准时。',758,506,457,96,15.5,true,teal)
}
notes(s,['左侧按相邻的同类请求合并成区间，保留两次检查点写入的实际位置。各行使用工作进程自己的时间原点，不能据此推算跨主机的时钟差。','右侧首请求偏差是实际发出时间减去计划时间，先在四条时间线间取中位数，再对五轮取中位数。按需创建时，第一条请求要等待客户端初始化。提前创建后，偏差降到两毫秒。','最后一行把进程启动和初始化算回来。总时长没有下降，提前创建改善的是时间对齐。'],[base+'startup.csv、startup/report.json、startup/example.json、bench_startup.py']);
s=page('40 条逻辑时间线由 2 个工作进程回放，私有内存减少 95%','固定计算轨迹、160 次文件读取和 40 个检查点，只改变工作进程数。每组轮换 5 次，表中为中位数。','内存取工作进程阶段末的独占内存之和，单位为二进制兆字节。耗时单位为毫秒。未计协调进程与峰值。');
{
const a=v('scale/summary.json');
table(s,[['工作进程','每进程负载数','私有内存','读取耗时','回放耗时','含启动总耗时'],...a.map(r=>[String(r.workers),String(r.fold),r.uss_mib.toFixed(2),r.read_ms.toFixed(2),r.wall_ms.toFixed(2),r.total_ms.toFixed(2)])],64,192,[170,195,172,176,183,253],239,15);
item(s,65,467,535,'进程数缩至二十分之一','回放耗时从 837.54 降至 826.85 毫秒。读取阶段从 16.89 增至 21.55 毫秒，并发能力仍有限。',1);
item(s,675,467,539,'验证范围限于一台笔记本','进程复用减少了启动和内存开销。物理主机能否同比缩减，仍要在多机共享存储上验证。',2);
}
notes(s,['这组实验用公开训练轨迹中的八条时间线各复制五份。每轮读取约四十二兆字节样本，每个逻辑进程写入并恢复一个二百五十六千字节的模拟检查点。表中的耗时都以毫秒计。','工作进程从四十个减到两个，阶段末的独占内存从五百点一二降到二十五点一兆字节。回放部分耗时接近，包含启动的总时间从一点六七秒降至零点九九秒。减少进程也让文件读取阶段变慢。','总结来看，八个测试入口可以保持源码不变，选定的对象请求能在本机逐条对齐。任意显卡扩展、生产存储尾延迟和二十分之一规模的真实集群仍缺少验证。'],[base+'scale.csv、scale/summary.json、bench_scale.py',sim,dl]);

s=page('40 路并发回放时，共享对象客户端让总耗时下降 39%','同一份训练记录复制 40 份，分给 2 个工作进程。每进程 20 个线程，比较各自创建客户端和进程内共享。','每种配置运行 3 轮，表中为中位数。左图取共享客户端第 2 轮，按逻辑进程编号排列，每行标出两次写入。');
{
const combined=v('combined/report.json'),trial=combined.rows.find(r=>r.rep===1&&r.shared);
const logs=[0,1].flatMap(i=>v('combined/'+trial.id+'/io-'+i+'.json'));
head(s,'40 路对象读写时间带（秒）',63,180,522);
const end=3.5;
for(let j=0;j<=3;j++)label(s,String(j),134+124*j-18,229,36,31,12,muted,false);
for(let i=0;i<40;i++){
 const lane=logs.filter(x=>x.rank===i),y=266+i*8.3;
 if(i%10===0||i===39)label(s,String(i),62,y-11,51,29,12,muted,false,'right');
 const pos=n=>134+n/1e9*124;
 rect(s,pos(lane[0].begin_ns),y,pos(lane.at(-1).end_ns)-pos(lane[0].begin_ns),6.7,i%2?'#A2D8CB':'#B4D0EB','none',0,'逻辑进程 '+i);
 for(const e of lane.filter(r=>r.op==='write'))rect(s,pos(e.begin_ns),y,pos(e.end_ns)-pos(e.begin_ns),6.7,'#E7AD67','none',0,'检查点写入');
}
txt(s,'蓝色和绿色区分工作进程，橙色为检查点写入。',64,604,540,36,12,false,muted);
head(s,'每轮 5,120 次范围读取、80 次写入',634,180,582);
table(s,[['指标','独立客户端','共享客户端'],...['total_ms','wall_ms','p95','uss_mib'].map((k,j)=>[['含启动总耗时（秒）','回放耗时（秒）','读取尾延迟（毫秒）','私有内存（兆字节）'][j],...combined.summary.map(x=>(x[k]/(j<2?1000:1)).toFixed(2))])],632,239,[251,165,166],244,14);
txt(s,'6 轮共核对 31,200 次请求。另行读回的 240 个最终检查点全部通过摘要校验。',636,506,575,96,16.5,true,teal);
}
notes(s,['最后把两项改动合在一起测试。单机用两个进程回放四十份训练轨迹，每个进程维护二十条逻辑时间线。每个逻辑进程对同一条路径先后写入两份检查点。橙色是实际写入时间，各工作进程取自己的起点。','两组都提前初始化。进程内共享客户端将阶段末的独占内存从四百三十五点四五降到九十九点六零个二进制兆字节。含启动总耗时减少约百分之三十九，回放阶段减少约百分之九。表中尾延迟指读取第九十五百分位。','服务端逐条核对顺序、方法、路径、范围、状态和字节数。每轮额外读回四十个最终检查点，这段核验时间单独计算。这里证明的是单机进程复用和本地对象协议回放。对任意程序、跨机存储和显卡时序的判断还需要对应环境的实测。'],[base+'combined.csv、combined/report.json、combined 下的服务端请求日志、bench_combined.py',s3]);

const tmp=path.join(root,'.build'),candidatePath=path.join(tmp,'v2candidate.pptx');
fs.mkdirSync(tmp,{recursive:true});
await (await PresentationFile.exportPptx(pres)).save(candidatePath);
fs.writeFileSync(path.join(tmp,'v2sources.json'),JSON.stringify(chartSources));
console.log('exported',pres.slides.items.length);


const tables=[5,9,12,13,14,15],graphs=[4,11],deckName=process.env.DECK_NAME||'ScaleReplay_V2';
const finalPath=path.join(root,'ppt',deckName+'.pptx');
await util.finalizePresentation({
workspaceDir:root,candidatePath,finalPath,pythonExecutable:process.env.PPT_PYTHON || 'python',
integrityValidatorPath:path.join(skill,'container_tools/inspect_presentation_package_integrity.py'),
layoutValidatorPath:path.join(skill,'container_tools/inspect_presentation_layout_geometry.py'),
layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-bullet-geometry',...tables.flatMap(n=>['--require-native-table-slide',String(n)])],
fontPolicy,requiredNativeTableOwnerSlides:tables,requiredNativeChartOwnerSlides:graphs,
chartSources:Object.fromEntries(chartSources.map((source,i)=>['ppt/slides/charts/chart'+(i+1)+'.xml',source])),
materializeLiteralChartWorkbooks:true,verifyArtifactToolImport:true,receiptPath:path.join(tmp,deckName+'.validation.json')});
