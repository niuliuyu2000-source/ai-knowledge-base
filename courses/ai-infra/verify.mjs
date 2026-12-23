// Run with Node.js 18+ from any directory. No packages, downloads or browser needed.
// Use --write to regenerate the Markdown reference from the standalone book.
import assert from 'node:assert/strict';
import {readFileSync, writeFileSync} from 'node:fs';
import {Script, runInNewContext} from 'node:vm';
const book = new URL('index.html', import.meta.url);
const target = new URL('reference.md', import.meta.url);
const load = file => readFileSync(file, 'utf8').replaceAll('\r\n','\n');
const html = load(book);
const script = html.split('<script>')[1].split('</script>')[0];
new Script(script);
const end = script.indexOf("$('allChapters').onclick=");
assert.ok(end > 0);
const data = runInNewContext(script.slice(0,end) +
  '\n;({books,tests,partRows,lexicon,formulas,library,kvBytes,onePort,percentile,schedule,replay})',
  Object.create(null),{timeout:3000});
const {books,tests,partRows,lexicon,formulas,library,kvBytes,onePort,percentile,schedule,replay}=data;
const ids=[1,2,3,4,5,6,7,8];
const set=new Set();
let cases=0;
for(const c of ids) {
  assert.equal(partRows[c].length,8);
  assert.equal(tests[c].length,5);
  for(const [q,answers,key,feedback,step] of tests[c]){
    assert.ok(q && answers.length===3 && answers[key] && feedback.length===3 && step>=0 && step<7);
  }
  for(const [title,url,why] of library[c])assert.ok(title && why && new URL(url).protocol==='https:');
  for(const lab of (books[c].labs||[])){
    const choices=lab.fields.map(f=>f.items?f.items.map((_,i)=>i):[f.min,f.start,f.max]);
    function visit(args){
      if(args.length < choices.length){
        for(const v of choices[args.length])visit([...args,v]);
        return;
      }
      const raw=lab.show(...args);
      const [diagram,stats,answer,formula]=raw;
      const label=c+' '+lab.name+' '+args;
      assert.ok(diagram && Array.isArray(stats) && stats.every(e=>e.length===3) && answer && formula && raw.length===4,label);
      assert.doesNotMatch(JSON.stringify(raw),/NaN|undefined|Infinity|\[object|null/,label);
      assert.doesNotMatch(diagram,/width:-/,label);
      cases++;
    }
    visit([]);
  }
}
for(const t of lexicon){
  assert.ok(partRows[t.c]?.[t.p-1]&&t.zh&&t.en&&t.definition);
  assert.ok(!set.has(t.zh),t.zh);
  set.add(t.zh);
}
for(const [at,term,math,example] of formulas)
  assert.ok(partRows[+at[0]]?.[+at[1]-1]&&term&&math&&example);
// Independent examples, including two shared-port results in demos/kv-coflow.
const demo=(n,k,...args)=>books[n].labs[k-1].show(...args);
assert.equal(kvBytes(4096),512*1024**2);
assert.equal(kvBytes(4096,32),2*1024**3);
assert.equal(demo(2,5,1,1)[1][0][1],1);
assert.equal(demo(2,6,1)[1][1][1],'25%');
assert.equal(demo(3,5,10,2,100)[1][1][1],5);
assert.equal(demo(4,4,9,1)[1][1][1],3);
assert.equal(demo(4,6,7,1)[1][1][1],12);
assert.equal(schedule([4,1,2,2],2,0).trace.length,6);
assert.equal(schedule([4,1,2,2],2,1).trace.length,5);
assert.equal(demo(5,3,4096,0,0)[1][1][1],53.69);
assert.equal(demo(5,4,2,80,40)[1][0][1],30);
assert.equal(demo(5,5,1,40)[1][0][1],100);
assert.equal(demo(5,6,0,6,50)[1][0][1],24);
assert.equal(demo(6,3,0,80,0.5)[1][0][1],50);
assert.equal(demo(6,5,3,5,4)[1][0][1],20);
assert.equal(demo(7,2,10)[1][2][1],14);
for(const mode of [1,2]){
  const r=onePort([1,5,2,2],mode);
  assert.equal(r.order.length,10);
  assert.equal((r.cct[0]+r.cct[1])*4,mode===1?60:56);
}
assert.equal(demo(7,4,1,0)[1][0][1],12);
assert.equal(demo(7,4,1,1)[1][0][1],16);
assert.equal(demo(7,7,1,25)[1][1][1],35);
assert.equal(percentile([...Array(99).fill(100),900],99),100);
assert.equal(demo(8,3,1,20,5)[1][2][1],7.5);
assert.equal(demo(8,4,40)[1][2][1],45);
assert.equal(demo(8,5,80,50,2)[1][1][1],110);
const co=replay(30,2,20,150,40),pd=replay(30,1,20,150,40);
assert.equal(co.good,100);
assert.equal(co.span,3000);
assert.equal(pd.good,35);
assert.equal(pd.span,3070);
assert.equal(pd.stall,75);
for(const p of [1,2])for(const gap of [15,25,30,60,80])for(const tx of [0,20,60]){
  const r=replay(gap,p,tx,150,40);
  assert.equal(r.rows.length,100);
  r.rows.forEach((x,i)=>{
    assert.equal(x.end-i*gap,x.ttft+x.itl+(x.out-2)*5);
    assert.ok(x.itl>=5 && x.ttft>0);
  });
}
function md(){
 const lines=['# AI 基础设施速查表','',
 '[互动课程与下载](README.md) · [常用公式](#equations) · [公开资料](#sources)','',
 '共 '+lexicon.length+' 个词条和 '+formulas.length+' 条算式。可用 Ctrl + F 或浏览器的页面查找，输入中文、英文或缩写。位置 **5.3** 表示第 5 课第 3 步。离线课件里按 **/** 打开查词，点检索结果即可前往对应实验。','',
 '## 按问题查找','',
 '| 你想知道什么 | 去哪里看 |','| --- | --- |'];
 const questions=['AI 怎样开始回答，TTFT 和 TPOT 有什么区别？','注意力怎样打分，为什么能共享 KV？','显存够不够，怎么算带宽和算力？','怎样安排多个请求和管理缓存块？','PD 为什么分开，交接成本怎么算？','PCIe、NVLink、RDMA、RoCE 分别做什么？','为什么平均单流用时和整组等待可能不同？','怎样看长尾、吞吐、达标率和成本？'];
 for(const c of ids)lines.push('| '+questions[c-1]+' | [第 '+c+' 课 · '+books[c].title+'](#course-'+c+') |');
 lines.push('','## 容易混淆的概念','',
  '- **输入长和输出长**。前者通常增加预填充和初始缓存，后者增加逐步生成轮次。长输入也会增大后续读取量。',
  '- **权重和 KV**。一份权重可服务许多请求，KV 取决于具体上下文。命中的相同前缀可能共享。',
  '- **GB 与 GiB**。1 GB 是十亿字节，1 GiB 是 1,073,741,824 字节。Gb/s 用小写 b 表示每秒比特数。',
  '- **并发与批量**。10 个请求在系统里，可能只有 4 个进入本轮，另 6 个还在等待或做其他工作。',
  '- **PD 与 PP**。前者按处理输入或继续生成分工，后者按模型层分工，可以组合使用。',
  '- **Flow 与 Coflow**。一个关注单路传输，一个按应用依赖把多路放在一起。CCT 从组就绪算到最后一份必需数据可用。',
  '- **P99 和最大值**。最近秩法下，100 个样本的 P99 是第 99 项，最大值是第 100 项。',
  '- **吞吐与达标速率**。同一窗口内，完成 100 条但只有 70 条同时满足条件时，两种请求速率的分子分别为 100 和 70。',
  '','<a id="equations"></a>','','## 常用公式','',
  '算例采用课程的简化条件。换算前先统一单位，计时前先约定起点与终点。','',
  '| 位置 | 计算对象 | 算法 | 代入示例 |','| --- | --- | --- | --- |');
 for(const [at,n,e,x] of formulas)lines.push('| '+at[0]+'.'+at[1]+' | '+n+' | '+e+' | '+x+' |');
 for(const c of ids){
   const rows=lexicon.filter(t=>t.c===c);
   lines.push('','<a id="course-'+c+'"></a>','','## 第 '+c+' 课　'+books[c].title,'',
    rows.length+' 个词条 · [回到问题目录](#按问题查找) · [本课资料](#reading-'+c+')','',
    '| 位置 | 中文 | 英文与缩写 | 怎样理解 |','| --- | --- | --- | --- |');
   for(const t of rows)lines.push('| '+c+'.'+t.p+' | **'+t.zh+'** | '+t.en+' | '+t.definition+' |');
 }
 lines.push('','<a id="sources"></a>','','## 公开资料','',
 '以下是各课的概念与方法来源。计算示例、负载分布和测验为课程自拟，无需按文献中的设备配置运行。');
 for(const c of ids){
   lines.push('','<a id="reading-'+c+'"></a>','','### 第 '+c+' 课　'+books[c].title,'');
   for(const [name,url,why] of library[c])lines.push('- ['+name+']('+url+')　'+why);
 }
 return lines.join('\n')+'\n';
}
const reference=md();
if(process.argv.includes('--write')) writeFileSync(target,reference,'utf8');
assert.equal(load(target),reference,'Run node verify.mjs --write to refresh reference.md');
console.log('Verified 8 chapters, '+cases+' scenarios, '+lexicon.length+' terms and '+formulas.length+' formulas.');
