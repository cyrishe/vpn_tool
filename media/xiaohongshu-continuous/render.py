import os
from pathlib import Path
import subprocess

os.chdir(Path(__file__).resolve().parent)
Path("build").mkdir(exist_ok=True)
inp="assets/continuous-sanitized.mp4"
# Frame positions are measured on the captured browser window, before scaling.
# Hide the browser toolbar and both IP lines in the open assistant panel.
base="[0:v]fps=30,drawbox=x=0:y=0:w=iw:h=300:color=0x061c1a:t=fill,drawbox=x=2950:y=425:w=720:h=105:color=0x075148:t=fill:enable='between(t,7,24)+gte(t,37)',drawbox=x=2950:y=605:w=720:h=65:color=0x075148:t=fill:enable='between(t,7,24)+gte(t,37)'"
# Highlight the locations actually shown by the page and the real button.
base+=",drawbox=x=2275:y=1185:w=340:h=75:color=0xff4e42:t=10:enable='between(t,25,38)'"
base+=",drawbox=x=2275:y=1680:w=340:h=75:color=0xff4e42:t=10:enable='between(t,0,7)+between(t,25,38)'"
base+=",drawbox=x=3000:y=1070:w=620:h=90:color=0xff4e42:t=10:enable='between(t,9,14)'"
# Pan slowly between the comment column and assistant panel.
x="if(lt(t,7),2150,if(lt(t,9),2150+(t-7)*375,if(lt(t,22),2850,if(lt(t,24),2900-(t-22)*375,if(lt(t,37),2100,if(lt(t,39),2150+(t-37)*375,2850))))))"
base+=f",crop=w=1044:h=1856:x='{x}':y=300,scale=1080:1920[base]"
filters=base
for i,(start,end) in enumerate([(0,7),(7,23),(23,38),(38,44.5),(44.5,49)]):
 filters+=f";[{i+1}:v]format=rgba[txt{i}];[{'base' if i==0 else 'v'+str(i-1)}][txt{i}]overlay=0:0:enable='between(t,{start},{end})'[v{i}]"
cmd=['ffmpeg','-loglevel','error','-y','-i',inp]
for i in range(5):cmd+=['-loop','1','-framerate','30','-i',f'assets/label-{i}.png']
cmd+=['-filter_complex',filters,'-map','[v4]','-t','49','-c:v','libx264','-threads','4','-preset','veryfast','-crf','19','-pix_fmt','yuv420p','-movflags','+faststart','build/xiaohongshu-continuous.mp4']
subprocess.run(cmd,check=True)
