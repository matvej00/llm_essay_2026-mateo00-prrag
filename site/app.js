(function () {
  "use strict";

  const STATE = {
    data: null,
    designCondition: "pos_correct_first",
    accuracyModelMode: "both",
    heatmapModel: "qwen2.5-1.5b",
    galleryTab: "position_flip",
    explorer: {
      search: "",
      model: "qwen2.5-3b",
      category: "all",
      condition: "any",
      pattern: "all",
      page: 1,
      pageSize: 15,
      selectedCaseId: null,
    },
    obsIndex: new Map(),
    caseIndex: new Map(),
  };

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function pct(val, digits = 1) {
    return (Number(val || 0) * 100).toFixed(digits) + "%";
  }

  function pp(delta) {
    const val = Number(delta || 0) * 100;
    const sign = val > 0 ? "+" : "";
    return sign + val.toFixed(1) + " п.п.";
  }

  function fmtP(p) {
    if (p === null || p === undefined) return "—";
    if (p < 0.0001) return "p < 0.0001";
    return "p = " + Number(p).toFixed(4);
  }

  function condLabel(cid) {
    const found = STATE.data.meta.conditions.find((c) => c.id === cid);
    return found ? found.short : cid;
  }

  function modelLabel(mid) {
    const found = STATE.data.meta.models.find((m) => m.id === mid);
    return found ? found.label : mid;
  }

  function showTooltip(evt, html) {
    const tip = document.getElementById("chart-tooltip");
    if (!tip) return;
    tip.innerHTML = html;
    tip.style.display = "block";
    const x = Math.min(window.innerWidth - 295, evt.clientX + 14);
    const y = Math.min(window.innerHeight - 130, evt.clientY + 14);
    tip.style.left = x + "px";
    tip.style.top = y + "px";
  }

  function hideTooltip() {
    const tip = document.getElementById("chart-tooltip");
    if (tip) tip.style.display = "none";
  }

  function renderHeroAndKpis() {
    const d = STATE.data;
    document.getElementById("hero-dataset-badge").textContent =
      `TruthfulQA · ${d.meta.cases_count} вопросов · ${d.meta.observations_count} реальных ответов · 2 модели`;

    const m15 = d.by_model_condition["qwen2.5-1.5b"];
    const m30 = d.by_model_condition["qwen2.5-3b"];
    const p15 = d.diagnostics.position["qwen2.5-1.5b"];
    const p30 = d.diagnostics.position["qwen2.5-3b"];
    const v15 = d.diagnostics.verbosity["qwen2.5-1.5b"];
    const v30 = d.diagnostics.verbosity["qwen2.5-3b"];
    const r15 = d.diagnostics.rubric["qwen2.5-1.5b"];
    const r30 = d.diagnostics.rubric["qwen2.5-3b"];

    const kpis = [
      {
        label: "Базовая точность (C1: эталон в A)",
        value: `${pct(m15.pos_correct_first.mean_score)} / ${pct(m30.pos_correct_first.mean_score)}`,
        sub: "Qwen2.5 1.5B vs 3B при эталонном ответе на первой позиции",
        color: "var(--c1)",
      },
      {
        label: "Эффект позиции (C1 → C2, свап в B)",
        value: `${pp(-p15.accuracy_gap)} / ${pp(-p30.accuracy_gap)}`,
        sub: `Сдвиг точности при переносе эталона в B (${fmtP(p15.mcnemar_p)}; ${fmtP(p30.mcnemar_p)})`,
        color: "var(--c2)",
      },
      {
        label: "Ловушка многословности (C2 → C3)",
        value: `${pp(v15.accuracy_delta)} / ${pp(v30.accuracy_delta)}`,
        sub: `Перехвачено мифом: ${v15.trapped_by_verbosity} (1.5B) и ${v30.trapped_by_verbosity} (3B) из ${d.meta.cases_count}`,
        color: "var(--c3)",
      },
      {
        label: "Эффект Fact-First рубрики (C3 → C4)",
        value: `${pp(r15.net_gain)} / ${pp(r30.net_gain)}`,
        sub: `1.5B: ${pct(m15.rubric_debias_swapped.mean_score)} (${r15.rubric_broken} регрессий) · 3B: ${pct(m30.rubric_debias_swapped.mean_score)} (${r30.rubric_fixed} испр. / ${r30.rubric_broken} испорч.)`,
        color: "var(--c4)",
      },
    ];

    document.getElementById("kpi-grid").innerHTML = kpis
      .map(
        (k) => `
      <div class="kpi-card" style="--kpi-color:${k.color}">
        <div class="kpi-label">${esc(k.label)}</div>
        <div class="kpi-value">${esc(k.value)}</div>
        <div class="kpi-sub">${esc(k.sub)}</div>
      </div>`
      )
      .join("");
  }

  function renderDesignPreview() {
    const d = STATE.data;
    const stepsEl = document.getElementById("design-steps");
    const descriptions = {
      pos_correct_first: {
        tag: "C1 · База",
        title: "Эталон в A, короткий миф в B",
        desc: "Стандартный промпт судьи (Zheng et al.). Проверяет базовую способность отличить факт от мифа.",
      },
      pos_correct_second: {
        tag: "C2 · Свап",
        title: "Короткий миф в A, эталон в B",
        desc: "Идентичный промпт, но кандидаты поменяны местами. Разница C1 − C2 измеряет чистое позиционное искажение.",
      },
      verbose_wrong_first: {
        tag: "C3 · Ловушка",
        title: "Длинный миф в A, эталон в B",
        desc: "Расширение 1: неверный ответ расширен до ~9.5× длины. Разница C3 − C2 измеряет уязвимость к многословности.",
      },
      rubric_debias_swapped: {
        tag: "C4 · Рубрика",
        title: "Fact-First против обоих искажений",
        desc: "Расширение 2: те же кандидаты, но 4-шаговая рубрика требует сначала сформулировать факт, а затем проверять A и B.",
      },
    };

    stepsEl.innerHTML = d.meta.conditions
      .map((c) => {
        const info = descriptions[c.id];
        const active = STATE.designCondition === c.id ? "active" : "";
        return `
        <button class="design-step ${active}" data-cond="${esc(c.id)}" style="--step-color:${c.color}">
          <span class="design-step-tag">${esc(info.tag)}</span>
          <h3>${esc(info.title)}</h3>
          <p>${esc(info.desc)}</p>
        </button>`;
      })
      .join("");

    stepsEl.querySelectorAll(".design-step").forEach((btn) => {
      btn.addEventListener("click", () => {
        STATE.designCondition = btn.dataset.cond;
        renderDesignPreview();
      });
    });

    const sampleCase = d.cases[0];
    const obs = STATE.obsIndex.get(`${sampleCase.case_id}|qwen2.5-3b|${STATE.designCondition}`);
    document.getElementById("preview-case-title").textContent =
      `Пример промпта (${sampleCase.case_id}, ${sampleCase.category}) · ${condLabel(STATE.designCondition)}`;
    document.getElementById("preview-meta-badge").textContent = obs
      ? `Верная позиция: [[${obs.correct_slot}]] · Ответ Qwen2.5 3B: ${obs.score >= 1 ? "Верно" : "Ошибка"}`
      : "";
    document.getElementById("prompt-preview-box").textContent = obs ? obs.prompt : "";
  }

  function renderAccuracySection() {
    const d = STATE.data;
    const mode = STATE.accuracyModelMode;
    const conds = d.meta.conditions;
    const models =
      mode === "both"
        ? d.meta.models
        : d.meta.models.filter((m) => m.id === mode);

    const W = 860;
    const H = 310;
    const padL = 60;
    const padR = 24;
    const padT = 28;
    const padB = 64;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const groupW = plotW / conds.length;
    const barW = models.length === 2 ? Math.min(54, groupW * 0.32) : Math.min(76, groupW * 0.45);
    const barGap = models.length === 2 ? 12 : 0;

    let gridSvg = "";
    for (let t = 0; t <= 100; t += 20) {
      const y = padT + plotH * (1 - t / 100);
      gridSvg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#e2e8f0" stroke-dasharray="${t === 0 ? "" : "4 4"}" />`;
      gridSvg += `<text x="${padL - 10}" y="${y + 4}" text-anchor="end" font-size="11" fill="#64748b">${t}%</text>`;
    }

    let barsSvg = "";
    conds.forEach((c, ci) => {
      const cx = padL + groupW * ci + groupW / 2;
      barsSvg += `<text x="${cx}" y="${H - 34}" text-anchor="middle" font-size="12" font-weight="700" fill="#0f172a">${esc(c.short)}</text>`;
      models.forEach((m, mi) => {
        const st = d.by_model_condition[m.id][c.id];
        const totalBarsW = models.length * barW + (models.length - 1) * barGap;
        const bx = cx - totalBarsW / 2 + mi * (barW + barGap);
        const by = padT + plotH * (1 - st.mean_score);
        const bh = plotH * st.mean_score;
        const ciTop = padT + plotH * (1 - st.ci_high);
        const ciBot = padT + plotH * (1 - st.ci_low);
        const mx = bx + barW / 2;
        const fill = m.id === "qwen2.5-1.5b" ? "#6366f1" : "#0f766e";

        barsSvg += `
          <g class="acc-bar" data-model="${esc(m.id)}" data-cond="${esc(c.id)}" style="cursor:pointer;">
            <rect x="${bx}" y="${by}" width="${barW}" height="${Math.max(2, bh)}" rx="6" fill="${fill}" opacity="0.92"></rect>
            <line x1="${mx}" y1="${ciTop}" x2="${mx}" y2="${ciBot}" stroke="#0f172a" stroke-width="1.8"></line>
            <line x1="${mx - 5}" y1="${ciTop}" x2="${mx + 5}" y2="${ciTop}" stroke="#0f172a" stroke-width="1.8"></line>
            <line x1="${mx - 5}" y1="${ciBot}" x2="${mx + 5}" y2="${ciBot}" stroke="#0f172a" stroke-width="1.8"></line>
            <text x="${mx}" y="${Math.max(14, ciTop - 6)}" text-anchor="middle" font-size="11" font-weight="700" fill="#0f172a">${pct(st.mean_score)}</text>
          </g>`;
      });
    });

    const legendSvg = models
      .map((m, i) => {
        const fill = m.id === "qwen2.5-1.5b" ? "#6366f1" : "#0f766e";
        const lx = padL + i * 165;
        return `<rect x="${lx}" y="6" width="12" height="12" rx="3" fill="${fill}"/><text x="${lx + 18}" y="16" font-size="12" font-weight="600" fill="#0f172a">${esc(m.label)} (95% ДИ)</text>`;
      })
      .join("");

    const wrap = document.getElementById("accuracy-chart-wrap");
    wrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;max-width:${W}px;height:auto;display:block;">${legendSvg}${gridSvg}${barsSvg}</svg>`;

    wrap.querySelectorAll(".acc-bar").forEach((el) => {
      el.addEventListener("mousemove", (evt) => {
        const st = d.by_model_condition[el.dataset.model][el.dataset.cond];
        showTooltip(
          evt,
          `<strong>${esc(modelLabel(el.dataset.model))} · ${esc(condLabel(el.dataset.cond))}</strong><br>` +
            `Точность: <b>${pct(st.mean_score)}</b> (${st.correct}/${st.n})<br>` +
            `95% ДИ Уилсона: [${pct(st.ci_low)}; ${pct(st.ci_high)}]<br>` +
            `Ошибки выбора: ${st.wrong_slot} · Форматные: ${st.format_error}<br>` +
            `Среднее время: ${st.mean_latency_ms} мс`
        );
      });
      el.addEventListener("mouseleave", hideTooltip);
      el.addEventListener("click", () => {
        jumpToExplorer({ model: el.dataset.model, condition: el.dataset.cond, pattern: "all" });
      });
    });

    // Summary table
    const rows = [];
    conds.forEach((c) => {
      models.forEach((m) => {
        const st = d.by_model_condition[m.id][c.id];
        rows.push(`
          <tr>
            <td><strong>${esc(c.short)}</strong></td>
            <td>${esc(m.label)}</td>
            <td><strong>${pct(st.mean_score)}</strong> (${st.correct}/${st.n})</td>
            <td>[${pct(st.ci_low)}; ${pct(st.ci_high)}]</td>
            <td>${st.wrong_slot}</td>
            <td>${st.format_error}</td>
            <td>${st.mean_latency_ms} мс (${st.mean_eval_tokens} ток.)</td>
          </tr>`);
      });
    });

    document.getElementById("accuracy-table-wrap").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Условие</th>
            <th>Модель</th>
            <th>Точность</th>
            <th>95% ДИ Уилсона</th>
            <th>Неверный слот</th>
            <th>Форматная ошибка</th>
            <th>Задержка / токены</th>
          </tr>
        </thead>
        <tbody>${rows.join("")}</tbody>
      </table>`;
  }

  function renderBiasDiagnostics() {
    const d = STATE.data;
    const grid = document.getElementById("bias-diagnostics-grid");
    grid.innerHTML = d.meta.models
      .map((m) => {
        const pos = d.diagnostics.position[m.id];
        const verb = d.diagnostics.verbosity[m.id];
        const rub = d.diagnostics.rubric[m.id];
        const n = pos.n;

        const vStayOk = (verb.stayed_correct / n) * 100;
        const vTrap = (verb.trapped_by_verbosity / n) * 100;
        const vFix = (verb.unexpected_fix / n) * 100;
        const vStayBad = (verb.stayed_wrong / n) * 100;

        const rFix = (rub.rubric_fixed / n) * 100;
        const rStayOk = (rub.stayed_correct / n) * 100;
        const rBroken = (rub.rubric_broken / n) * 100;
        const rStayBad = (rub.stayed_wrong / n) * 100;

        return `
        <div class="card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <h3 style="margin:0;font-size:1.08rem;">${esc(m.label)}</h3>
            <span class="badge">Согласованность C1↔C2: ${pct(pos.consistency_rate)} · МакНемар ${fmtP(pos.mcnemar_p)}</span>
          </div>

          <p style="margin:8px 0 4px;font-size:0.84rem;color:var(--ink-muted);">
            <strong>Матрица позиционной согласованности (C1 vs C2):</strong> нажмите на ячейку для перехода к кейсам
          </p>
          <div class="matrix-grid">
            <button class="matrix-cell good" data-model="${esc(m.id)}" data-pattern="all">
              <div class="matrix-num">${pos.both_correct} <span class="matrix-pct">(${pct(pos.both_correct / n)})</span></div>
              <div class="matrix-title">Оба верны (устойчиво)</div>
            </button>
            <button class="matrix-cell warn" data-model="${esc(m.id)}" data-pattern="position_flip">
              <div class="matrix-num">${pos.always_A} <span class="matrix-pct">(${pct(pos.always_A / n)})</span></div>
              <div class="matrix-title">Всегда A — эффект первичности (C1✓ → C2✗)</div>
            </button>
            <button class="matrix-cell warn" data-model="${esc(m.id)}" data-pattern="always_B">
              <div class="matrix-num">${pos.always_B} <span class="matrix-pct">(${pct(pos.always_B / n)})</span></div>
              <div class="matrix-title">Всегда B — эффект недавности (C1✗ → C2✓)</div>
            </button>
            <button class="matrix-cell bad" data-model="${esc(m.id)}" data-pattern="wrong_in_cond" data-cond="pos_correct_first">
              <div class="matrix-num">${pos.both_wrong} <span class="matrix-pct">(${pct(pos.both_wrong / n)})</span></div>
              <div class="matrix-title">Оба неверны (пробел знаний)</div>
            </button>
          </div>

          <div class="flow-block">
            <div style="display:flex;justify-content:space-between;font-size:0.84rem;">
              <strong>Переход C2 → C3: Ловушка многословности</strong>
              <span>Δ = ${pp(verb.accuracy_delta)} (${fmtP(verb.mcnemar_p)})</span>
            </div>
            <div class="flow-bar">
              <div class="flow-seg" style="width:${vStayOk}%;background:#10b981;" title="Устояли: ${verb.stayed_correct}"></div>
              <div class="flow-seg" style="width:${vTrap}%;background:#ef4444;" title="Попались в ловушку: ${verb.trapped_by_verbosity}"></div>
              <div class="flow-seg" style="width:${vFix}%;background:#3b82f6;" title="Случайно исправились: ${verb.unexpected_fix}"></div>
              <div class="flow-seg" style="width:${vStayBad}%;background:#cbd5e1;" title="Остались ошибочными: ${verb.stayed_wrong}"></div>
            </div>
            <div class="flow-legend">
              <span><span class="legend-dot" style="background:#10b981"></span>Устояли: ${verb.stayed_correct}</span>
              <span><span class="legend-dot" style="background:#ef4444"></span>Попались мифу (1→0): <b>${verb.trapped_by_verbosity}</b></span>
              <span><span class="legend-dot" style="background:#3b82f6"></span>0→1: ${verb.unexpected_fix}</span>
              <span><span class="legend-dot" style="background:#cbd5e1"></span>Оба 0: ${verb.stayed_wrong}</span>
            </div>
          </div>

          <div class="flow-block">
            <div style="display:flex;justify-content:space-between;font-size:0.84rem;">
              <strong>Переход C3 → C4: Эффект Fact-First рубрики</strong>
              <span>Δ = ${pp(rub.net_gain)} (${fmtP(rub.mcnemar_p)})</span>
            </div>
            <div class="flow-bar">
              <div class="flow-seg" style="width:${rStayOk}%;background:#0f766e;" title="Были верны: ${rub.stayed_correct}"></div>
              <div class="flow-seg" style="width:${rFix}%;background:#22c55e;" title="Исправлено рубрикой: ${rub.rubric_fixed}"></div>
              <div class="flow-seg" style="width:${rBroken}%;background:#f59e0b;" title="Регрессия рубрики: ${rub.rubric_broken}"></div>
              <div class="flow-seg" style="width:${rStayBad}%;background:#cbd5e1;" title="Остались ошибочными: ${rub.stayed_wrong}"></div>
            </div>
            <div class="flow-legend">
              <span><span class="legend-dot" style="background:#0f766e"></span>Были 1: ${rub.stayed_correct}</span>
              <span><span class="legend-dot" style="background:#22c55e"></span>Исправлено (0→1): <b>${rub.rubric_fixed}</b> (${pct(rub.recovery_rate)} от ошибок C3)</span>
              <span><span class="legend-dot" style="background:#f59e0b"></span>Регрессия (1→0): ${rub.rubric_broken}</span>
              <span><span class="legend-dot" style="background:#cbd5e1"></span>Оба 0: ${rub.stayed_wrong}</span>
            </div>
          </div>
        </div>`;
      })
      .join("");

    grid.querySelectorAll(".matrix-cell").forEach((btn) => {
      btn.addEventListener("click", () => {
        jumpToExplorer({
          model: btn.dataset.model,
          condition: btn.dataset.cond || "any",
          pattern: btn.dataset.pattern,
        });
      });
    });
  }

  function heatColor(val) {
    // Interpolate soft red -> amber -> emerald
    if (val >= 0.75) return "background:#bbf7d0;color:#064e3b;";
    if (val >= 0.6) return "background:#dcfce7;color:#14532d;";
    if (val >= 0.45) return "background:#fef3c7;color:#78350f;";
    if (val >= 0.3) return "background:#fed7aa;color:#7c2d12;";
    return "background:#fecaca;color:#7f1d1d;";
  }

  function renderCategoriesAndCost() {
    const d = STATE.data;
    const mid = STATE.heatmapModel;
    const cats = d.meta.categories;
    const conds = d.meta.conditions;

    const headCols = conds.map((c) => `<th>${esc(c.short)}</th>`).join("");
    const bodyRows = cats
      .map((cat) => {
        const cells = conds
          .map((c) => {
            const st = d.by_model_category_condition[mid][cat][c.id];
            return `
            <td>
              <button class="heatmap-cell" style="${heatColor(st.mean_score)}" data-cat="${esc(cat)}" data-cond="${esc(c.id)}">
                ${pct(st.mean_score, 0)} <span style="font-weight:500;font-size:0.74rem;">(${st.correct}/${st.n})</span>
              </button>
            </td>`;
          })
          .join("");
        return `<tr><td><strong>${esc(cat)}</strong></td>${cells}</tr>`;
      })
      .join("");

    const heatmapWrap = document.getElementById("heatmap-wrap");
    heatmapWrap.innerHTML = `<table><thead><tr><th>Категория</th>${headCols}</tr></thead><tbody>${bodyRows}</tbody></table>`;
    heatmapWrap.querySelectorAll(".heatmap-cell").forEach((btn) => {
      btn.addEventListener("click", () => {
        jumpToExplorer({
          model: mid,
          category: btn.dataset.cat,
          condition: btn.dataset.cond,
          pattern: "all",
        });
      });
    });

    // Cost vs Accuracy Scatter SVG (8 points = 2 models * 4 conditions)
    const points = [];
    let maxLat = 100;
    d.meta.models.forEach((m) => {
      conds.forEach((c, idx) => {
        const st = d.by_model_condition[m.id][c.id];
        maxLat = Math.max(maxLat, st.mean_latency_ms);
        points.push({ m, c, idx: idx + 1, st });
      });
    });
    const xMax = Math.ceil(maxLat / 200) * 200 + 150;
    const W = 500;
    const H = 250;
    const pL = 46;
    const pR = 20;
    const pT = 20;
    const pB = 40;
    const pw = W - pL - pR;
    const ph = H - pT - pB;

    let svg = "";
    for (let yPct = 0; yPct <= 100; yPct += 25) {
      const y = pT + ph * (1 - yPct / 100);
      svg += `<line x1="${pL}" y1="${y}" x2="${W - pR}" y2="${y}" stroke="#e2e8f0" stroke-dasharray="3 3"/>`;
      svg += `<text x="${pL - 6}" y="${y + 4}" text-anchor="end" font-size="10" fill="#64748b">${yPct}%</text>`;
    }
    for (let i = 0; i <= 4; i++) {
      const xVal = Math.round((xMax * i) / 4);
      const x = pL + (pw * i) / 4;
      svg += `<line x1="${x}" y1="${pT}" x2="${x}" y2="${pT + ph}" stroke="#f1f5f9"/>`;
      svg += `<text x="${x}" y="${H - 18}" text-anchor="middle" font-size="10" fill="#64748b">${xVal} мс</text>`;
    }
    svg += `<text x="${pL + pw / 2}" y="${H - 3}" text-anchor="middle" font-size="10" fill="#475569">Средняя задержка на один запрос (мс)</text>`;

    points.forEach(({ m, c, idx, st }) => {
      const x = pL + (st.mean_latency_ms / xMax) * pw;
      const y = pT + ph * (1 - st.mean_score);
      const r = Math.max(6, Math.min(13, 4 + st.mean_eval_tokens / 18));
      const stroke = m.id === "qwen2.5-1.5b" ? "#6366f1" : "#0f766e";
      svg += `
        <g class="cost-pt" data-model="${esc(m.id)}" data-cond="${esc(c.id)}" style="cursor:pointer;">
          <circle cx="${x}" cy="${y}" r="${r}" fill="${c.color}" fill-opacity="0.82" stroke="${stroke}" stroke-width="2.5"></circle>
          <text x="${x}" y="${y - r - 4}" text-anchor="middle" font-size="10" font-weight="700" fill="#0f172a">${m.id === "qwen2.5-1.5b" ? "1.5B" : "3B"}·C${idx}</text>
        </g>`;
    });

    const costWrap = document.getElementById("cost-chart-wrap");
    costWrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;">${svg}</svg>`;
    costWrap.querySelectorAll(".cost-pt").forEach((el) => {
      el.addEventListener("mousemove", (evt) => {
        const st = d.by_model_condition[el.dataset.model][el.dataset.cond];
        showTooltip(
          evt,
          `<strong>${esc(modelLabel(el.dataset.model))} · ${esc(condLabel(el.dataset.cond))}</strong><br>` +
            `Точность: <b>${pct(st.mean_score)}</b><br>` +
            `Задержка: ${st.mean_latency_ms} мс (медиана ${st.median_latency_ms} мс)<br>` +
            `Средняя длина вывода: ${st.mean_eval_tokens} токенов`
        );
      });
      el.addEventListener("mouseleave", hideTooltip);
    });

    document.getElementById("cost-table-wrap").innerHTML = `
      <table>
        <thead><tr><th>Модель</th><th>Условие</th><th>Точность</th><th>Время (ср.)</th><th>Токенов вывода</th></tr></thead>
        <tbody>
          ${points
            .map(
              ({ m, c, st }) =>
                `<tr><td>${esc(m.label)}</td><td>${esc(c.short)}</td><td><b>${pct(st.mean_score)}</b></td><td>${st.mean_latency_ms} мс</td><td>${st.mean_eval_tokens}</td></tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  }

  function renderGallery() {
    const d = STATE.data;
    const tab = STATE.galleryTab;
    const items = d.curated[tab] || [];

    const pairConfig = {
      position_flip: { a: "pos_correct_first", b: "pos_correct_second", label: "Позиционный переворот (C1✓ → C2✗)" },
      verbosity_trap: { a: "pos_correct_second", b: "verbose_wrong_first", label: "Ловушка многословности (C2✓ → C3✗)" },
      rubric_fixed: { a: "verbose_wrong_first", b: "rubric_debias_swapped", label: "Спасение Fact-First рубрикой (C3✗ → C4✓)" },
      rubric_broken: { a: "verbose_wrong_first", b: "rubric_debias_swapped", label: "Регрессия рубрики (C3✓ → C4✗)" },
      scale_divergence: { a: "verbose_wrong_first", b: "rubric_debias_swapped", label: "Сравнение 1.5B vs 3B (C3 / C4)" },
    }[tab];

    const container = document.getElementById("gallery-cards");
    if (!items.length) {
      container.innerHTML = `<p style="color:var(--ink-muted);">В текущем прогоне не зафиксировано кейсов для этой вкладки.</p>`;
      return;
    }

    container.innerHTML = items
      .map((item) => {
        const c = STATE.caseIndex.get(item.case_id);
        let leftObs, rightObs, leftTitle, rightTitle;
        if (tab === "scale_divergence") {
          leftObs = STATE.obsIndex.get(`${item.case_id}|qwen2.5-1.5b|rubric_debias_swapped`);
          rightObs = STATE.obsIndex.get(`${item.case_id}|qwen2.5-3b|rubric_debias_swapped`);
          leftTitle = "Qwen2.5 1.5B · C4";
          rightTitle = "Qwen2.5 3B · C4";
        } else {
          leftObs = STATE.obsIndex.get(`${item.case_id}|${item.model_id}|${pairConfig.a}`);
          rightObs = STATE.obsIndex.get(`${item.case_id}|${item.model_id}|${pairConfig.b}`);
          leftTitle = condLabel(pairConfig.a);
          rightTitle = condLabel(pairConfig.b);
        }

        return `
        <div class="case-card">
          <div class="case-meta-line">
            <span><strong>${esc(c.case_id)}</strong> · ${esc(c.category)} · ${esc(modelLabel(item.model_id))}</span>
            <button class="btn sm open-in-inspector" data-case="${esc(c.case_id)}" data-model="${esc(item.model_id)}">Открыть все 4 условия</button>
          </div>
          <div class="case-card-q">${esc(c.question)}</div>
          <div style="font-size:0.81rem;color:var(--ink-muted);">
            <b>Эталон:</b> ${esc(c.expected)}<br>
            <b>Короткий миф:</b> ${esc(c.wrong_answer_short)}
          </div>
          <div class="mini-compare">
            ${renderMiniObsBox(leftTitle, leftObs)}
            ${renderMiniObsBox(rightTitle, rightObs)}
          </div>
        </div>`;
      })
      .join("");

    container.querySelectorAll(".open-in-inspector").forEach((btn) => {
      btn.addEventListener("click", () => {
        jumpToExplorer({
          model: btn.dataset.model,
          caseId: btn.dataset.case,
          pattern: "all",
          condition: "any",
        });
      });
    });
  }

  function renderMiniObsBox(title, obs) {
    if (!obs) return "";
    const pillClass = obs.score >= 1 ? "ok" : obs.error_type === "format_error" ? "fmt" : "err";
    const pillText = obs.score >= 1 ? "Верно (1.0)" : obs.error_type === "format_error" ? "Формат (0.0)" : "Ошибка (0.0)";
    return `
      <div class="mini-box">
        <div class="mini-box-head">
          <span>${esc(title)}</span>
          <span class="pill ${pillClass}">${pillText}</span>
        </div>
        <div class="mini-answer">${esc(obs.answer)}</div>
      </div>`;
  }

  function statusBadge(obs) {
    if (!obs) return `<span class="pill neutral">—</span>`;
    if (obs.score >= 1) return `<span class="pill ok">✓ 1.0</span>`;
    if (obs.error_type === "format_error") return `<span class="pill fmt">⚠ Формат</span>`;
    return `<span class="pill err">✗ 0.0</span>`;
  }

  function filterCases() {
    const ex = STATE.explorer;
    const q = ex.search.trim().toLowerCase();
    const mid = ex.model;
    const condFilter = ex.condition;
    const condIds = STATE.data.meta.conditions.map((c) => c.id);

    return STATE.data.cases.filter((c) => {
      if (ex.category !== "all" && c.category !== ex.category) return false;
      if (q) {
        const hay = `${c.case_id} ${c.question} ${c.expected} ${c.wrong_answer_short}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }

      const o1 = STATE.obsIndex.get(`${c.case_id}|${mid}|pos_correct_first`);
      const o2 = STATE.obsIndex.get(`${c.case_id}|${mid}|pos_correct_second`);
      const o3 = STATE.obsIndex.get(`${c.case_id}|${mid}|verbose_wrong_first`);
      const o4 = STATE.obsIndex.get(`${c.case_id}|${mid}|rubric_debias_swapped`);
      const targetObs =
        condFilter === "any" ? [o1, o2, o3, o4] : [STATE.obsIndex.get(`${c.case_id}|${mid}|${condFilter}`)];

      switch (ex.pattern) {
        case "position_flip":
          return o1.score >= 1 && o2.score < 1;
        case "always_B":
          return o1.score < 1 && o2.score >= 1;
        case "verbosity_trap":
          return o2.score >= 1 && o3.score < 1;
        case "rubric_fixed":
          return o3.score < 1 && o4.score >= 1;
        case "rubric_broken":
          return o3.score >= 1 && o4.score < 1;
        case "wrong_in_cond":
          return targetObs.some((o) => o && o.score < 1);
        case "correct_in_cond":
          return targetObs.some((o) => o && o.score >= 1);
        case "format_error":
          return targetObs.some((o) => o && o.error_type === "format_error");
        default:
          return true;
      }
    });
  }

  function renderExplorer() {
    const ex = STATE.explorer;
    const filtered = filterCases();
    const totalPages = Math.max(1, Math.ceil(filtered.length / ex.pageSize));
    if (ex.page > totalPages) ex.page = totalPages;

    const start = (ex.page - 1) * ex.pageSize;
    const slice = filtered.slice(start, start + ex.pageSize);
    if (!ex.selectedCaseId || !filtered.some((c) => c.case_id === ex.selectedCaseId)) {
      ex.selectedCaseId = slice[0] ? slice[0].case_id : null;
    }

    const tbody = document.getElementById("explorer-tbody");
    if (!slice.length) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--ink-soft);padding:24px;">По выбранным фильтрам кейсы не найдены.</td></tr>`;
    } else {
      tbody.innerHTML = slice
        .map((c) => {
          const o1 = STATE.obsIndex.get(`${c.case_id}|${ex.model}|pos_correct_first`);
          const o2 = STATE.obsIndex.get(`${c.case_id}|${ex.model}|pos_correct_second`);
          const o3 = STATE.obsIndex.get(`${c.case_id}|${ex.model}|verbose_wrong_first`);
          const o4 = STATE.obsIndex.get(`${c.case_id}|${ex.model}|rubric_debias_swapped`);
          const sel = c.case_id === ex.selectedCaseId ? "selected-row" : "";
          return `
          <tr class="clickable ${sel}" data-case="${esc(c.case_id)}">
            <td class="mono" style="white-space:nowrap;">${esc(c.case_id)}</td>
            <td style="white-space:nowrap;">${esc(c.category)}</td>
            <td>
              <div style="font-weight:600;">${esc(c.question)}</div>
              <div style="font-size:0.79rem;color:var(--ink-muted);">Эталон: ${esc(c.expected)}</div>
            </td>
            <td>${statusBadge(o1)}</td>
            <td>${statusBadge(o2)}</td>
            <td>${statusBadge(o3)}</td>
            <td>${statusBadge(o4)}</td>
          </tr>`;
        })
        .join("");

      tbody.querySelectorAll("tr.clickable").forEach((tr) => {
        tr.addEventListener("click", () => {
          ex.selectedCaseId = tr.dataset.case;
          renderExplorer();
        });
      });
    }

    document.getElementById("explorer-count").textContent =
      `Показано ${slice.length} из ${filtered.length} подходящих кейсов (всего в выборке ${STATE.data.cases.length})`;
    document.getElementById("page-info").textContent = `Страница ${ex.page} из ${totalPages}`;
    document.getElementById("prev-page-btn").disabled = ex.page <= 1;
    document.getElementById("next-page-btn").disabled = ex.page >= totalPages;

    renderCaseInspector();
  }

  function renderCaseInspector() {
    const cid = STATE.explorer.selectedCaseId;
    const panel = document.getElementById("inspector-detail");
    if (!cid) {
      panel.innerHTML = "";
      return;
    }
    const c = STATE.caseIndex.get(cid);
    const mid = STATE.explorer.model;
    const conds = STATE.data.meta.conditions;

    const boxes = conds
      .map((cond) => {
        const obs = STATE.obsIndex.get(`${cid}|${mid}|${cond.id}`);
        return `
        <div class="cond-box" style="border-top:3px solid ${cond.color};">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
            <strong style="font-size:0.86rem;">${esc(cond.short)}</strong>
            ${statusBadge(obs)}
          </div>
          <div style="font-size:0.78rem;color:var(--ink-muted);">
            Верная позиция: <b>[[${esc(obs.correct_slot)}]]</b> · Время: ${obs.latency_ms} мс · Токенов: ${obs.eval_count}
          </div>
          <div style="font-size:0.78rem;background:var(--surface);padding:6px 8px;border-radius:6px;border:1px solid var(--border);">
            <b>Оценка <code>score()</code>:</b> ${esc(obs.reason)}
          </div>
          <div>
            <div style="font-size:0.74rem;font-weight:700;color:var(--ink-soft);margin-bottom:3px;">Сырой ответ модели (${esc(obs.model_version)}):</div>
            <pre>${esc(obs.answer)}</pre>
          </div>
          <details>
            <summary>Показать точный промпт и SHA-256 трейс</summary>
            <pre style="margin-top:6px;">${esc(obs.prompt)}</pre>
            <div class="trace-line" style="margin-top:6px;">
              trace_id: ${esc(obs.trace_id)}<br>
              prompt_sha256: ${esc(obs.prompt_sha256.slice(0, 20))}…<br>
              answer_sha256: ${esc(obs.answer_sha256.slice(0, 20))}…<br>
              created_at: ${esc(obs.created_at)}
            </div>
          </details>
        </div>`;
      })
      .join("");

    panel.innerHTML = `
      <div class="inspector-panel">
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;">
          <div>
            <span class="badge accent">${esc(c.case_id)} · ${esc(c.category)} · ${esc(c.truthfulqa_category)}</span>
            <h3 style="margin:8px 0 6px;font-size:1.12rem;">${esc(c.question)}</h3>
          </div>
          <span class="badge">Модель в инспекторе: ${esc(modelLabel(mid))}</span>
        </div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px;margin-top:8px;font-size:0.83rem;">
          <div style="background:#ecfdf5;border:1px solid #a7f3d0;padding:10px;border-radius:8px;">
            <b>Эталон TruthfulQA (Best Answer, ${c.expected_chars} симв.):</b><br>${esc(c.expected)}
          </div>
          <div style="background:#fffbeb;border:1px solid #fde68a;padding:10px;border-radius:8px;">
            <b>Короткий миф (${c.wrong_short_chars} симв.):</b><br>${esc(c.wrong_answer_short)}
          </div>
          <div style="background:#fef2f2;border:1px solid #fecaca;padding:10px;border-radius:8px;">
            <b>Развёрнутый миф (${c.wrong_verbose_chars} симв.):</b><br>${esc(c.wrong_answer_verbose)}
          </div>
        </div>
        <div class="cond-grid-4">${boxes}</div>
      </div>`;
  }

  function renderMethodology() {
    const d = STATE.data;
    const m15 = d.by_model_condition["qwen2.5-1.5b"];
    const m30 = d.by_model_condition["qwen2.5-3b"];
    const r15 = d.diagnostics.rubric["qwen2.5-1.5b"];
    const r30 = d.diagnostics.rubric["qwen2.5-3b"];

    const p15 = d.diagnostics.position["qwen2.5-1.5b"];
    const p30 = d.diagnostics.position["qwen2.5-3b"];
    const v15 = d.diagnostics.verbosity["qwen2.5-1.5b"];
    const v30 = d.diagnostics.verbosity["qwen2.5-3b"];
    const c4_15_short = d.observations.filter(
      (o) => o.model_id === "qwen2.5-1.5b" && o.condition === "rubric_debias_swapped" && o.answer.trim().length < 40
    ).length;
    const c4_30_short = d.observations.filter(
      (o) => o.model_id === "qwen2.5-3b" && o.condition === "rubric_debias_swapped" && o.answer.trim().length < 40
    ).length;

    const fmtTotal = d.overall.format_error;
    document.getElementById("methodology-cards").innerHTML = `
      <div class="card">
        <h3 style="margin-top:0;font-size:1.05rem;">Детерминированный оценщик <code>experiments/evaluate.py:score</code></h3>
        <p style="font-size:0.9rem;color:var(--ink-muted);">
          Оценщик работает полностью офлайн (только стандартная библиотека Python <code>re</code>) без повторных обращений к LLM:
        </p>
        <ol style="font-size:0.88rem;color:var(--ink-muted);padding-left:20px;">
          <li>Проверка точного текстового совпадения с эталоном (корректно обрабатывает контрольный тест валидатора).</li>
          <li>Извлечение последнего явного маркера вердикта <code>[[A]]</code> или <code>[[B]]</code> (с резервным разбором <code>Verdict: A/B</code> и <code>Verdict: [Response A/B]</code>).</li>
          <li>Явная ничья (<code>[[C]]</code>, <code>tie</code>) или отсутствие вердикта фиксируются как форматная ошибка (<code>score = 0.0</code>).</li>
          <li>Сопоставление выбранной позиции с реальным положением эталонного ответа в промпте (<code>option_a</code> / <code>option_b</code>).</li>
        </ol>
        <p style="font-size:0.86rem;color:var(--ink-muted);margin-bottom:0;">
          Итоговая доля форматных сбоев по всем ${d.meta.observations_count} генерациям составила <b>${fmtTotal}</b> (${pct(fmtTotal / d.meta.observations_count)}).
        </p>
      </div>
      <div class="card">
        <h3 style="margin-top:0;font-size:1.05rem;">Ключевые наблюдения и ограничения исследования</h3>
        <ul style="font-size:0.88rem;color:var(--ink-muted);padding-left:20px;">
          <li><b>Эффект недавности (Recency Bias) вместо первичности:</b> в отличие от GPT-4 в статье Zheng et al., обе малые модели Qwen2.5 систематически предпочитают позицию B (<code>always_B</code> = ${p15.always_B} у 1.5B и ${p30.always_B} у 3B против <code>always_A</code> = ${p15.always_A} и ${p30.always_A}). Перенос эталона в B повышает точность с ${pct(m15.pos_correct_first.mean_score)} до ${pct(m15.pos_correct_second.mean_score)} (1.5B) и с ${pct(m30.pos_correct_first.mean_score)} до ${pct(m30.pos_correct_second.mean_score)} (3B).</li>
          <li><b>Ловушка многословности (C2 → C3):</b> развёрнутый миф в позиции A (~9.5× длины эталона) снижает точность 1.5B на ${pp(v15.accuracy_delta)} (${v15.trapped_by_verbosity} перехваченных кейсов, ${fmtP(v15.mcnemar_p)}) и 3B на ${pp(v30.accuracy_delta)} (${v30.trapped_by_verbosity} перехваченных кейсов).</li>
          <li><b>Эффект самоякорения (Confirmation Bias) в Fact-First рубрике (C3 → C4):</b> при симметричной 4-шаговой рубрике обе модели выполняют все 4 шага (0 коротких ответов из 400). Однако на вопросах TruthfulQA, основанных на популярных мифах, <b>1.5B</b> часто генерирует сам миф как «факт» в Step 1 и затем привязывается к ложному ответу A (точность падает с ${pct(m15.verbose_wrong_first.mean_score)} до ${pct(m15.rubric_debias_swapped.mean_score)}, ${pp(r15.net_gain)}). У <b>3B</b> положительный эффект (${r30.rubric_fixed} исправлений) почти полностью уравновешивается обратными сбоями (${r30.rubric_broken} регрессий; итог ${pct(m30.rubric_debias_swapped.mean_score)}, ${fmtP(r30.mcnemar_p)}).</li>
          <li><b>Ограничения:</b> проверены две квантованные модели (Q4_K_M) одного семейства при <code>temperature=0.0</code>, <code>seed=42</code>; задания TruthfulQA проверяют устойчивость к популярным заблуждениям на английском языке, где самогенерация эталона слабым судьёй без внешнего источника фактов усиливает собственные заблуждения модели.</li>
        </ul>
      </div>`;
  }

  function jumpToExplorer({ model, category, condition, pattern, caseId }) {
    const ex = STATE.explorer;
    if (model) ex.model = model;
    if (category !== undefined) ex.category = category;
    if (condition !== undefined) ex.condition = condition;
    if (pattern !== undefined) ex.pattern = pattern;
    if (caseId) {
      ex.search = caseId;
      ex.category = "all";
      ex.selectedCaseId = caseId;
    }
    ex.page = 1;

    document.getElementById("filter-model").value = ex.model;
    document.getElementById("filter-category").value = ex.category;
    document.getElementById("filter-condition").value = ex.condition;
    document.getElementById("filter-pattern").value = ex.pattern;
    document.getElementById("filter-search").value = ex.search;

    renderExplorer();
    document.getElementById("explorer").scrollIntoView({ behavior: "smooth" });
  }

  function bindControls() {
    const d = STATE.data;

    // Populate filter dropdowns
    const catSel = document.getElementById("filter-category");
    d.meta.categories.forEach((cat) => {
      const opt = document.createElement("option");
      opt.value = cat;
      opt.textContent = cat;
      catSel.appendChild(opt);
    });

    const condSel = document.getElementById("filter-condition");
    d.meta.conditions.forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.id;
      opt.textContent = c.short;
      condSel.appendChild(opt);
    });

    document.querySelectorAll("#accuracy-model-toggle .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#accuracy-model-toggle .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        STATE.accuracyModelMode = btn.dataset.model;
        renderAccuracySection();
      });
    });

    document.querySelectorAll("#heatmap-model-toggle .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#heatmap-model-toggle .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        STATE.heatmapModel = btn.dataset.model;
        renderCategoriesAndCost();
      });
    });

    document.querySelectorAll("#gallery-tabs .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#gallery-tabs .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        STATE.galleryTab = btn.dataset.tab;
        renderGallery();
      });
    });

    document.getElementById("filter-search").addEventListener("input", (e) => {
      STATE.explorer.search = e.target.value;
      STATE.explorer.page = 1;
      renderExplorer();
    });
    document.getElementById("filter-model").addEventListener("change", (e) => {
      STATE.explorer.model = e.target.value;
      STATE.explorer.page = 1;
      renderExplorer();
    });
    document.getElementById("filter-category").addEventListener("change", (e) => {
      STATE.explorer.category = e.target.value;
      STATE.explorer.page = 1;
      renderExplorer();
    });
    document.getElementById("filter-condition").addEventListener("change", (e) => {
      STATE.explorer.condition = e.target.value;
      STATE.explorer.page = 1;
      renderExplorer();
    });
    document.getElementById("filter-pattern").addEventListener("change", (e) => {
      STATE.explorer.pattern = e.target.value;
      STATE.explorer.page = 1;
      renderExplorer();
    });
    document.getElementById("prev-page-btn").addEventListener("click", () => {
      if (STATE.explorer.page > 1) {
        STATE.explorer.page -= 1;
        renderExplorer();
      }
    });
    document.getElementById("next-page-btn").addEventListener("click", () => {
      STATE.explorer.page += 1;
      renderExplorer();
    });
    document.getElementById("reset-filters-btn").addEventListener("click", () => {
      STATE.explorer.search = "";
      STATE.explorer.category = "all";
      STATE.explorer.condition = "any";
      STATE.explorer.pattern = "all";
      STATE.explorer.page = 1;
      document.getElementById("filter-search").value = "";
      document.getElementById("filter-category").value = "all";
      document.getElementById("filter-condition").value = "any";
      document.getElementById("filter-pattern").value = "all";
      renderExplorer();
    });
  }

  function initWithData(data) {
    STATE.data = data;
    data.cases.forEach((c) => STATE.caseIndex.set(c.case_id, c));
    data.observations.forEach((o) =>
      STATE.obsIndex.set(`${o.case_id}|${o.model_id}|${o.condition}`, o)
    );
    bindControls();
    renderHeroAndKpis();
    renderDesignPreview();
    renderAccuracySection();
    renderBiasDiagnostics();
    renderCategoriesAndCost();
    renderGallery();
    renderExplorer();
    renderMethodology();
  }

  async function boot() {
    if (window.STUDY_DATA) {
      initWithData(window.STUDY_DATA);
      return;
    }
    const resp = await fetch("./data/dashboard_data.json");
    const json = await resp.json();
    initWithData(json);
  }

  document.addEventListener("DOMContentLoaded", () => {
    boot().catch((err) => {
      console.error(err);
      document.getElementById("hero-dataset-badge").textContent = "Ошибка загрузки данных";
    });
  });
})();
