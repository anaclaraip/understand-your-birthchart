/* starfield.js — the background sky.
 *
 * Purely atmospheric: these stars are decoration, and nothing on the chart
 * is placed from them. Drawn on a canvas because a few hundred twinkling
 * points are cheap there and expensive as DOM/SVG elements. A faint band of
 * denser stars suggests the Milky Way. Respects "reduce motion" and pauses
 * when the tab is hidden.
 */

const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

export function startStarfield(canvas) {
  const context = canvas.getContext("2d");
  let width = 0, height = 0, stars = [], frame = null;
  let drift = 0, warp = 0;

  // A small deterministic generator so the sky looks the same on every visit.
  let seed = 20260315;
  const random = () => ((seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296);

  function build() {
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);

    seed = 20260315;
    const count = Math.round((width * height) / 3200);
    stars = [];
    for (let i = 0; i < count; i += 1) {
      // About a third of the stars cluster along a diagonal band.
      const inBand = random() < 0.35;
      let x = random() * width;
      let y = random() * height;
      if (inBand) {
        const along = random();
        const spread = (random() - 0.5) * (random() - 0.5) * height * 0.9;
        x = along * width;
        y = height * 0.85 - along * height * 0.7 + spread;
      }
      stars.push({
        x, y,
        r: random() < 0.04 ? 1.4 + random() * 0.8 : 0.3 + random() * 0.8,
        base: 0.25 + random() * 0.6,
        speed: 0.4 + random() * 1.6,
        phase: random() * Math.PI * 2,
        warm: random() < 0.12,
      });
    }
  }

  function drawBand() {
    const gradient = context.createLinearGradient(0, height * 0.9, width, height * 0.1);
    gradient.addColorStop(0, "rgba(120,140,200,0)");
    gradient.addColorStop(0.5, "rgba(120,140,200,0.05)");
    gradient.addColorStop(1, "rgba(120,140,200,0)");
    context.fillStyle = gradient;
    context.fillRect(0, 0, width, height);
  }

  function draw(time) {
    context.clearRect(0, 0, width, height);
    drawBand();
    const cx = width / 2, cy = height / 2;
    for (const star of stars) {
      const twinkle = reduceMotion.matches ? 1 : 0.75 + 0.25 * Math.sin(time / 1000 * star.speed + star.phase);
      // Slow sideways drift, plus an outward rush while "warping" into the chart.
      let x = (star.x + drift * star.r * 0.6) % width;
      let y = star.y;
      if (warp > 0) {
        const push = 1 + warp * 0.9 * star.r;
        x = cx + (x - cx) * push;
        y = cy + (y - cy) * push;
      }
      context.globalAlpha = star.base * twinkle;
      context.fillStyle = star.warm ? "#f3dfb2" : "#e8ecf6";
      context.beginPath();
      context.arc(x, y, star.r * (1 + warp * 2), 0, Math.PI * 2);
      context.fill();
    }
    context.globalAlpha = 1;
  }

  function loop(time) {
    drift += 0.03;
    if (warp > 0) warp = Math.max(0, warp - 0.012);
    draw(time);
    frame = requestAnimationFrame(loop);
  }

  function start() {
    cancelAnimationFrame(frame);
    if (reduceMotion.matches) {
      draw(0);
    } else {
      frame = requestAnimationFrame(loop);
    }
  }

  build();
  start();
  window.addEventListener("resize", () => { build(); if (reduceMotion.matches) draw(0); });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) cancelAnimationFrame(frame);
    else start();
  });
  reduceMotion.addEventListener?.("change", start);

  return {
    /* A brief rush of stars outward: the moment of "entering" your sky. */
    warp() {
      if (!reduceMotion.matches) warp = 0.6;
    },
  };
}
