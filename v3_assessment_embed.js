/*! SYRA V3.1 assessment collector. UI only — residual score comes from the backend. */
(function (global) {
  "use strict";

  const VERSION = "AIRA-DDA-3.0";
  const FACT_CHOICES = ["Yes", "No", "Not sure"];
  const IMPACT_CHOICES = ["1", "2", "3", "4", "5", "N/A"];
  const SCORE_CHOICES = ["1", "2", "3", "4", "5"];

  const esc = (s) =>
    String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function styleOnce() {
    if (document.getElementById("syra-v3-style")) return;
    const css = document.createElement("style");
    css.id = "syra-v3-style";
    css.textContent = `
.v3-wrap{display:flex;flex-direction:column;gap:12px}
.v3-step{font-size:12px;color:var(--pro-muted,#616772);margin:0}
.v3-title{font-size:15px;font-weight:700;margin:0}
.v3-help{font-size:12.5px;color:var(--pro-muted,#616772);margin:0;line-height:1.45}
.v3-card{border:1px solid var(--pro-line,#e5e5ea);border-radius:10px;padding:10px 12px;background:var(--pro-surface,#fff)}
.v3-card h4{margin:0 0 4px;font-size:13.5px}
.v3-card p{margin:0 0 8px;font-size:12px;color:var(--pro-muted,#616772);line-height:1.4}
.v3-row{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0}
.v3-chip{border:1px solid var(--pro-line-2,#cfcfd5);background:var(--pro-surface,#fff);border-radius:999px;padding:5px 10px;font:inherit;font-size:12.5px;cursor:pointer}
.v3-chip.on{border-color:var(--pro-brand,#b3124c);background:var(--pro-brand-soft,#fbd3e3);color:var(--pro-brand-ink,#9c0f42);font-weight:650}
.v3-in,.v3-ta{width:100%;box-sizing:border-box;margin-top:6px;padding:7px 9px;border:1px solid var(--pro-line-2,#cfcfd5);border-radius:8px;font:inherit;font-size:13px}
.v3-ta{min-height:52px;resize:vertical}
.v3-foot{display:flex;justify-content:space-between;gap:8px;align-items:center}
.v3-err{color:var(--pro-err,#b3124c);font-size:12.5px;margin:0}
`;
    document.head.appendChild(css);
  }

  function chips(name, choices, value, onPick) {
    return `<div class="v3-row" data-chip="${esc(name)}">${choices
      .map((c) => `<button type="button" class="v3-chip${value === c ? " on" : ""}" data-v="${esc(c)}">${esc(c)}</button>`)
      .join("")}</div>`;
  }

  async function loadSchema(apiFetch) {
    const response = await apiFetch("/methodology");
    if (!response.ok) throw new Error("V3 methodology schema could not be loaded.");
    return response.json();
  }

  async function loadStep3(apiFetch, answers) {
    const response = await apiFetch("/adaptive/evaluate", {
      method: "POST",
      body: JSON.stringify({ answers: answers || {} }),
    });
    if (!response.ok) throw new Error("Step 3 facts could not be evaluated.");
    return response.json();
  }

  function rated(rating, source, rationale, naReason) {
    if (String(rating).toUpperCase() === "N/A") {
      return { rating: "N/A", naReason: naReason || "", source: source || "Requester declaration", rationale: rationale || naReason || "" };
    }
    return { rating: Number(rating), source: source || "Requester declaration", rationale: rationale || "" };
  }

  function mount(host, opts) {
    styleOnce();
    const apiFetch = opts.apiFetch;
    const adaptiveAnswers = opts.adaptiveAnswers || {};
    const ownerDefault = opts.ownerName || "Business owner";
    let schema = null;
    let step3 = null;
    let page = 0;
    const state = {
      facts: {},
      impact: {},
      likelihood: {},
      controls: {},
      scenariosReviewed: "",
      hasMaterial: "",
      scenario: { id: "SC-01", material: "No", event: "", impact: "", likelihood: "", control: "", status: "", basis: "" },
      attestation: "",
    };

    const pages = ["facts", "impact", "likelihood", "controls", "scenarios", "attest"];

    function requiredFacts() {
      return (schema.facts || []).filter((f) => f.required);
    }

    function missing() {
      const kind = pages[page];
      if (kind === "facts") {
        return requiredFacts()
          .filter((f) => !FACT_CHOICES.includes(state.facts[f.id]))
          .map((f) => f.label);
      }
      if (kind === "impact") {
        return (schema.impact || [])
          .filter((c) => {
            const row = state.impact[c.id] || {};
            if (!IMPACT_CHOICES.includes(String(row.rating))) return true;
            if (String(row.rating) === "N/A" && !String(row.naReason || "").trim()) return true;
            return false;
          })
          .map((c) => c.name);
      }
      if (kind === "likelihood") {
        return (schema.likelihood || []).filter((c) => !SCORE_CHOICES.includes(String((state.likelihood[c.id] || {}).rating))).map((c) => c.name);
      }
      if (kind === "controls") {
        const statuses = schema.controlStatuses || [];
        return (schema.controls || [])
          .filter((c) => {
            const row = state.controls[c.id] || {};
            if (!statuses.includes(row.status)) return true;
            if (row.status === "Implemented & self-tested" || row.status === "Implemented; not tested") {
              if (!SCORE_CHOICES.includes(String(row.declared)) || !String(row.basis || "").trim() || !String(row.owner || "").trim()) return true;
            }
            return false;
          })
          .map((c) => c.name);
      }
      if (kind === "scenarios") {
        if (state.scenariosReviewed !== "Yes") return ["Material scenarios reviewed"];
        if (state.hasMaterial !== "Yes" && state.hasMaterial !== "No") return ["Whether any scenario is material"];
        if (state.hasMaterial === "Yes") {
          const s = state.scenario;
          const need = [];
          if (!s.event.trim()) need.push("Material scenario consequence");
          if (!SCORE_CHOICES.includes(String(s.impact))) need.push("Scenario impact");
          if (!SCORE_CHOICES.includes(String(s.likelihood))) need.push("Scenario likelihood");
          if (!(schema.controlStatuses || []).includes(s.status)) need.push("Scenario control status");
          if ((s.status === "Implemented & self-tested" || s.status === "Implemented; not tested") && !SCORE_CHOICES.includes(String(s.control))) {
            need.push("Scenario control rating");
          }
          if (!s.basis.trim()) need.push("Scenario basis");
          return need;
        }
        return [];
      }
      if (kind === "attest" && state.attestation !== "Yes") return ["Requester attestation"];
      return [];
    }

    function buildAssessment() {
      const impact = {};
      (schema.impact || []).forEach((c) => {
        const row = state.impact[c.id] || {};
        const scaleText = row.rating && row.rating !== "N/A" ? (c.scales || {})[String(row.rating)] : row.naReason;
        impact[c.id] = rated(row.rating, "Requester declaration", scaleText || c.name, row.naReason);
      });
      const likelihood = {};
      (schema.likelihood || []).forEach((c) => {
        const row = state.likelihood[c.id] || {};
        likelihood[c.id] = rated(row.rating, "Requester declaration", (c.scales || {})[String(row.rating)] || c.name);
      });
      const controls = {};
      (schema.controls || []).forEach((c) => {
        const row = state.controls[c.id] || {};
        controls[c.id] = {
          declared: row.declared ? Number(row.declared) : "",
          status: row.status || "",
          basis: row.basis || row.status || "",
          owner: row.owner || ownerDefault,
        };
      });
      const scenarios =
        state.hasMaterial === "Yes"
          ? [
              {
                id: "SC-01",
                material: "Yes",
                event: state.scenario.event,
                impact: Number(state.scenario.impact),
                likelihood: Number(state.scenario.likelihood),
                control: state.scenario.control ? Number(state.scenario.control) : "",
                status: state.scenario.status,
                basis: state.scenario.basis,
              },
            ]
          : [{ id: "SC-01", material: "No" }];
      return {
        facts: { ...state.facts },
        impact,
        likelihood,
        controls,
        scenarios,
        scenariosReviewed: state.scenariosReviewed,
        attestation: state.attestation,
        screening: (step3 && (step3.v3Screening || (step3.screeningBridge || {}).screening)) || {},
      };
    }

    function renderFacts() {
      return requiredFacts()
        .map((f) => {
          const mapped = state.facts[f.id] || "";
          return `<div class="v3-card"><h4>${esc(f.id)} · ${esc(f.label)}</h4><p>${esc(f.guidance || "")}</p>${chips(
            "fact:" + f.id,
            FACT_CHOICES,
            mapped,
          )}</div>`;
        })
        .join("");
    }

    function renderImpact() {
      return (schema.impact || [])
        .map((c) => {
          const row = state.impact[c.id] || {};
          const scale = row.rating && row.rating !== "N/A" ? (c.scales || {})[String(row.rating)] : "";
          return `<div class="v3-card"><h4>${esc(c.id)} · ${esc(c.name)}</h4><p>${esc(c.groupLabel || "")}. ${esc(c.note || "Rate 1–5 against the V3.1 impact scale. N/A needs a reason.")}</p>${chips(
            "impact:" + c.id,
            IMPACT_CHOICES,
            String(row.rating || ""),
          )}${scale ? `<p>${esc(scale)}</p>` : ""}${
            String(row.rating) === "N/A"
              ? `<textarea class="v3-ta" data-na="${esc(c.id)}" placeholder="Why this impact criterion does not apply">${esc(row.naReason || "")}</textarea>`
              : ""
          }</div>`;
        })
        .join("");
    }

    function renderLikelihood() {
      return (schema.likelihood || [])
        .map((c) => {
          const row = state.likelihood[c.id] || {};
          const scale = row.rating ? (c.scales || {})[String(row.rating)] : "";
          return `<div class="v3-card"><h4>${esc(c.id)} · ${esc(c.name)}</h4><p>${esc(c.groupLabel || "")}. ${esc(c.note || "Rate 1–5 against the V3.1 likelihood scale.")}</p>${chips(
            "like:" + c.id,
            SCORE_CHOICES,
            String(row.rating || ""),
          )}${scale ? `<p>${esc(scale)}</p>` : ""}</div>`;
        })
        .join("");
    }

    function renderControls() {
      const statuses = schema.controlStatuses || [];
      return (schema.controls || [])
        .map((c) => {
          const row = state.controls[c.id] || {};
          const implemented = row.status === "Implemented & self-tested" || row.status === "Implemented; not tested";
          return `<div class="v3-card"><h4>${esc(c.id)} · ${esc(c.name)}</h4><p>1 is strongest, 5 is absent. Untested controls cannot be treated as strong.</p>${chips(
            "cstat:" + c.id,
            statuses,
            row.status || "",
          )}${
            implemented
              ? `${chips("cdecl:" + c.id, SCORE_CHOICES, String(row.declared || ""))}<input class="v3-in" data-basis="${esc(c.id)}" placeholder="Basis for this control rating" value="${esc(
                  row.basis || "",
                )}"><input class="v3-in" data-owner="${esc(c.id)}" placeholder="Control owner" value="${esc(row.owner || ownerDefault)}">`
              : ""
          }</div>`;
        })
        .join("");
    }

    function renderScenarios() {
      const statuses = schema.controlStatuses || [];
      const s = state.scenario;
      const implemented = s.status === "Implemented & self-tested" || s.status === "Implemented; not tested";
      return `<div class="v3-card"><h4>Have material scenarios been reviewed?</h4>${chips("scenerev", ["Yes", "No"], state.scenariosReviewed)}</div>
        <div class="v3-card"><h4>Is any recorded scenario material?</h4>${chips("scenem", ["Yes", "No"], state.hasMaterial)}</div>
        ${
          state.hasMaterial === "Yes"
            ? `<div class="v3-card"><h4>Material scenario SC-01</h4>
              <textarea class="v3-ta" data-scene="event" placeholder="Specific consequence">${esc(s.event)}</textarea>
              <p>Impact</p>${chips("scenei", SCORE_CHOICES, String(s.impact || ""))}
              <p>Likelihood</p>${chips("scenel", SCORE_CHOICES, String(s.likelihood || ""))}
              <p>Control status</p>${chips("scenes", statuses, s.status || "")}
              ${implemented ? `<p>Control rating</p>${chips("scenec", SCORE_CHOICES, String(s.control || ""))}` : ""}
              <input class="v3-in" data-scene="basis" placeholder="Basis / source" value="${esc(s.basis)}">
            </div>`
            : ""
        }`;
    }

    function renderAttest() {
      return `<div class="v3-card"><h4>Requester attestation</h4><p>I confirm the ratings, facts, control declarations and scenarios above. Residual risk stays provisional until RAIO reviews the case. Specialist gates remain independent of the numeric tier.</p>${chips(
        "attest",
        ["Yes", "No"],
        state.attestation,
      )}</div>`;
    }

    function titleFor(kind) {
      return {
        facts: "Confirm V3.1 system and security facts",
        impact: "Rate 25 impact criteria",
        likelihood: "Rate 10 likelihood criteria",
        controls: "Declare five control categories",
        scenarios: "Review material scenarios",
        attest: "Attest the assessment inputs",
      }[kind];
    }

    function helpFor(kind) {
      return {
        facts: "Step 3 captured these as facts only. Confirm Yes / No. Not sure stays unresolved and blocks a final tier.",
        impact: "Use the V3.1 impact scales. Justified N/A is left out of the group average. Each impact group still needs at least one scored criterion.",
        likelihood: "Likelihood cannot be N/A. Rate every driver 1–5.",
        controls: "These ratings are self-attested. RAIO does not independently test controls.",
        scenarios: "The highest material scenario tier can raise the final tier above the aggregate residual score.",
        attest: "The backend calculates AIRA-DDA-3.0 only after these inputs are complete.",
      }[kind];
    }

    function bodyFor(kind) {
      if (kind === "facts") return renderFacts();
      if (kind === "impact") return renderImpact();
      if (kind === "likelihood") return renderLikelihood();
      if (kind === "controls") return renderControls();
      if (kind === "scenarios") return renderScenarios();
      return renderAttest();
    }

    function bind() {
      host.querySelectorAll("[data-chip]").forEach((row) => {
        row.onclick = (e) => {
          const btn = e.target.closest(".v3-chip");
          if (!btn) return;
          const key = row.getAttribute("data-chip");
          const value = btn.getAttribute("data-v");
          if (key.startsWith("fact:")) state.facts[key.slice(5)] = value;
          else if (key.startsWith("impact:")) {
            const id = key.slice(7);
            state.impact[id] = Object.assign({}, state.impact[id], { rating: value });
          } else if (key.startsWith("like:")) state.likelihood[key.slice(5)] = { rating: value };
          else if (key.startsWith("cstat:")) {
            const id = key.slice(6);
            state.controls[id] = Object.assign({}, state.controls[id], { status: value });
          } else if (key.startsWith("cdecl:")) {
            const id = key.slice(6);
            state.controls[id] = Object.assign({}, state.controls[id], { declared: value });
          } else if (key === "scenerev") state.scenariosReviewed = value;
          else if (key === "scenem") state.hasMaterial = value;
          else if (key === "scenei") state.scenario.impact = value;
          else if (key === "scenel") state.scenario.likelihood = value;
          else if (key === "scenes") state.scenario.status = value;
          else if (key === "scenec") state.scenario.control = value;
          else if (key === "attest") state.attestation = value;
          draw();
        };
      });
      host.querySelectorAll("[data-na]").forEach((el) => {
        el.oninput = () => {
          const id = el.getAttribute("data-na");
          state.impact[id] = Object.assign({}, state.impact[id], { naReason: el.value });
        };
      });
      host.querySelectorAll("[data-basis]").forEach((el) => {
        el.oninput = () => {
          const id = el.getAttribute("data-basis");
          state.controls[id] = Object.assign({}, state.controls[id], { basis: el.value });
        };
      });
      host.querySelectorAll("[data-owner]").forEach((el) => {
        el.oninput = () => {
          const id = el.getAttribute("data-owner");
          state.controls[id] = Object.assign({}, state.controls[id], { owner: el.value });
        };
      });
      host.querySelectorAll("[data-scene]").forEach((el) => {
        el.oninput = () => {
          state.scenario[el.getAttribute("data-scene")] = el.value;
        };
      });
      const back = host.querySelector("[data-v3-back]");
      const next = host.querySelector("[data-v3-next]");
      if (back)
        back.onclick = () => {
          page = Math.max(0, page - 1);
          draw();
        };
      if (next)
        next.onclick = () => {
          const miss = missing();
          if (miss.length) {
            const err = host.querySelector(".v3-err");
            if (err) err.textContent = "Still needed: " + miss.slice(0, 4).join(", ") + (miss.length > 4 ? "…" : "");
            return;
          }
          if (page < pages.length - 1) {
            page += 1;
            draw();
            return;
          }
          if (opts.onComplete) opts.onComplete(buildAssessment());
        };
    }

    function draw() {
      const kind = pages[page];
      host.innerHTML = `<div class="v3-wrap">
        <p class="v3-step">V3.1 assessment · step ${page + 1} of ${pages.length}</p>
        <h3 class="v3-title">${esc(titleFor(kind))}</h3>
        <p class="v3-help">${esc(helpFor(kind))}</p>
        ${bodyFor(kind)}
        <p class="v3-err"></p>
        <div class="v3-foot">
          <button type="button" class="btn" data-v3-back ${page === 0 ? "disabled" : ""}>Back</button>
          <button type="button" class="btn primary" data-v3-next>${page === pages.length - 1 ? "Confirm assessment" : "Next"}</button>
        </div>
      </div>`;
      bind();
    }

    host.innerHTML = `<p class="v3-help">Loading V3.1 scales and Step 3 facts…</p>`;
    Promise.all([loadSchema(apiFetch), loadStep3(apiFetch, adaptiveAnswers.answers || adaptiveAnswers)])
      .then(([loadedSchema, evaluated]) => {
        schema = loadedSchema;
        step3 = evaluated;
        state.facts = Object.assign({}, evaluated.v3Facts || {});
        requiredFacts().forEach((f) => {
          if (!FACT_CHOICES.includes(state.facts[f.id])) state.facts[f.id] = "";
        });
        draw();
      })
      .catch((err) => {
        host.innerHTML = `<p class="v3-err">${esc(err.message || "V3 assessment could not start.")}</p>`;
      });
  }

  global.SyraV3 = { VERSION, mount };
})(window);
