const http=require('http'),net=require('net'),{spawn}=require('child_process');
const sshTarget=process.env.DEMO_TARGET;
if(!/^[a-z_][a-z0-9_-]*@[0-9.]+$/.test(sshTarget||''))process.exit(1);
let sockets=new Set(),children=new Set();
const server=http.createServer((req,res)=>res.writeHead(403).end());
server.on('connection',s=>{sockets.add(s);s.on('close',()=>sockets.delete(s));s.on('error',()=>{});});
server.on('connect',(req,s,head)=>{
 const m=/^([a-z0-9.-]+):443$/i.exec(req.url);if(!m){s.end('HTTP/1.1 403 Forbidden\r\n\r\n');return}
 const host=m[1].toLowerCase();
 const selected=['xiaohongshu.com','xhscdn.com','xhscdn.net','xiaohongshu.net'].some(d=>host===d||host.endsWith('.'+d))||host==='myip.ipip.net';
 if(selected){
 const p=spawn('/usr/bin/ssh',['-T','-F','/dev/null','-oBatchMode=yes','-oStrictHostKeyChecking=yes','-oConnectTimeout=8','-oForwardAgent=no','-oControlPath=none','-W',req.url,sshTarget],{stdio:['pipe','pipe','ignore']});children.add(p);p.on('close',()=>{children.delete(p);s.destroy()});p.on('error',()=>s.destroy());p.stdin.on('error',()=>s.destroy());p.stdout.on('error',()=>s.destroy());s.on('close',()=>p.kill());s.write('HTTP/1.1 200 Connection Established\r\n\r\n');if(head.length)p.stdin.write(head);s.pipe(p.stdin);p.stdout.pipe(s);
 } else {
 const p=net.connect(7890,'127.0.0.1');p.on('connect',()=>{p.write('CONNECT '+req.url+' HTTP/1.1\r\nHost: '+req.url+'\r\n\r\n');if(head.length)p.write(head);s.pipe(p);p.pipe(s)});p.on('error',()=>s.destroy());s.on('close',()=>p.destroy());
 }
});
server.listen(0,'127.0.0.1',()=>console.log(server.address().port));
function stop(){for(const s of sockets)s.destroy();for(const p of children)p.kill();server.close(()=>process.exit(0));setTimeout(()=>process.exit(0),1000).unref()};process.on('SIGTERM',stop);process.on('SIGINT',stop);
