// Banner drawing: a temperature surface over a battery module, with data points.
// An illustration only, not simulation or test data.
(() => {
  const canvas = document.getElementById('heat');
  if (!canvas) return;
  const ctx = canvas.getContext('2d'), banner = canvas.parentNode;
  const home = !banner.classList.contains('small');
  const DARK = '6,4,20';
  const PALETTE = [[6,4,20],[40,14,60],[110,28,92],[176,48,82],[226,92,48],[250,158,58],[252,222,140]];

  const colour = t => {
    t = Math.max(0, Math.min(.9999, t)) * (PALETTE.length - 1);
    const i = Math.floor(t), f = t - i;
    return `rgb(${PALETTE[i].map((v, k) => Math.round(v + (PALETTE[i + 1][k] - v) * f))})`;
  };
  // Fixed seed, so the data points stay in the same place on every visit
  const random = seed => () => (seed = seed * 16807 % 2147483647) / 2147483647;

  function surface(w, h, x0, x1, tall) {
    const W = x1 - x0, nx = tall ? 46 : 84, ny = tall ? 58 : 40, next = random(4);
    const cols = tall ? 3 : 6, rows = tall ? 5 : 3;
    const amp = h * (tall ? .105 : .3), top = h * (tall ? .1 : .3);
    const height = (u, v) => {
      let t = 0;
      for (let i = -1; i <= cols; i++) for (let j = -1; j <= rows; j++) {
        const a = (i + .5) / cols, b = (j + .5 + (i % 2 ? .5 : 0)) / rows;
        t += (.55 + .4 * Math.max(0, Math.min(1, a))) *
             Math.exp(-(((u - a) * cols) ** 2 + ((v - b) * rows) ** 2) * 7);
      }
      return Math.min(1, t);
    };
    const project = (u, v, z) => [
      x0 - W * .12 + W * 1.3 * u + (v - .5) * W * (tall ? .12 : .06),
      top + v * (h * 1.02 - top + amp * 1.15) - z * amp];

    const z = Array.from({length: ny + 1}, (_, j) => Array.from({length: nx + 1}, (_, i) => height(i / nx, j / ny)));
    ctx.strokeStyle = 'rgba(255,232,200,.34)';
    ctx.lineWidth = .7;
    for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
      const corners = [[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1]];
      ctx.beginPath();
      for (const [a, b] of corners) ctx.lineTo(...project(a / nx, b / ny, z[b][a]));
      ctx.closePath();
      ctx.fillStyle = colour(.16 + .74 * corners.reduce((s, [a, b]) => s + z[b][a], 0) / 4);
      ctx.fill();
      ctx.stroke();
    }
    for (let k = 0; k < (tall ? 46 : 60); k++) {
      const u = .05 + next() * .9, v = .03 + next() * .94, t = height(u, v), up = .1 + next() * .25;
      const foot = project(u, v, t), head = project(u, v, t + up);
      ctx.strokeStyle = 'rgba(255,238,210,.8)'; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(...foot); ctx.lineTo(...head); ctx.stroke();
      ctx.beginPath(); ctx.arc(...head, 3.5, 0, 7);
      ctx.fillStyle = '#fff4de'; ctx.fill();
      ctx.strokeStyle = '#2a0d33'; ctx.lineWidth = 1.3; ctx.stroke();
    }
  }

  function draw() {
    const w = banner.clientWidth, h = banner.clientHeight, scale = Math.min(2, devicePixelRatio || 1);
    const narrow = w <= 820;
    canvas.width = w * scale; canvas.height = h * scale;
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.fillStyle = `rgb(${DARK})`; ctx.fillRect(0, 0, w, h);
    // On the homepage the photo covers the right-hand 36%
    const x0 = narrow ? 0 : w * (home ? .37 : .42), x1 = narrow || !home ? w : w * .64;
    surface(w, h, x0, x1, home || narrow);
    if (narrow) { // dim it so the text on top stays readable
      ctx.fillStyle = 'rgba(6,4,15,.74)'; ctx.fillRect(0, 0, w, h);
    } else { // fade into the dark area behind the text
      const a = x0 - w * .03, b = x0 + w * .07, fade = ctx.createLinearGradient(a, 0, b, 0);
      fade.addColorStop(0, `rgb(${DARK})`); fade.addColorStop(1, `rgba(${DARK},0)`);
      ctx.fillStyle = `rgb(${DARK})`; ctx.fillRect(0, 0, a, h);
      ctx.fillStyle = fade; ctx.fillRect(a, 0, b - a, h);
    }
  }

  draw();
  document.fonts.ready.then(draw);
  let timer, lastWidth = innerWidth;
  addEventListener('resize', () => {
    if (innerWidth === lastWidth) return;
    lastWidth = innerWidth; clearTimeout(timer); timer = setTimeout(draw, 150);
  });
})();
