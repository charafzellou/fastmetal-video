// Copyright (C) 2027 Charaf Zellou
// SPDX-License-Identifier: AGPL-3.0-or-later
"use strict";

const bench = window.BENCH;
const results = Object.fromEntries(bench.results.map((r) => [r.key, r]));
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

function element(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(...children);
  return node;
}

// Numbers in the text come from data.js, written by tools/site_bench.py.
const facts = {
  date: new Date(`${bench.date}T12:00`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }),
  runs: bench.runs,
  machine: `${bench.machine.chip}, ${bench.machine.memory_gb} GB`,
  prompt: `“${bench.prompt}”`,
};
for (const node of $$("[data-bench]")) {
  const [key, field] = node.dataset.bench.split(".");
  let value = facts[key];
  if (field === "median0") value = Math.round(results[key].median);
  else if (field) {
    const number = results[key][field];
    value = number == null ? "" : Number.isInteger(number) ? number : number.toFixed(1);
  }
  node.textContent = value === "" ? "" : `${value}${node.dataset.unit || ""}`;
}
$("#readtime").textContent = `${Math.ceil($("article").innerText.split(/\s+/).length / 200)} min read`;

// A scene draws any moment t of itself. The player adds play, pause, scrubbing, and starts it when first seen.
const players = [];
function player(figure, duration, render, { loop = false } = {}) {
  const button = element("button", { type: "button", className: "play" });
  const range = element("input", { type: "range", min: 0, max: duration, step: 0.01, ariaLabel: "Scrub the animation" });
  const caption = figure.querySelector("figcaption");
  figure.insertBefore(element("div", { className: "transport" }, button, range), caption);
  const self = { figure, t: 0, playing: false, wanted: false, frame: 0, last: 0 };

  const draw = () => {
    range.value = self.t;
    range.style.setProperty("--p", `${(self.t / duration) * 100}%`);
    button.textContent = self.playing ? "❚❚ pause" : self.t >= duration ? "↻ replay" : "▶ play";
    render(self.t);
  };
  const tick = (now) => {
    self.t = Math.min(duration, self.t + Math.max(0, now - self.last) / 1000);
    self.last = now;
    if (self.t >= duration && loop) self.t = 0;
    if (self.t >= duration) self.playing = self.wanted = false;
    draw();
    if (self.playing) self.frame = requestAnimationFrame(tick);
  };
  self.play = () => {
    if (self.t >= duration) self.t = 0;
    cancelAnimationFrame(self.frame);
    self.playing = self.wanted = true;
    self.last = performance.now();
    self.frame = requestAnimationFrame(tick);
    draw();
  };
  self.pause = () => {
    cancelAnimationFrame(self.frame);
    self.playing = false;
    draw();
  };
  self.seek = (t) => {
    self.wanted = false;
    self.t = t;
    self.pause();
  };
  button.addEventListener("click", () => {
    if (self.playing) self.seek(self.t);
    else self.play();
  });
  range.addEventListener("input", () => self.seek(Number(range.value)));
  self.t = still ? duration : 0;
  draw();
  players.push(self);
  return self;
}

const clamp = (x, low = 0, high = 1) => Math.min(high, Math.max(low, x));
const ease = (x) => 1 - (1 - clamp(x)) ** 3;

// Random grey tiles, precomputed so that animating noise costs one drawImage.
const noise = Array.from({ length: 8 }, () => {
  const canvas = element("canvas", { width: 60, height: 106 });
  const context = canvas.getContext("2d");
  for (let y = 0; y < canvas.height; y++) {
    for (let x = 0; x < canvas.width; x++) {
      context.fillStyle = `hsl(${Math.random() * 360} 25% ${Math.random() * 100}%)`;
      context.fillRect(x, y, 1, 1);
    }
  }
  return canvas;
});

// Hero: noise resolves into the first frame, then the clip plays.
{
  const video = $("#develop video");
  const canvas = $("#develop canvas");
  const context = canvas.getContext("2d");
  const small = element("canvas");
  const image = new Image();
  const length = 3.2;
  let frame = 0;
  function paint(t) {
    const p = clamp(t / length);
    const block = Math.max(1, Math.round(40 * (1 - p) ** 2));
    small.width = Math.ceil(canvas.width / block);
    small.height = Math.ceil(canvas.height / block);
    small.getContext("2d").drawImage(image, 0, 0, small.width, small.height);
    context.imageSmoothingEnabled = false;
    context.globalAlpha = 1;
    context.drawImage(small, 0, 0, canvas.width, canvas.height);
    context.globalAlpha = (1 - p) ** 1.3;
    context.drawImage(noise[Math.floor(t * 14) % noise.length], 0, 0, canvas.width, canvas.height);
    $("#develop-tag").textContent = p < 0.5 ? "noise" : p < 1 ? "denoising" : "video";
  }
  function develop() {
    cancelAnimationFrame(frame);
    canvas.style.opacity = 1;
    video.pause();
    video.currentTime = 0;
    const start = performance.now();
    const tick = (now) => {
      const t = Math.max(0, now - start) / 1000;
      paint(t);
      if (t < length) {
        frame = requestAnimationFrame(tick);
      } else {
        canvas.style.opacity = 0;
        video.play().catch(() => {});
      }
    };
    frame = requestAnimationFrame(tick);
  }
  image.addEventListener("load", () => {
    if (still) {
      canvas.style.opacity = 0;
      video.controls = true;
      video.poster = image.src;
    } else {
      develop();
    }
  });
  image.src = "media/fast.jpg";
  $("#develop-replay").addEventListener("click", develop);
}

// One fast clip, second by second, from the stage times of a benchmark run.
{
  const r = results.fast;
  const encoded = r.prompt_encode_s + r.image_encode_s;
  const denoised = encoded + r.denoise_s;
  const streamed = denoised + r.decode_s + r.rife_s;
  const total = r.wall_total_s;
  const lanes = [
    ["Encode text and image", 0, encoded],
    ["Denoise, step 1", encoded, encoded + r.denoise_s / 2],
    ["Denoise, step 2", encoded + r.denoise_s / 2, denoised],
    ["Decode (TAEHV)", denoised, streamed, r.decode_s],
    ["RIFE, upscale, write", denoised, streamed, r.rife_s],
    ["Finish", streamed, total],
  ].map(([label, from, to, own]) => {
    const bar = element("i");
    const fill = element("u");
    bar.append(fill);
    bar.style.left = `${(from / total) * 100}%`;
    bar.style.width = `${((to - from) / total) * 100}%`;
    const time = element("b", { textContent: `${(own ?? to - from).toFixed(2)} s` });
    const row = element("div", {}, element("span", { textContent: label }), element("div", {}, bar), time);
    $("#tl-lanes").append(row);
    return { row, fill, from, to };
  });
  const head = element("div", { className: "playhead" });
  $("#tl-lanes").append(head);
  const cells = Array.from({ length: r.target_frames }, () => element("i"));
  $("#tl-frames").append(...cells);
  const log = [
    [0, "crop the photo, keeping any faces"],
    [encoded, "text and image encoded"],
    [encoded + 0.05, `denoising ${r.generated_frames} frames at ${r.width}×${r.height}`],
    [encoded + r.denoise_s / 2, "step 1 of 2 done"],
    [denoised, "step 2 of 2 done, stream starts"],
    [denoised + 0.5, "RIFE fills the frames in between"],
    [streamed, `${r.target_frames} frames upscaled to ${r.width * 2}×${r.height * 2}`],
    [total, "clip saved to outputs/"],
  ];
  const sprite = $("#tl-frame");
  const grain = $("#tl-noise").getContext("2d");
  let shown = -1;
  player($("#timeline"), total, (t) => {
    $("#tl-clock").textContent = t.toFixed(2);
    for (const lane of lanes) {
      const p = clamp((t - lane.from) / (lane.to - lane.from));
      lane.fill.style.transform = `scaleX(${p})`;
      lane.row.className = p <= 0 ? "" : p < 1 ? "on" : "done";
    }
    head.style.setProperty("--p", t / total);
    const denoise = clamp((t - encoded) / r.denoise_s);
    const stream = clamp((t - denoised) / (streamed - denoised));
    const ready = Math.floor(stream * cells.length);
    cells.forEach((cell, i) => {
      const generated = i % 2 === 0;
      cell.className = i < ready ? (generated ? "key-f" : "mid-f") : generated && denoise > 0 ? "latent" : "";
      if (cell.className === "latent") {
        const flicker = (1 - denoise) * Math.abs(Math.sin(i * 12.9 + Math.floor(t * 12) * 7.3));
        cell.style.opacity = 0.35 + 0.65 * (denoise * 0.5 + flicker);
      } else {
        cell.style.opacity = "";
      }
    });
    $("#tl-count").textContent = ready;
    const index = stream > 0 ? Math.floor((t * 10) % 25) : 0;
    sprite.style.backgroundPosition = `${(index / 24) * 100}% 0`;
    sprite.style.filter = stream > 0 ? "none" : `blur(${(1 - denoise) * 10}px) saturate(${0.4 + 0.6 * denoise})`;
    grain.clearRect(0, 0, 34, 60);
    grain.globalAlpha = stream > 0 ? 0 : (1 - denoise) ** 0.7;
    grain.drawImage(noise[Math.floor(t * 12) % noise.length], 0, 0);
    const lines = log.filter(([at]) => t >= at);
    if (lines.length !== shown) {
      shown = lines.length;
      $("#tl-log").replaceChildren(...lines.slice(-5).map(([at, text]) =>
        element("li", {}, element("time", { textContent: `${at.toFixed(2)} s` }), text)));
      $("#tl-now").textContent = lines.at(-1)?.[1] ?? "";
    }
  });
}

// History of the optimisations: single runs recorded during development.
const journey = [
  ["Starting point", 137.6, "704×1280, 4 steps, all 121 frames. Median of four runs, 134–146 s."],
  ["Half the frames + RIFE", 63.5, "704×1280, 4 steps, 61 frames generated, the rest interpolated. Less movement."],
  ["2 steps", 38.9, "704×1280, 2 steps with interpolation. Less movement again."],
  ["Lean transformer", 25.6, "704×1280, same settings, leaner forward pass and faster export. 24.5–26.9 s."],
  ["544×960, enlarged 2×", 12.1, "Generated at 544×960 and enlarged by Apple's upscaler. Softer fine detail."],
  ["Model kept loaded", results.fast.median, "Today's default: the same, from a worker that already holds the models."],
];
for (const [label, seconds] of journey) {
  const button = element("button", { type: "button" }, element("span", { textContent: label }), element("i"),
    element("b", { textContent: `${seconds.toFixed(1)} s` }));
  button.querySelector("i").style.setProperty("--w", `${(seconds / journey[0][1]) * 100}%`);
  $("#journey-rows").append(button);
}
{
  const beat = 1.6;
  const rows = $$("#journey-rows button");
  const scene = player($("#journey"), beat * journey.length, (t) => {
    const k = Math.min(journey.length - 1, Math.floor(t / beat));
    const p = ease((t - k * beat) / 0.9);
    const from = journey[Math.max(0, k - 1)][1];
    const now = from + (journey[k][1] - from) * p;
    $("#journey-now").textContent = now.toFixed(1);
    $("#journey-gain").textContent = (journey[0][1] / now).toFixed(1);
    $("#journey-detail").textContent = journey[k][2];
    rows.forEach((row, i) => {
      row.className = i < k ? "past" : i === k ? "current" : "future";
      row.querySelector("i").style.transform = `scaleX(${i < k ? 1 : i === k ? p : 0})`;
    });
  });
  rows.forEach((row, i) => row.addEventListener("click", () => scene.seek(i * beat + beat - 0.01)));
}

// Race: every lane takes its own median time to cross the track.
const slowest = Math.max(...bench.results.map((r) => r.median));
const order = [...bench.results].sort((a, b) => a.median - b.median).map((r) => r.key);
for (const r of bench.results) {
  const row = element("div", { className: "row" }, element("span", { textContent: r.label }),
    element("div", { className: "track" }, element("u"), element("i"), element("em")), element("b"));
  row.querySelector("i").style.backgroundImage = `url(media/${r.key}.jpg)`;
  $("#race-rows").append(row);

  $("#results tbody").append(element("tr", {},
    ...[r.label, `${r.width}×${r.height}`, r.runs.map((s) => s.toFixed(1)).join(" · "), `${r.median.toFixed(1)} s`,
      r.peak_gib == null ? "–" : `${r.peak_gib.toFixed(1)} GiB`].map((text) => element("td", { textContent: text }))));
}
{
  const speed = 10;
  const rows = $$("#race-rows .row");
  player($("#racefig"), slowest / speed, (time) => {
    const t = Math.min(slowest, time * speed);
    let finished = 0;
    rows.forEach((row, i) => {
      const r = bench.results[i];
      const done = t >= r.median - 1e-6;
      const p = done ? 1 : t / r.median;
      finished += done;
      row.className = `row${done ? " done" : t > 0 ? " running" : ""}`;
      row.querySelector(".track").style.setProperty("--p", p);
      row.querySelector("b").textContent = `${(done ? r.median : t).toFixed(1)} s`;
      row.querySelector("em").textContent = done ? `#${order.indexOf(r.key) + 1}` : "";
    });
    $("#clock").textContent = t.toFixed(1);
    $("#race-done").textContent = finished;
  });
}

// Clips, movement chart and the wipe comparison
const clip = (r, properties = {}) => element("video", { src: `media/${r.key}.mp4`, poster: `media/${r.key}.jpg`,
  muted: true, loop: true, playsInline: true, preload: "none", controls: still, ariaLabel: `Fox clip, ${r.label}`,
  ...properties });
const short = bench.results.filter((r) => r.key !== "30s");
for (const r of short) {
  $("#clips").append(element("div", {}, clip(r, { width: 480, height: 872 }),
    element("p", {}, r.label, element("span", { textContent: `${r.median.toFixed(1)} s` }))));
}
$("#sync").addEventListener("click", () => {
  for (const video of $$("#clips video")) {
    video.currentTime = 0;
    video.play();
  }
});

{
  const modes = [results.best, results.fast, results.rife4];
  const most = Math.max(...short.map((r) => r.movement_top));
  for (const r of short) {
    const bar = element("div", { className: "row" }, element("span", { textContent: r.label }), element("i"),
      element("b", { textContent: r.movement_top.toFixed(2) }));
    bar.querySelector("i").style.setProperty("--w", `${(r.movement_top / most) * 100}%`);
    bar.dataset.key = r.key;
    $("#movement-bars").append(bar);
  }
  const cells = Array.from({ length: 121 }, () => element("i"));
  $("#motion-frames").append(...cells);
  const beat = 4;
  const tabs = modes.map((r) => {
    const button = element("button", { type: "button" }, clip(r, { controls: false }),
      element("span", { textContent: r.label }));
    $("#motion-clips").append(button);
    return button;
  });
  const scene = player($("#motion"), beat * modes.length, (t) => {
    const k = Math.min(modes.length - 1, Math.floor(t / beat));
    const r = modes[k];
    const p = ease((t - k * beat) / 1.8);
    const every = Math.round((r.target_frames - 1) / (r.generated_frames - 1));
    cells.forEach((cell, i) => {
      cell.className = i / 121 > p ? "" : i % every === 0 ? "key-f" : "mid-f";
    });
    tabs.forEach((tab, i) => tab.classList.toggle("active", i === k));
    $("#motion-made").textContent = Math.round(r.generated_frames * p);
    $("#motion-flow").textContent = (r.movement_top * p).toFixed(2);
    for (const bar of $$("#movement-bars .row")) bar.classList.toggle("best", bar.dataset.key === r.key);
  }, { loop: true });
  tabs.forEach((tab, k) => tab.addEventListener("click", () => scene.seek(k * beat + beat - 0.01)));
}

{
  const [under, over] = $$("#wipe video");
  const range = $("#wipe input");
  const place = (value) => {
    range.value = value;
    $("#wipe").style.setProperty("--x", `${value}%`);
  };
  for (const [id, video, initial] of [["#wipe-left", over, "rife4"], ["#wipe-right", under, "best"]]) {
    const select = $(id);
    select.append(...short.map((r) => element("option", { value: r.key, textContent: r.label })));
    select.value = initial;
    const load = () => {
      video.poster = `media/${select.value}.jpg`;
      video.src = `media/${select.value}.mp4`;
      under.currentTime = over.currentTime = 0;
      if (!still) for (const other of [under, over]) other.play().catch(() => {});
    };
    select.addEventListener("change", load);
    video.poster = `media/${initial}.jpg`;
    video.src = `media/${initial}.mp4`;
  }
  over.addEventListener("timeupdate", () => {
    if (Math.abs(under.currentTime - over.currentTime) > 0.15) under.currentTime = over.currentTime;
  });
  range.addEventListener("input", () => place(range.value));
  place(50);
}

// Memory: fill for the whole-clip decoder, then drain to the streaming one.
{
  const blocks = Array.from({ length: 207 }, () => element("i"));
  $("#mem-blocks").append(...blocks);
  player($("#memfig"), 7, (t) => {
    const gib = t < 4 ? 20.7 * ease(t / 2.5) : 20.7 - (20.7 - 2.3) * ease((t - 4) / 1.8);
    const streaming = t >= 4;
    $("#mem-gib").textContent = gib.toFixed(1);
    $("#mem-now").textContent = streaming ? "Streaming a few frames at a time, fp16" : "Whole clip at once, fp32";
    $("#mem-blocks").classList.toggle("streaming", streaming);
    blocks.forEach((block, i) => block.classList.toggle("used", i < Math.round(gib * 10)));
  });
}

// Long clip: six 5-second passes, every second one ending on the start image. The video drives the diagram.
{
  const passes = 6;
  const video = clip(results["30s"], { controls: true, preload: "metadata" });
  $("#long-clip").append(video);
  $("#chain-row").style.setProperty("--n", passes);
  for (let i = 0; i < passes; i++) {
    $("#chain-row").append(element("div", { className: i % 2 ? "home" : "" }, element("u"),
      element("span", { textContent: `pass ${i + 1}` })));
    if (i === 0) continue;
    const x = ((i + (i % 2 ? 1 : 0.5)) / passes) * 600;
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", `M 14 0 C 14 55, ${x - 4} 15, ${x - 4} 70`);
    path.setAttribute("class", i % 2 ? "home" : "");
    path.dataset.pass = i;
    $("#arcs").append(path);
  }
  const follow = () => {
    const t = video.currentTime;
    const current = Math.min(passes - 1, Math.floor(t / 5));
    $("#long-time").textContent = t.toFixed(1);
    $("#long-seek").value = t;
    $$("#chain-row div").forEach((pass, i) => {
      pass.classList.toggle("on", i === current);
      pass.querySelector("u").style.transform = `scaleX(${clamp(t / 5 - i)})`;
    });
    for (const path of $$("#arcs path")) path.classList.toggle("on", Number(path.dataset.pass) === current);
    $("#long-now").textContent = current === 0 ? "Pass 1 starts from your photo"
      : `Pass ${current + 1} sees the start image${current % 2 ? " and ends on it" : ""}`;
  };
  const loop = () => {
    follow();
    if (!video.paused) requestAnimationFrame(loop);
  };
  video.addEventListener("play", () => requestAnimationFrame(loop));
  video.addEventListener("seeked", follow);
  video.addEventListener("timeupdate", follow);
  $("#long-seek").addEventListener("input", (event) => (video.currentTime = Number(event.target.value)));
  follow();
}

// Dead ends: one exchange after the other.
{
  const bubbles = $$("#deadends .chat p");
  player($("#deadends"), bubbles.length * 1.1, (t) => {
    bubbles.forEach((bubble, i) => bubble.classList.toggle("hidden", !still && t < i * 1.1 + 0.2));
  });
}

// Start each scene the first time it is seen, pause it off screen and resume it on return.
if (!still) {
  const seen = new Set();
  const scenes = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) {
      const scene = players.find((p) => p.figure === target);
      if (!isIntersecting) {
        if (scene.playing) scene.pause();
      } else if (!seen.has(scene)) {
        seen.add(scene);
        scene.play();
      } else if (scene.wanted) {
        scene.play();
      }
    }
  }, { threshold: 0.35 });
  players.forEach((scene) => scenes.observe(scene.figure));

  const visible = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) {
      if (isIntersecting) target.play().catch(() => {});
      else target.pause();
    }
  }, { threshold: 0.25 });
  $$("#clips video, #motion video, #wipe video, #chain video").forEach((video) => visible.observe(video));

  const reveal = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) {
      if (!isIntersecting) continue;
      target.classList.add("shown");
      reveal.unobserve(target);
    }
  });
  for (const node of $$("article h2, article h3, article .table, article figure, article .code")) {
    if (node.getBoundingClientRect().top < innerHeight) continue;
    node.classList.add("reveal");
    reveal.observe(node);
  }
}

// Table of contents, reading progress and copy button
const headings = $$("article h2");
for (const heading of headings) {
  $("#toc").append(element("li", {}, element("a", { href: `#${heading.id}`, textContent: heading.textContent })));
  heading.replaceChildren(element("a", { href: `#${heading.id}`, textContent: heading.textContent }));
}
function onScroll() {
  const room = document.documentElement.scrollHeight - innerHeight;
  $("#progress").style.transform = `scaleX(${room > 0 ? scrollY / room : 0})`;
  const current = headings.filter((h) => h.getBoundingClientRect().top < 120).pop();
  for (const link of $$("#toc a")) link.classList.toggle("active", link.hash === `#${current?.id}`);
}
addEventListener("scroll", onScroll, { passive: true });
onScroll();

$(".copy").addEventListener("click", async (event) => {
  await navigator.clipboard.writeText($(".code code").textContent);
  event.target.textContent = "Copied";
  setTimeout(() => (event.target.textContent = "Copy"), 1500);
});
