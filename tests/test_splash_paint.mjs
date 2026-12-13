// node tests/test_splash_paint.mjs：直接跑面板模板里的脚本，模拟 WebView2 延迟绘制及桥接就绪。
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";

const base = readFileSync(new URL("../panel/templates/base.html", import.meta.url), "utf8");
const script = [...base.matchAll(/<script>([\s\S]*?)<\/script>/g)]
  .find(match => match[1].includes("api().page_shown"))[1];

function panel(bridgeReady) {
  const frames = [], shown = [], events = {};
  const page = {
    innerText: "总览",
    getBoundingClientRect: () => ({ width: 320, height: 300, top: 25, left: 0, right: 320, bottom: 325 }),
  };
  const bridge = { api: { page_shown: theme => shown.push(theme), is_maximized: () => Promise.resolve(false) } };
  const window = { addEventListener: (name, handler) => { events[name] = handler; } };
  const document = {
    querySelector: () => page, querySelectorAll: () => [], getElementById: () => ({ addEventListener() {} }),
    documentElement: { classList: { toggle() {} } },
  };
  const paints = [];
  if (bridgeReady) window.pywebview = bridge;
  runInNewContext(script, {
    window, document, innerHeight: 640, innerWidth: 960, evoTheme: () => "dark",
    performance: { getEntriesByName: name => name === "first-contentful-paint" ? paints : [] },
    getComputedStyle: () => ({ visibility: "visible", opacity: "1" }),
    requestAnimationFrame: cb => frames.push(cb), setTimeout: cb => cb(),
  });
  if (!bridgeReady) {
    assert.equal(frames.length, 0);
    window.pywebview = bridge;
    events.pywebviewready();
  }
  return { page, document, paints, shown, frame: () => frames.shift()() };
}

for (const ready of [true, false]) {
  test(ready ? "桥接已就绪，等待正文绘制" : "桥接延迟就绪，等待正文绘制", () => {
    const { page, document, paints, shown, frame } = panel(ready);
    frame();
    frame();
    assert.deepEqual(shown, []);
    paints.push({});
    page.innerText = " ";
    frame();
    frame();
    assert.deepEqual(shown, []);
    page.innerText = "总览";
    frame();
    document.hidden = true;
    frame();
    document.hidden = false;
    frame();
    assert.deepEqual(shown, []);
    frame();
    assert.deepEqual(shown, ["dark"]);
  });
}
