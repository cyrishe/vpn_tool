const fs = require("fs"),
  { chromium } = require("playwright"),
  { spawn } = require("child_process"),
  { once } = require("events");
process.chdir(__dirname);
fs.mkdirSync("build", { recursive: true });
(async () => {
  const b = await chromium.launch({ headless: true });
  try {
    const p = await b.newPage({ offline: true });
    const src = Object.fromEntries(
      fs
        .readdirSync("assets/frames")
        .filter((f) => f.endsWith(".png"))
        .map((f) => [
          f.slice(0, -4),
          "data:image/png;base64," +
            fs.readFileSync("assets/frames/" + f).toString("base64"),
        ]),
    );
    await p.evaluate(async (src) => {
      const can = document.createElement("canvas");
      can.width = 1080;
      can.height = 1920;
      const g = can.getContext("2d"),
        img = {};
      for (let [k, url] of Object.entries(src)) {
        let a = new Image();
        a.src = url;
        await a.decode();
        img[k] = a;
      }
      const text = (s, x, y, size, color, w = 600, align = "left") => {
        g.font = w + " " + size + 'px "PingFang SC",system-ui';
        g.textAlign = align;
        g.fillStyle = color;
        g.fillText(s, x, y);
      };
      const white = "#fcfffa",
        mint = "#86f3cd",
        yellow = "#ffe76b",
        red = "#ff493a",
        ink = "#062327";
      const clamp = (x) => Math.min(1, Math.max(0, x)),
        ease = (x) => 1 - (1 - clamp(x)) ** 3;
      function box(x, y, w, h, r, c, s = 0) {
        g.beginPath();
        g.roundRect(x, y, w, h, r);
        if (s) {
          g.strokeStyle = c;
          g.lineWidth = s;
          g.stroke();
        } else {
          g.fillStyle = c;
          g.fill();
        }
      }
      function center(s, y, size, col = white, x = 540) {
        text(s, x, y, size, col, 750, "center");
      }
      function line(x, y, X, Y, c, w) {
        g.strokeStyle = c;
        g.lineWidth = w;
        g.beginPath();
        g.moveTo(x, y);
        g.lineTo(X, Y);
        g.stroke();
      }
      function callout(t, label, x, y, X, Y, dir) {
        let a = ease(t / 0.32);
        if (!a) return;
        g.save();
        g.globalAlpha *= a;
        g.lineCap = "round";
        g.lineJoin = "round";
        let L = label.length * 43 + 52,
          sy = y + dir * 33,
          dx = X - x,
          dy = Y - sy,
          cx = x + dx * 0.18,
          cy = Y - dir * 85;
        for (let [col, w] of [
          [white, 20],
          [red, 11],
        ]) {
          g.beginPath();
          g.moveTo(x, sy);
          g.quadraticCurveTo(cx, cy, X, Y);
          g.strokeStyle = col;
          g.lineWidth = w;
          g.setLineDash([Math.hypot(dx, dy) * 1.4 * a, 1500]);
          g.stroke();
          g.setLineDash([]);
          if (a > 0.9) {
            let b = Math.atan2(Y - cy, X - cx);
            for (let z of [b - 0.55, b + 0.55])
              line(X, Y, X - 36 * Math.cos(z), Y - 36 * Math.sin(z), col, w);
          }
        }
        box(x - L / 2, y - 39, L, 78, 39, white, 9);
        box(x - L / 2, y - 39, L, 78, 39, red);
        center(label, y + 15, 41, white, x);
        g.restore();
      }
      function frame(x, y, w, h, a = 1) {
        g.save();
        g.globalAlpha *= clamp(a);
        box(x, y, w, h, 22, white, 14);
        box(x, y, w, h, 22, red, 9);
        g.restore();
      }
      // Final timeline in seconds, coordinates in the 1080 x 1920 canvas.
      const travel = [
        [0, 846, 492],
        [1.3, 609, 515],
        [2.25, 609, 515],
        [3.66, 460, 838],
        [4.23, 460, 838],
        [5.35, 672, 663],
        [7.24, 672, 663],
        [8.46, 859, 1136],
        [8.82, 859, 1136],
        [9.56, 546, 829],
        [10.16, 546, 829],
        [11.53, 454, 669],
        [11.98, 454, 669],
        [12.4, 542, 1134],
        [13.23, 730, 1246],
        [13.9, 730, 1246],
        [15.24, 679, 672],
        [19.5, 679, 672],
        [20.54, 883, 878],
        [21.55, 760, 1182],
        [22.14, 760, 1182],
        [23.33, 680, 665],
        [25.8, 680, 665],
      ];
      function pos(t) {
        let j = travel.findIndex((c) => c[0] > t);
        if (j < 1) return travel[j === 0 ? 0 : travel.length - 1].slice(1);
        let [a, x, y] = travel[j - 1],
          [b, X, Y] = travel[j],
          u = (1 - Math.cos((Math.PI * (t - a)) / (b - a))) / 2;
        return [
          x + (X - x) * u + Math.sin(Math.PI * u) * (Y - y) * 0.13,
          y + (Y - y) * u - Math.sin(Math.PI * u) * (X - x) * 0.13,
        ];
      }
      function pointer(t) {
        const [x, y] = pos(t),
          hits = [3.86, 8.63, 11.76, 13.42, 21.76],
          d = Math.min(...hits.map((h) => Math.abs(t - h)));
        g.save();
        g.globalAlpha *= ease(t / 0.3);
        function circle(x, y, r, c, w) {
          box(x - r, y - r, 2 * r, 2 * r, r, c, w);
        }
        for (let j = 9; j > 0; j--) {
          let [a, b] = pos(t - 0.021 * j);
          if (Math.hypot(a - x, b - y) > 20)
            circle(a, b, 18 - j * 1.6, "#ffac32a0");
        }
        for (let h of hits) {
          let f = (t - h) / 0.46;
          if (f >= 0 && f < 1) {
            g.save();
            g.globalAlpha *= 1 - f;
            circle(x, y, 28 + 65 * ease(f), ink, 11);
            circle(x, y, 28 + 65 * ease(f), yellow, 7);
            g.restore();
          }
        }
        let r = 24 - 11 * clamp(1 - d / 0.146);
        g.shadowColor = "#00141480";
        g.shadowBlur = 12;
        circle(x, y, r + 17, "#ffc82f55");
        g.shadowBlur = 0;
        circle(x, y, r + 6, ink);
        circle(x, y, r + 3, white);
        circle(x, y, r - 2, "#ffba19");
        circle(x, y, 7, ink);
        g.restore();
      }
      function menu(t) {
        let a = ease((t - 8.67) / 0.26) * ease((12.16 - t) / 0.23);
        if (a <= 0) return;
        g.save();
        g.globalAlpha *= a;
        box(88, 222, 904, 1150, 46, "#0017198a");
        g.translate(0, 48 * (1 - a));
        box(117, 422, 846, 833, 42, "#f8fcfa");
        text("选择地区", 172, 523, 55, ink, 700);
        box(700, 467, 207, 70, 35, "#e0f3eb");
        center("界面预览", 515, 36, "#006550", 803);
        for (let i = 0; i < 2; i++) {
          let x = 170 + 382 * i,
            hi = i === 0 && t > 10.95;
          box(x, 597, 358, 139, 26, hi ? "#006957" : "#e2f2ec");
          center(["北京", "上海"][i], 685, 54, hi ? white : ink, x + 179);
        }
        text("更多地区", 172, 834, 42, ink);
        text("暂未开放", 906, 834, 36, "#607b76", 500, "right");
        [
          "四川",
          "湖南",
          "江苏",
          "浙江",
          "广东",
          "广西",
          "香港",
          "澳门",
        ].forEach((s, j) => {
          let x = 170 + (j % 4) * 190,
            y = 882 + Math.floor(j / 4) * 124;
          box(x, y, 170, 102, 22, "#e8efed");
          center(s, y + 67, 42, "#59746e", x + 85);
        });
        center("本次演示仅使用北京和上海", 1195, 35, "#35665d");
        if (t > 10.95) frame(161, 589, 376, 155, (t - 10.95) * 6);
        g.restore();
      }
      const cues = [
        [0, "点一下", "IP 真能换吗？", 1.01],
        [2.63, "咱们先", "测一下", 3.15],
        [4.45, "看这儿，现在是", "上海", 6.03],
        [7.64, "选好北京", "点一下启用", 9],
        [11.04, "哇！", "变了！", 11.94],
        [12.88, "你看，上海", "变成北京了", 14.24],
        [16.37, "那我再把它", "关掉呢？", 17.7],
        [19.02, "看，又回到", "上海了", 20.86],
        [22.42, "三次放一起", "你再对比一下", 24.29],
      ];
      window.draw = (n) => {
        // Freeze the original timeline while the region picker is shown.
        let sec = n / 30,
          t = sec < 7.62 ? sec : sec < 11.12 ? 7.62 : sec - 3.5;
        let grad = g.createLinearGradient(0, 0, 860, 1800);
        grad.addColorStop(0, "#07453f");
        grad.addColorStop(0.6, "#05272c");
        grad.addColorStop(1, "#06181e");
        g.fillStyle = grad;
        g.fillRect(0, 0, 1080, 1920);
        g.save();
        g.strokeStyle = "#76e9c517";
        g.lineWidth = 2;
        for (let i = 0; i < 14; i++) {
          g.beginPath();
          g.ellipse(990, 790, 570 + i * 53, 950 + i * 30, 0.6, 0, 7);
          g.stroke();
        }
        g.restore();
        g.drawImage(img.icon, 74, 85, 76, 76);
        text("经纬", 166, 142, 51, white, 750);
        text("浏览器助手", 296, 140, 34, mint, 500);
        let cur = t < 10.87 ? 0 : t < 18.92 ? 1 : 2;
        for (let j = 0; j < 3; j++) {
          let x = 626 + j * 128;
          let on = cur === j || t >= 22.35;
          box(x, 94, 112, 60, 30, on ? mint : "#ffffff15");
          center(
            ["初始", "启用", "断开"][j],
            136,
            33,
            on ? ink : "#b9d6d3",
            x + 56,
          );
        }
        let k =
          t < 4.26
            ? "open"
            : t < 9.92
              ? "before"
              : t < 10.07
                ? "active-down"
                : t < 10.87
                  ? "active-wait"
                  : t < 18.26
                    ? "active"
                    : t < 18.92
                      ? "restored-down"
                      : "restored";
        let compare = t >= 22.35;
        if (!compare) {
          g.save();
          let entry = ease(t / 0.4),
            leave = ease((t - 22.08) / 0.27);
          g.globalAlpha = (0.52 + 0.48 * entry) * (1 - leave);
          g.translate(540, 774);
          g.scale(0.91 + 0.09 * entry, 0.91 + 0.09 * entry);
          g.translate(-540, -774);
          const X = 88,
            Y = 222,
            S = 904 / 370;
          g.save();
          g.shadowColor = "#0007";
          g.shadowBlur = 56;
          g.shadowOffsetY = 26;
          box(X, Y, 904, 1150, 46, "#f3f7f5");
          g.restore();
          g.save();
          g.beginPath();
          g.roundRect(X, Y, 904, 1150, 46);
          g.clip();
          g.drawImage(img[k], X, Y, 904, (img[k].height * S) / 2);
          if (
            k === "open" ||
            k === "before" ||
            k === "active-down" ||
            k === "active-wait"
          )
            box(X, 1334, 904, 42, 0, "#f3f7f5");
          g.restore();
          if (
            k === "before" ||
            k === "open" ||
            k === "active-down" ||
            k === "active-wait" ||
            k === "restored"
          ) {
            let y = k === "restored" ? 1180 : 1137;
            box(185, y - 28, 510, 55, 3, "#fff");
            text(
              sec < 11.76 ? "选择地区" : "北京",
              201,
              y + 11,
              33,
              "#174e46",
              500,
            );
          }
          if (t < 4.26) {
            if (t > 2.45) {
              frame(117, 780, 423, 112, (t - 2.45) * 5);
              callout(t - 2.57, "先测这里", 704, 982, 495, 898, -1);
            }
            if (t < 2.45) {
              frame(150, 456, 395, 119, (t - 0.25) * 6);
              callout(t - 0.4, "看这个 IP", 745, 685, 554, 529, -1);
            }
          }
          if (t >= 7.6 && t < 10.87) {
            if (t < 8.94) {
              frame(152, 1083, 773, 108);
              callout(
                sec - 7.61,
                sec < 11.76 ? "选地区" : "已选北京",
                650,
                965,
                257,
                1072,
                1,
              );
            } else {
              frame(152, 1190, 773, 112);
              callout(t - 8.94, "点启用", 734, 1025, 534, 1179, 1);
            }
          }
          if (t >= 16.33 && t < 18.92) {
            frame(152, 1127, 773, 109);
            callout(t - 16.33, "点断开", 714, 953, 548, 1115, 1);
          }
          let st = [4.26, 10.87, 18.92][cur],
            end = [7.6, 16.33, 22.35][cur],
            a = ease((t - st) / 0.35) * ease((end - t) / 0.34);
          if (a > 0) {
            g.save();
            g.globalAlpha *= a;
            box(X, Y, 904, 1150, 46, "#021717b0");
            let z = 1 + (0.96 - 1) * (1 - a);
            g.translate(540, 605);
            g.scale(z, z);
            g.translate(-540, -605);
            let hero = (i, y) => {
              let key = ["before", "active", "restored"][i];
              g.save();
              g.beginPath();
              g.roundRect(76, y, 928, 373, 40);
              g.clip();
              g.drawImage(img[key], 44, 138, 473, 190, 76, y, 928, 373);
              g.restore();
            };
            hero(cur, 366);
            frame(96, 642, 512, 81, a);
            callout(
              t - st - 0.14,
              ["初始：上海", "现在：北京", "恢复：上海"][cur],
              747,
              851,
              444,
              738,
              -1,
            );
            if (cur && t > st + 1.62) {
              g.save();
              g.globalAlpha *= ease((t - st - 1.62) / 0.25);
              box(122, 964, 836, 264, 35, "#fbfff9");
              center(cur === 1 ? "启用前" : "断开前", 1111, 45, ink, 244);
              let prev = img[cur === 1 ? "before" : "active"];
              g.save();
              g.beginPath();
              g.roundRect(364, 989, 568, 213, 22);
              g.clip();
              g.drawImage(prev, 49, 199, 442, 166, 364, 989, 568, 213);
              g.restore();
              g.restore();
            }
            g.restore();
          }
          menu(sec);
          pointer(sec);
          g.restore();
        } else {
          ["before", "active", "restored"].forEach((key, i) => {
            let a = ease((t - 22.35 - i * 0.42) / 0.34),
              y = 252 + i * 368;
            g.save();
            g.globalAlpha = a;
            g.translate(0, 35 * (1 - a));
            box(82, y, 916, 334, 42, "#f3faf7");
            center(
              ["开启前", "启用后", "断开后"][i],
              y + 145,
              40,
              "#35665d",
              213,
            );
            center(["上海", "北京", "上海"][i], y + 228, 68, ink, 213);
            g.save();
            g.beginPath();
            g.roundRect(349, y + 30, 620, 274, 28);
            g.clip();
            g.drawImage(img[key], 53, 184, 412, 182, 349, y + 30, 620, 274);
            g.restore();
            if (t > 24.1) frame(362, y + 177, 365, 71, (t - 24.1) * 4);
            g.restore();
          });
        }
        let [start, s1, s2, when] = cues.findLast((c) => t >= c[0]);
        if (sec >= 7.6 && sec < 11.14) {
          s1 = "打开地区列表";
          s2 = "这次选北京";
          when = sec > 8.78 ? 7 : 9;
        }
        center(s1, 1518, 69, white);
        if (t >= when) {
          let a = clamp((t - when) / 0.17);
          g.save();
          g.translate(540, 1612);
          let sc = 1 + 0.075 * Math.sin(a * Math.PI);
          g.scale(sc, sc);
          center(s2, 37, s2.length > 6 ? 91 : 106, yellow, 0);
          g.restore();
        }
        text(
          "IPIP 实测节选    ·    仅浏览器出口    ·    IP 已打码",
          540,
          1778,
          32,
          "#a6c8c4",
          500,
          "center",
        );
        box(87, 1820, 906, 6, 3, "#ffffff24");
        box(87, 1820, (906 * sec) / 31.5, 6, 3, mint);
        return can.toDataURL("image/jpeg", 0.95).split(",")[1];
      };
    }, src);
    let shots = [89, 116, 245, 268, 306, 339, 354, 370, 403, 648, 653, 724];
    if (process.argv.includes("--preview")) {
      for (let n of shots)
        fs.writeFileSync(
          "build/" + n + ".jpg",
          Buffer.from(await p.evaluate((n) => window.draw(n), n), "base64"),
        );
      return;
    }
    const out = spawn(
      "ffmpeg",
      [
        "-loglevel",
        "error",
        "-y",
        "-framerate",
        "30",
        "-f",
        "image2pipe",
        "-vcodec",
        "mjpeg",
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-threads",
        "5",
        "-crf",
        "15",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "build/video.mp4",
      ],
      { stdio: ["pipe", "inherit", "inherit"] },
    );
    const done = once(out, "exit");
    for (let n = 0; n < 945; n++) {
      let jpg = Buffer.from(
        await p.evaluate((n) => window.draw(n), n),
        "base64",
      );
      if (!out.stdin.write(jpg)) await once(out.stdin, "drain");
    }
    out.stdin.end();
    const [code] = await done;
    if (code !== 0) throw Error("FFmpeg failed: " + code);
  } finally {
    await b.close();
  }
})();
