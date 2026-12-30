# 经纬浏览器助手 · 第三版竖屏演示

[下载第三版 MP4](jingwei-v3.mp4) · [查看脱敏操作录像](assets/session.webm) · [浏览器复测说明](../../docs/browser.md#macos-双窗口出口复测)

![初始上海、选择北京、切换成功、三次读数对照](storyboard.jpg)

成片长 31.5 秒，1080 × 1920，30 fps，共 945 帧，H.264 视频和 48 kHz AAC 音轨。上海是初始出口，启用北京代理后检测到北京，断开后恢复上海。读数来自 IPIP，IPv4 后两段已隐藏。

本次实测仅覆盖临时 Chromium 的检测请求。地区列表、金色鼠标、点击波纹、红框、箭头和对比卡片均为后期演示。四川、湖南、江苏、浙江、广东、广西、香港和澳门标为暂未开放。没有测试整机 VPN、小红书评论归属地或海外节点。

## 在另一台电脑上继续剪辑

从仓库根目录运行。推荐使用有苹方字体的 macOS，安装 Node.js、npm、Python 3、FFmpeg 和 ffprobe。原制作环境采用 Node.js 24、Playwright 1.60.0 和 FFmpeg 8.0.1，FFmpeg 需要 libx264 和 AAC 编码器。

```sh
cd media/browser-v3
npm ci
npx playwright install chromium
npm run verify
npm run preview
npm run render
```

- `verify` 检查归档成片的编码、尺寸、帧率、帧数和音画时长，并完整解码。只做这一步也可直接运行 `python3 build.py --verify`。
- `preview` 将关键帧写到 `build/<帧号>.jpg`。改动字幕、光标或选区时可先检查这些图片。
- `render` 从本地素材混音、绘制、合成并验证 `build/jingwei-v3.mp4`。依赖安装后可离线制作，无需服务器账号。输出目录已忽略，保留本目录下的第三版原片作为对照。
- 本机复现的 MP4 与原片逐字节相同。可用 `shasum -a 256 jingwei-v3.mp4 build/jingwei-v3.mp4` 比较。不同字体、Chromium 或 FFmpeg 版本可能影响结果。

归档 MP4 的 SHA-256 为 `7a6e5067bd38d5de20f0864dd6085524045b3a6e58e763697c26ef2ecb178d87`。

## 素材和修改入口

| 文件 | 用途 |
| --- | --- |
| [session.webm](assets/session.webm) | 当次录屏参考，裁去空白边和开头 1.8 秒的节点配置阶段。保留实际检测等待时间。 |
| [frames](assets/frames) | 从同一次操作采集的高分辨率 PNG，含启动、初始、按下、等待、启用、恢复及图标。渲染直接使用这些图片。 |
| [narration.wav](assets/narration.wav) | Sound 合成的中文旁白原轨。开场剪短为“点一下，IP 真能换吗？” |
| [effects.wav](assets/effects.wav) | Sound 生成的点击、滑动、切换和恢复提示音。两条 WAV 足以复混，无需声音账号或续作文件。 |
| [render.cjs](render.cjs) | 编辑字幕看 `cues`，地区列表看 `menu`，鼠标路径和点击看 `travel` 与 `pointer`，箭头看 `callout`，预览帧看 `shots`。 |
| [mix.py](mix.py) | `part` 的参数依次为输入轨、起止秒数、成片放置时间、增益 dB、速度。0 是旁白，1 是音效。 |
| [build.py](build.py) | 调用混音、渲染、封装和验收。时长变更时同步更新帧数、验证条件和混音结尾。 |

### 时间轴

| 成片时间（秒） | 画面和操作 |
| --- | --- |
| 0–4.26 | 打开助手，3.86 秒点击记录初始 IP |
| 4.26–7.60 | 放大上海读数 |
| 7.60–14.37 | 8.63 秒展开列表，11.76 秒选北京，13.42 秒启用 |
| 14.37–19.83 | 北京读数出现，旁白“哇，变了！”，显示启用前的上海 |
| 19.83–22.42 | 鼠标移至断开，21.76 秒点击 |
| 22.42–25.85 | 恢复上海，对比断开前的北京 |
| 25.85–31.50 | 三次读数同屏，留出核对时间 |

`sec` 是成片秒数，鼠标和菜单使用这一时间。原有字幕和画面使用 `t`，在 7.62 秒暂停 3.5 秒供菜单展示，随后比成片慢 3.5 秒。调整停顿时同步修改 `render.cjs` 和 `mix.py`。改完先确认光标不挡地名、点击音与按下时刻匹配，并检查片尾三张卡片。

## 可选的重新采集

只在需要新实测读数时使用 [capture.cjs](capture.cjs)。准备上海初始出口和已核验主机指纹、可通过 SSH 密钥连接的北京测试机，确保该机出口与目标 IPv4 相同。先完成上面的依赖安装。在仓库根目录构建浏览器助手，需要 Go 和 zip。

```sh
./scripts/build-browser.sh
cd media/browser-v3
printf '输入已授权的 SSH 用户名@IPv4，勿输入密码 '
read -r DEMO_TARGET
DEMO_TARGET="$DEMO_TARGET" npm run capture
unset DEMO_TARGET
```

采集使用空白浏览器配置和[受限本机中转](../../clients/browser/mac-check.cjs)，不调整 Mac 的系统 VPN。检测站会收到出口 IP。脚本按本片的上海、北京、上海和恢复提示检查结果，失败时不要沿用成功字幕。若换城市，应同时改采集校验、菜单、字幕、箭头和配音。

每次采集写入独立的 `build/capture-*`。先检查录像、每张截图和读数，确认没有完整公网地址、节点配置或账号，再选取脱敏素材。新截图可能改变按钮坐标和裁剪范围。下一版请另存新文件，保留第三版供回看。不要提交整个构建目录、临时浏览器配置、SSH 凭据、私人声音续作文件或未经检查的录像。
