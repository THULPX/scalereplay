// Loopback-only, filesystem-backed S3 test endpoint. No user credentials.
const fs=require('fs'),path=require('path')
const S3rver=require(require.resolve('s3rver', {paths: [__dirname, path.resolve(__dirname, '../../.build/s3')]}))
const dir=path.resolve(process.argv[2])
const s=new S3rver({address:'127.0.0.1',port:0,directory:path.join(dir,'objects'),silent:true,
  vhostBuckets:false,configureBuckets:[{name:'replay-data'}]})
const history=fs.createWriteStream(path.join(dir,'wire.jsonl'),{flags:'wx'})
const hit=new Set()
s.middleware.unshift(async(ctx,next)=>{
 const tick=process.hrtime.bigint(), req=ctx.req
 const id=ctx.get('x-replay-id'), delay=Number(ctx.get('x-delay-ms')||0)
 ctx.res.on('finish',()=>history.write(JSON.stringify({id,path:req.url,method:req.method,range:req.headers.range||'',
   port:req.socket.remotePort,status:ctx.res.statusCode,bytes:Number((req.method==='PUT'?req.headers['content-length']:ctx.res.getHeader('content-length'))||0),
   ns:Number(process.hrtime.bigint()-tick)})+'\n'))
 if(delay>0)await new Promise(r=>setTimeout(r,Math.min(delay,100)))
 if(ctx.get('x-test-retry')==='once'&&!hit.has(id)){
    hit.add(id);ctx.status=503;ctx.type='application/xml';ctx.body='<Error><Code>SlowDown</Code><Message>Local fault test</Message></Error>';return
 }
 await next()
})
s.run().then(a=>console.log(a.port))
process.stdin.on('data',async()=>{s.httpServer.closeIdleConnections();await s.close();history.end(()=>process.exit(0))})
process.stdin.on('end',()=>process.exit(0))
