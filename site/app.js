(() => {
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* -------------------------------------------------------------
     1. Scroll reveals & count-up stats
  ------------------------------------------------------------- */
  const reveals = [...document.querySelectorAll(".reveal")];
  const statNums = [...document.querySelectorAll(".stat-num[data-count]")];

  function animateCount(el) {
    if (el.dataset.done) return;
    el.dataset.done = "1";
    const target = Number(el.dataset.count || 0);
    const suffix = el.dataset.suffix || "";
    if (reduced || target === 0) {
      el.textContent = String(target) + suffix;
      return;
    }
    const dur = 520;
    const t0 = performance.now();
    const tick = (now) => {
      const p = Math.min(1, (now - t0) / dur);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = String(Math.round(target * eased)) + suffix;
      if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  if (reduced || !("IntersectionObserver" in window)) {
    reveals.forEach((el) => el.classList.add("in"));
    statNums.forEach(animateCount);
  } else {
    const io = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            entry.target.classList.add("in");
            const num = entry.target.querySelector(".stat-num[data-count]");
            if (num) animateCount(num);
            io.unobserve(entry.target);
          }
        }
      },
      { threshold: 0.08, rootMargin: "0px 0px -30px 0px" }
    );
    reveals.forEach((el) => io.observe(el));
  }

  /* -------------------------------------------------------------
     2. Swapping hero keyword
  ------------------------------------------------------------- */
  const swapEl = document.getElementById("swap-word");
  if (swapEl && !reduced) {
    const words = (swapEl.dataset.words || "").split("|").filter(Boolean);
    let wi = 0;
    let swapTimer = null;
    const stepWord = () => {
      if (document.hidden) return;
      wi = (wi + 1) % words.length;
      swapEl.classList.add("swapping");
      setTimeout(() => {
        swapEl.textContent = words[wi];
        swapEl.classList.remove("swapping");
      }, 210);
    };
    swapTimer = setInterval(stepWord, 2800);
    document.addEventListener("visibilitychange", () => {
      if (document.hidden && swapTimer) {
        clearInterval(swapTimer);
        swapTimer = null;
      } else if (!document.hidden && !swapTimer) {
        swapTimer = setInterval(stepWord, 2800);
      }
    });
  }

  /* -------------------------------------------------------------
     3. Feature card spotlight + subtle tilt
  ------------------------------------------------------------- */
  if (!reduced) {
    document.querySelectorAll(".feature-card").forEach((card) => {
      card.addEventListener("pointermove", (e) => {
        const r = card.getBoundingClientRect();
        const x = e.clientX - r.left;
        const y = e.clientY - r.top;
        card.style.setProperty("--mx", x + "px");
        card.style.setProperty("--my", y + "px");
        const rx = ((y / r.height) - 0.5) * -4;
        const ry = ((x / r.width) - 0.5) * 4;
        card.style.transform = `perspective(700px) rotateX(${rx.toFixed(2)}deg) rotateY(${ry.toFixed(2)}deg)`;
      });
      card.addEventListener("pointerleave", () => {
        card.style.transform = "";
      });
    });

    const mockWin = document.getElementById("hero-mock");
    if (mockWin) {
      mockWin.addEventListener("pointermove", (e) => {
        const r = mockWin.getBoundingClientRect();
        const rx = (((e.clientY - r.top) / r.height) - 0.5) * -3.5;
        const ry = (((e.clientX - r.left) / r.width) - 0.5) * 4.5;
        mockWin.style.transform = `rotateX(${rx.toFixed(2)}deg) rotateY(${ry.toFixed(2)}deg)`;
      });
      mockWin.addEventListener("pointerleave", () => {
        mockWin.style.transform = "";
      });
    }
  }

  /* -------------------------------------------------------------
     4. Live Hero Notebook Mock (runtime switcher + loss curve + shelf)
  ------------------------------------------------------------- */
  const RUNTIMES = [
    { key: "machine", label: "This machine", hw: "RTX 4090 · 24 GB", route: "streaming via worker long-poll" },
    { key: "ssh", label: "SSH box", hw: "A100-SXM4 · 80 GB", route: "streaming via ssh -R reverse tunnel" },
    { key: "colab", label: "Colab", hw: "Tesla T4 · Tailnet", route: "streaming via userspace Tailscale" },
    { key: "kaggle", label: "Kaggle", hw: "T4 ×2 · private kernel", route: "pulling /kaggle/working outputs" },
  ];

  const chips = [...document.querySelectorAll(".rt-chip")];
  const hwEl = document.getElementById("mock-hw");
  const routeEl = document.getElementById("mock-route");
  const countEl = document.getElementById("mock-count");
  const lossEl = document.getElementById("mock-loss");
  const accEl = document.getElementById("mock-acc");
  const epochEl = document.getElementById("mock-epoch");
  const lossLine = document.getElementById("mock-loss-line");
  const lossArea = document.getElementById("mock-loss-area");
  const accLine = document.getElementById("mock-acc-line");
  const lossDot = document.getElementById("mock-loss-dot");
  const accDot = document.getElementById("mock-acc-dot");
  const handoffsEl = document.getElementById("mock-handoffs");
  const shelfEl = document.getElementById("mock-shelf");

  const TOTAL_EPOCHS = 30;
  let activeRtIdx = 0;
  let epoch = 0;
  let runNum = 14;
  let modelVer = 5;
  let lossPts = [];
  let accPts = [];
  let handoffEpochs = [];
  let manualLockUntil = 0;

  function setRuntime(idx, fromClick = false) {
    activeRtIdx = idx % RUNTIMES.length;
    const rt = RUNTIMES[activeRtIdx];
    chips.forEach((c) => c.classList.toggle("active", c.dataset.rt === rt.key));
    if (hwEl) hwEl.textContent = rt.hw;
    if (routeEl) routeEl.textContent = rt.route;
    if (epoch > 1 && epoch < TOTAL_EPOCHS) {
      handoffEpochs.push(epoch);
    }
    if (fromClick) manualLockUntil = Date.now() + 7000;
    renderCurve();
  }

  chips.forEach((chip, i) => {
    chip.addEventListener("click", () => setRuntime(i, true));
  });

  function lossAt(e, seed = 0) {
    const base = 0.21 + 2.08 * Math.exp(-0.115 * e);
    const wave = Math.sin(e * 1.3 + seed) * 0.032 + Math.cos(e * 0.7) * 0.018;
    return Math.max(0.18, base + wave);
  }

  function accAt(e, seed = 0) {
    const base = 0.946 - 0.82 * Math.exp(-0.135 * e);
    const wave = Math.sin(e * 0.95 + seed) * 0.011;
    return Math.min(0.96, Math.max(0.12, base + wave));
  }

  function renderCurve() {
    if (!lossLine || !lossPts.length) return;
    const W = 420;
    const H = 112;
    const padX = 6;
    const padTop = 10;
    const padBot = 10;
    const toX = (e) => padX + (e / (TOTAL_EPOCHS - 1)) * (W - padX * 2);
    const toYLoss = (v) => padTop + (1 - Math.min(2.4, Math.max(0, v)) / 2.4) * (H - padTop - padBot);
    const toYAcc = (v) => padTop + (1 - Math.min(1, Math.max(0, v))) * (H - padTop - padBot);

    const lCoords = lossPts.map(([e, v]) => [toX(e), toYLoss(v)]);
    const aCoords = accPts.map(([e, v]) => [toX(e), toYAcc(v)]);

    const lPath = lCoords.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
    const aPath = aCoords.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
    lossLine.setAttribute("d", lPath);
    accLine.setAttribute("d", aPath);

    const lastL = lCoords[lCoords.length - 1];
    const firstL = lCoords[0];
    lossArea.setAttribute("d", `${lPath} L${lastL[0].toFixed(1)},${H} L${firstL[0].toFixed(1)},${H} Z`);

    lossDot.setAttribute("cx", lastL[0].toFixed(1));
    lossDot.setAttribute("cy", lastL[1].toFixed(1));
    const lastA = aCoords[aCoords.length - 1];
    accDot.setAttribute("cx", lastA[0].toFixed(1));
    accDot.setAttribute("cy", lastA[1].toFixed(1));

    if (handoffsEl) {
      handoffsEl.innerHTML = handoffEpochs
        .map((he) => {
          const x = toX(he).toFixed(1);
          return `<line class="handoff-line" x1="${x}" y1="6" x2="${x}" y2="${H - 4}"/>`;
        })
        .join("");
    }

    const curLoss = lossPts[lossPts.length - 1][1];
    const curAcc = accPts[accPts.length - 1][1];
    if (lossEl) lossEl.textContent = curLoss.toFixed(3);
    if (accEl) accEl.textContent = curAcc.toFixed(3);
    if (epochEl) epochEl.textContent = `epoch ${epoch} / ${TOTAL_EPOCHS}`;
    if (countEl) countEl.textContent = epoch >= TOTAL_EPOCHS ? `[${runNum - 10}]` : "[*]";
  }

  function pushToShelf(finalAcc) {
    if (!shelfEl) return;
    const rt = RUNTIMES[activeRtIdx];
    const item = document.createElement("div");
    item.className = "shelf-item fresh";
    item.innerHTML =
      `<span class="shelf-dot"></span>` +
      `<span class="shelf-id">#${runNum}</span>` +
      `<span class="shelf-name">resnet18-cifar10 v${modelVer}</span>` +
      `<span class="shelf-rt">${rt.label}</span>` +
      `<span class="shelf-score">${finalAcc.toFixed(3)}</span>`;
    shelfEl.prepend(item);
    while (shelfEl.children.length > 2) shelfEl.lastElementChild.remove();
    runNum += 1;
    modelVer += 1;
  }

  function seedCurve(upTo) {
    lossPts = [];
    accPts = [];
    handoffEpochs = [9, 18];
    for (let i = 0; i < upTo; i += 1) {
      lossPts.push([i, lossAt(i, runNum)]);
      accPts.push([i, accAt(i, runNum)]);
    }
    epoch = upTo;
    renderCurve();
  }

  seedCurve(reduced ? TOTAL_EPOCHS : 12);

  let mockTimer = null;
  let heroVisible = true;
  const heroEl = document.getElementById("top");

  function stepMock() {
    if (reduced || document.hidden || !heroVisible) return;
    if (epoch >= TOTAL_EPOCHS) {
      pushToShelf(accPts[accPts.length - 1][1]);
      lossPts = [[0, lossAt(0, runNum)]];
      accPts = [[0, accAt(0, runNum)]];
      handoffEpochs = [];
      epoch = 1;
      if (Date.now() > manualLockUntil) {
        setRuntime((activeRtIdx + 1) % RUNTIMES.length, false);
      }
      renderCurve();
      return;
    }
    lossPts.push([epoch, lossAt(epoch, runNum)]);
    accPts.push([epoch, accAt(epoch, runNum)]);
    epoch += 1;
    if ((epoch === 10 || epoch === 20) && Date.now() > manualLockUntil) {
      setRuntime((activeRtIdx + 1) % RUNTIMES.length, false);
    }
    renderCurve();
  }

  if (!reduced) {
    mockTimer = setInterval(stepMock, 320);
  }

  /* -------------------------------------------------------------
     5. Hero Canvas: Embers & condensate drops rising/falling around a flask
  ------------------------------------------------------------- */
  const canvas = document.getElementById("ember-canvas");
  if (canvas && canvas.getContext) {
    const ctx = canvas.getContext("2d");
    let cw = 0;
    let ch = 0;
    let dpr = 1;
    let rafId = 0;
    const pointer = { x: -999, y: -999, active: false };

    function resize() {
      const rect = canvas.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      cw = Math.max(1, Math.floor(rect.width));
      ch = Math.max(1, Math.floor(rect.height));
      canvas.width = cw * dpr;
      canvas.height = ch * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    const particles = [];
    const COUNT = 54;

    function flaskOrigin() {
      return {
        x: cw > 900 ? cw * 0.48 : cw * 0.5,
        y: ch * 0.84,
      };
    }

    function spawn(randomY = false) {
      const origin = flaskOrigin();
      const rising = Math.random() < 0.72;
      const spread = Math.min(cw * 0.42, 360);
      return {
        x: origin.x + (Math.random() - 0.5) * spread * (randomY ? 1.8 : 0.7),
        y: randomY ? Math.random() * ch : rising ? origin.y + Math.random() * 60 : Math.random() * ch * 0.25,
        vx: (Math.random() - 0.5) * 0.35,
        vy: rising ? -(0.35 + Math.random() * 0.75) : 0.28 + Math.random() * 0.5,
        r: rising ? 1.3 + Math.random() * 2.2 : 1.1 + Math.random() * 1.6,
        alpha: 0.16 + Math.random() * 0.5,
        rising,
        phase: Math.random() * Math.PI * 2,
      };
    }

    function drawFlaskWatermark() {
      const o = flaskOrigin();
      const s = Math.min(cw, ch) * 0.34;
      ctx.save();
      ctx.translate(o.x, o.y - s * 0.48);
      ctx.beginPath();
      ctx.moveTo(-s * 0.16, -s * 0.52);
      ctx.lineTo(s * 0.16, -s * 0.52);
      ctx.lineTo(s * 0.16, -s * 0.16);
      ctx.lineTo(s * 0.52, s * 0.44);
      ctx.quadraticCurveTo(s * 0.54, s * 0.52, s * 0.44, s * 0.52);
      ctx.lineTo(-s * 0.44, s * 0.52);
      ctx.quadraticCurveTo(-s * 0.54, s * 0.52, -s * 0.52, s * 0.44);
      ctx.lineTo(-s * 0.16, -s * 0.16);
      ctx.closePath();
      ctx.strokeStyle = "rgba(255, 106, 43, 0.09)";
      ctx.lineWidth = 1.5;
      ctx.stroke();

      // Rim
      ctx.beginPath();
      ctx.roundRect(-s * 0.22, -s * 0.58, s * 0.44, s * 0.08, 4);
      ctx.stroke();
      ctx.restore();
    }

    function renderFrame(t) {
      ctx.clearRect(0, 0, cw, ch);
      drawFlaskWatermark();

      for (let i = 0; i < particles.length; i += 1) {
        const p = particles[i];
        if (!reduced) {
          p.phase += 0.02;
          p.x += p.vx + Math.sin(p.phase) * 0.22;
          p.y += p.vy;

          if (pointer.active) {
            const dx = pointer.x - p.x;
            const dy = pointer.y - p.y;
            const distSq = dx * dx + dy * dy;
            if (distSq < 32000 && distSq > 4) {
              const dist = Math.sqrt(distSq);
              const pull = (1 - dist / 180) * 0.18;
              p.vx += (dx / dist) * pull;
              p.vy += (dy / dist) * pull * 0.5;
            }
          }
          p.vx *= 0.985;
          p.vy = p.rising ? Math.max(-1.45, Math.min(-0.22, p.vy)) : Math.min(1.1, Math.max(0.18, p.vy));

          if ((p.rising && p.y < -20) || (!p.rising && p.y > ch + 20) || p.x < -40 || p.x > cw + 40) {
            particles[i] = spawn(false);
          }
        }

        const glow = p.rising ? "255, 106, 43" : "61, 214, 140";
        const a = p.alpha * (0.75 + 0.25 * Math.sin(p.phase + t * 0.002));
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(${glow}, ${a.toFixed(3)})`;
        ctx.fill();

        if (p.r > 2.2) {
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.r * 3.1, 0, Math.PI * 2);
          ctx.fillStyle = `rgba(${glow}, ${(a * 0.16).toFixed(3)})`;
          ctx.fill();
        }
      }
    }

    function loop(t) {
      if (!heroVisible || document.hidden) {
        rafId = 0;
        return;
      }
      renderFrame(t);
      rafId = requestAnimationFrame(loop);
    }

    resize();
    for (let i = 0; i < COUNT; i += 1) particles.push(spawn(true));
    renderFrame(0);

    if (!reduced) {
      rafId = requestAnimationFrame(loop);
      window.addEventListener("resize", resize, { passive: true });
      if (heroEl) {
        heroEl.addEventListener("pointermove", (e) => {
          const r = canvas.getBoundingClientRect();
          pointer.x = e.clientX - r.left;
          pointer.y = e.clientY - r.top;
          pointer.active = true;
        });
        heroEl.addEventListener("pointerleave", () => {
          pointer.active = false;
        });
      }
    }

    if ("IntersectionObserver" in window && heroEl) {
      const hio = new IntersectionObserver(
        (entries) => {
          heroVisible = entries[0].isIntersecting;
          if (heroVisible && !reduced && !rafId && !document.hidden) {
            rafId = requestAnimationFrame(loop);
          }
        },
        { threshold: 0.02 }
      );
      hio.observe(heroEl);
    }

    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && heroVisible && !reduced && !rafId) {
        rafId = requestAnimationFrame(loop);
      }
    });
  }

  /* -------------------------------------------------------------
     6. Screens tabs (accessible tablist + keyboard arrows)
  ------------------------------------------------------------- */
  const tabList = document.querySelector(".screen-tabs");
  const tabs = [...document.querySelectorAll('.screen-tabs [role="tab"]')];
  const figures = [...document.querySelectorAll(".shot-figure")];
  const panel = document.getElementById("panel-screen");

  function selectTab(tab) {
    const key = tab.dataset.shot;
    tabs.forEach((t) => {
      const on = t === tab;
      t.setAttribute("aria-selected", on ? "true" : "false");
      t.tabIndex = on ? 0 : -1;
    });
    figures.forEach((f) => {
      const match = f.dataset.shot === key;
      f.hidden = !match;
      f.classList.toggle("active", match);
    });
    if (panel) panel.setAttribute("aria-labelledby", tab.id);
  }

  tabs.forEach((t, idx) => {
    t.tabIndex = idx === 0 ? 0 : -1;
    t.addEventListener("click", () => selectTab(t));
  });

  if (tabList) {
    tabList.addEventListener("keydown", (e) => {
      const i = tabs.indexOf(document.activeElement);
      if (i < 0) return;
      let next = -1;
      if (e.key === "ArrowRight") next = (i + 1) % tabs.length;
      else if (e.key === "ArrowLeft") next = (i - 1 + tabs.length) % tabs.length;
      else if (e.key === "Home") next = 0;
      else if (e.key === "End") next = tabs.length - 1;
      if (next >= 0) {
        e.preventDefault();
        tabs[next].focus();
        selectTab(tabs[next]);
      }
    });
  }

  /* -------------------------------------------------------------
     7. Copy buttons (Clipboard API + textarea fallback for plain HTTP)
  ------------------------------------------------------------- */
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).catch(() => fallbackCopy(text));
    }
    return fallbackCopy(text);
  }

  function fallbackCopy(text) {
    return new Promise((resolve, reject) => {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
        resolve();
      } catch (err) {
        reject(err);
      } finally {
        ta.remove();
      }
    });
  }

  document.querySelectorAll(".copy-btn").forEach((btn) => {
    let resetTimer = null;
    btn.addEventListener("click", () => {
      const text = btn.dataset.copy || "";
      copyText(text).then(() => {
        btn.textContent = "Copied";
        btn.classList.add("copied");
        clearTimeout(resetTimer);
        resetTimer = setTimeout(() => {
          btn.textContent = "Copy";
          btn.classList.remove("copied");
        }, 1800);
      });
    });
  });
})();
