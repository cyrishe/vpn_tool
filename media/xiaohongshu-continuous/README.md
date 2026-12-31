# 小红书连续录屏演示

[观看成片](xiaohongshu-continuous.mp4) · [查看脱敏录屏素材](assets/continuous-sanitized.mp4) · [此前的浏览器助手演示](../browser-v3/README.md)

本次通过 Mac 系统录屏采集浏览器窗口，成片为 49 秒、1080 × 1920、30 帧/秒，无声音。画面展示经纬浏览器助手启用北京、对照两条评论和断开恢复上海。两条评论在本段录像开始之前已经发布。显示省份来自小红书页面和 IPIP 测试结果，不能推断手机、其他网站或系统全部流量的出口。

这一目录位于公开仓库。录屏保留了公开帖子的画面、评论内容及页面展示的昵称。上传版删除了浏览器地址栏与书签，遮住完整 IP，截取了前 49 秒。原始 80 秒录像及临时网络配置保存在本机 `output/xhs-demo/`，没有提交。49 秒后的原始素材和已遮盖的信息不能从仓库版本恢复。

## 制作和修改

`assets/continuous-sanitized.mp4` 是去敏感信息后的连续录像，`assets/label-0.png` 至 `label-4.png` 是字幕素材。`render.py` 根据时间轴移动画面、加框并合成字幕。`labels.cjs` 用于重新生成可编辑字幕。`capture.sh` 和 `sanitize.py` 记录采集及脱敏方式，`bridge.cjs` 是本次本机临时测试中转。成片使用浏览器实测画面，红框和字幕由剪辑脚本加入。

换机仅需重制视频时，在仓库根目录执行以下命令。需要 Python 3、FFmpeg 和带 libx264 的编码器。素材中的 PNG 可直接使用，渲染不需要 Node、网络或服务器账号。

```sh
cd media/xiaohongshu-continuous
python3 render.py
ffprobe -v error -show_entries stream=codec_name,width,height,duration -of compact build/xiaohongshu-continuous.mp4
```

输出在 `build/`，已加入忽略规则。需要改字幕时，安装 Node.js 18 以上并运行以下命令。生成文件位于 `build/labels/`，检查后选择需要的图片替换 `assets/` 中的同名文件，再执行渲染。安装后无须连接服务器。

```sh
npm ci
npx playwright install chromium
npm run labels
```

原环境使用 macOS、Node.js 24、Playwright 1.60.0 和 FFmpeg 9.0.2。字体或编码器版本变化可能影响画面和文件校验值。字幕字体使用系统中文字体，换机后应检查字符与排版。

| 时间 | 画面 |
| --- | --- |
| 0–7 秒 | 突出显示上海评论 |
| 7–23 秒 | 移向助手，显示启用北京和检测结果 |
| 23–38 秒 | 移回评论区，对照北京和上海 |
| 38–49 秒 | 移回助手，显示断开和恢复上海 |

调整镜头看 `render.py` 中的 `x` 表达式，修改框的位置与时间看 `drawbox`，修改字幕出现时间看末尾的 `overlay`。所有坐标基于本次 4064 × 2158 原始窗口画面。更换画面、窗口尺寸或操作顺序后，必须重新核对裁切、框与遮挡位置，不能沿用本次固定坐标直接发布。

## 重新录制

本次使用 macOS `screencapture` 按窗口录制，时长限制 80 秒，不录音。窗口 ID 每次可能不同，确认 Chrome 窗口 ID 和授权后，执行 `./capture.sh 窗口ID 本机文件.mov`。脚本等待录制自然结束，以便系统完整写入文件。期间注意避免无关页面、通知及账号信息进入画面。

如仍持有这次同尺寸原录屏，可运行 `python3 sanitize.py 原始录屏.mov 新的脱敏素材.mp4`。脚本要求 4064 × 2158、时长至少 49 秒，只适用于本次画面和时间轴。它并不识别画面内容，使用其他录屏时需重新配置及逐段检查遮挡。替换 `assets/continuous-sanitized.mp4` 前，请检查整个视频和所有可能的敏感信息。

本次中转仅监听本机回环地址，目标来自 `DEMO_TARGET`，通过 SSH 将小红书相关域名和 IPIP 转至测试服务器，其余 HTTPS 请求交给当时已有的本地 7890 代理。启用浏览器代理会影响该 Chrome 配置下的普通窗口。中转没有面向用户的身份认证，限可信单机短期测试，不用于生产。测试后需在助手中断开、检查原出口恢复，删除临时节点并停止中转。不要提交真实主机地址、密钥、账号、浏览会话或未脱敏录屏。
