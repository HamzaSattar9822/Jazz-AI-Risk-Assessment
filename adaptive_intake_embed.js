/*! Syra adaptive intake embed — used by main portal on localhost */
(function (global) {
  'use strict';
  const QUESTION_BANK = [{"id": "C1", "kind": "multi", "type": "Core", "card": "AI use", "question": "What will the AI do?", "questionHelp": "Choose the tasks the AI is expected to perform. Include actions it can take directly, not just its intended use.", "answerHelp": "Drafts: content for a person to use. Advice: suggestions, not final decisions. Decisions: approves, rejects or determines outcomes. Changes: updates records, transactions or system settings. Not sure: confirm with the solution owner.", "showWhen": "Always", "captureLimitation": "Data / Decision / Action context; confirms AI role — No score inferred", "options": [["draft", "Create drafts or summaries"], ["advise", "Give advice or recommendations"], ["decide", "Make or approve decisions"], ["act", "Change data or systems"], ["unknown", "Not sure"]], "exclusive": ["unknown"]}, {"id": "C2", "kind": "multi", "type": "Core", "card": "Information", "question": "What information will the AI use or produce?", "questionHelp": "Include inputs, generated outputs and information stored in logs. Select every category the AI may see, create or infer.", "answerHelp": "Public only: published non-personal material. Internal: non-public business content. Personal: identifiable people. Financial: billing/payment data. Restricted: CNIC, CDR or location records. Secrets: credentials/tokens. Critical telecom: essential network or service data. Not sure: classification unconfirmed.", "showWhen": "Always", "captureLimitation": "Data types, personal information, restricted records, financial data, credentials, critical telecom — Select no-personal condition only when public-only explicitly confirmed", "options": [["public", "Approved public, non-personal information only"], ["internal", "Internal business information"], ["personal", "Customer or employee personal information"], ["financial", "Financial or payment information"], ["sensitive", "CNIC, CDR, location or restricted records"], ["secrets", "Passwords, API keys or secrets"], ["cti", "Critical telecom information"], ["unknown", "Not sure"]], "exclusive": ["public", "unknown"]}, {"id": "C3", "kind": "single", "type": "Core", "card": "Access", "question": "Who could use or trigger this AI?", "questionHelp": "Identify who can start an AI request or cause it to act. Consider both direct users and connected systems.", "answerHelp": "Named: limited approved staff. Multiple teams: wider internal access. Customers/partners: external permitted users. Public internet: potentially accessible without being on JazzWorld's internal network. Not sure: access audience not confirmed.", "showWhen": "Always", "captureLimitation": "Access/exposure; possible internet-facing indicator — Does not prove web/mobile/API architecture", "options": [["named", "Named authorized employees"], ["broad", "Multiple internal teams"], ["customers", "Customers or business partners"], ["public", "Anyone on the public internet"], ["unknown", "Not sure"]]}, {"id": "C4", "kind": "multi", "type": "Core", "card": "Consequences", "question": "Who or what could be affected if the AI is wrong?", "questionHelp": "Consider a realistic serious error, unfair output or unintended action, even if the AI is meant to support rather than replace a person.", "answerHelp": "Internal only: no credible wider effect. Customers: service or account outcomes. Employees: workplace outcomes. Disadvantaged people: greater difficulty avoiding or correcting harm. Money/eligibility: charges or access decisions. Essential services: telecom disruption. Not sure: impact unclear.", "showWhen": "Always", "captureLimitation": "Impacted people, services and decision context — Does not set consequence severity or population scale", "options": [["internal", "Internal work only"], ["customers", "Customers or customer services"], ["employees", "Employees"], ["vulnerable", "People who may be particularly disadvantaged"], ["money", "Payments, pricing or eligibility"], ["essential", "Essential telecom services or critical operations"], ["unknown", "Not sure"]], "exclusive": ["internal", "unknown"]}, {"id": "C5", "kind": "single", "type": "Core", "card": "Human control", "question": "What can the AI do before a person approves it?", "questionHelp": "Describe the AI's actual authority before someone can check its work, rather than what users are expected to do.", "answerHelp": "Drafts: no live decision or change. Recommendations: human decides whether to act. After approval: a person authorizes the specific change first. Without approval: AI can make the outcome effective itself. Not sure: approval timing is unknown.", "showWhen": "Always", "captureLimitation": "Decision and action autonomy; review timing indicator — Control effectiveness still self-attested separately", "options": [["draft", "Create drafts only"], ["advice", "Recommend actions for human approval"], ["approval", "Change records or systems only after approval"], ["autonomous", "Make decisions or changes without prior approval"], ["unknown", "Not sure"]]}, {"id": "C6", "kind": "composite", "type": "Core", "card": "Provider & location", "question": "Who builds or hosts the AI, and where can its information go?", "questionHelp": "Identify who develops, operates or supports the AI and whether prompts, outputs, logs, backups or support access may involve another country.", "answerHelp": "Build: who creates the solution. Host/operate: who runs it. External AI: third-party model or service. Pakistan only: all relevant processing and remote access remain local. Outside Pakistan: any overseas processing, storage or support. Not sure: location not confirmed.", "showWhen": "Always", "captureLimitation": "Hosting, vendor roles, cross-border processing — Hosting location alone never proves data residency", "groups": [{"key": "roles", "label": "Development and hosting · Select all that apply", "kind": "multi", "exclusive": ["unknown"], "options": [["internalBuild", "JazzWorld develops"], ["vendorBuild", "External supplier develops"], ["internalHost", "JazzWorld hosts or operates"], ["vendorHost", "External supplier hosts or supports"], ["externalAI", "External AI service used"], ["unknown", "Not sure"]]}, {"key": "location", "label": "Data processing and remote access location · Choose one", "kind": "single", "options": [["pakistan", "Pakistan only"], ["overseas", "Outside Pakistan"], ["unknown", "Not sure"]]}]}, {"id": "C7", "kind": "single", "type": "Core", "card": "Disruption", "question": "If the AI fails, how difficult is it to continue the work?", "questionHelp": "Think about what happens if the AI is unavailable or repeatedly wrong, including whether the work can continue manually or through another system.", "answerHelp": "Minor: work continues normally. Temporary: fallback exists but causes delay. Significant: important work is disrupted. Critical: essential telecom or other critical operations may stop. Not sure: recovery impact unconfirmed.", "showWhen": "Always", "captureLimitation": "Operational dependency and recovery context — Specialist still rates risk impact", "options": [["minor", "Minor inconvenience"], ["delayed", "Temporary delay with an available alternative"], ["material", "Significant business disruption"], ["critical", "Critical service interruption"], ["unknown", "Not sure"]]}, {"id": "C8", "kind": "single", "type": "Core", "card": "Restrictions", "question": "Do you know of any legal, regulatory or JazzWorld policy restriction on this AI use?", "questionHelp": "Flag any known concern about using this AI, its information or its outputs under applicable rules, contracts or internal policies.", "answerHelp": "No known restriction: you are unaware of a concern, not formally clearing the use. May apply: a possible restriction needs review. Not sure: legal or policy applicability has not been checked.", "showWhen": "Always", "captureLimitation": "Known restriction / legal hold; triggers review — Requester view is not a legal determination", "options": [["no", "No known restriction"], ["yes", "A restriction may apply"], ["unknown", "Not sure"]]}, {"id": "F1", "kind": "single", "type": "Conditional", "card": "Personal inference", "question": "Could the AI identify people or infer personal details by combining information?", "questionHelp": "Consider whether AI can recognize an individual or predict personal characteristics even when one input alone does not identify them.", "answerHelp": "Yes: AI can link records to a person or infer details about them. No: neither identification nor personal inference is possible for this use. Not sure: ask the data or solution owner.", "showWhen": "C2 contains personal or restricted data", "captureLimitation": "Profiling/inference detail — No follow-up if absence of all personal data is confirmed", "options": [["yes", "Yes"], ["no", "No"], ["unknown", "Not sure"]]}, {"id": "F2", "kind": "composite", "type": "Conditional", "card": "External provider", "question": "Will an outside AI provider receive information or logs, and is it approved for this use?", "questionHelp": "Check separately whether an external provider can receive or access information and whether its intended use has been authorized.", "answerHelp": "Access Yes: provider can see prompts, uploads, outputs, logs or support data. Access No: no such access. Approved: provider and intended use are authorized; a vendor contract alone is insufficient. Not approved/Not sure: do not assume permission.", "showWhen": "C6 indicates external supplier/service", "captureLimitation": "External AI data transfer and approval facts — Do not assume an approved provider cannot access data", "groups": [{"key": "access", "label": "External provider access · Choose one", "kind": "single", "options": [["yes", "Yes"], ["no", "No"], ["unknown", "Not sure"]]}, {"key": "approved", "label": "Provider approval for this use · Choose one", "kind": "single", "options": [["yes", "Approved"], ["no", "Not approved"], ["unknown", "Not sure"]]}]}, {"id": "F3", "kind": "single", "type": "Conditional", "card": "Overseas access", "question": "Which countries may process, store or remotely access AI data or logs?", "questionHelp": "Consider every location involved in model requests, storage, backups and remote technical support—not only where the main application runs.", "answerHelp": "Pakistan only: processing, storage and access remain in Pakistan. Outside Pakistan: any overseas data handling or remote access; name the country. Not sure: location must be confirmed. Local hosting alone does not prove Pakistan-only processing.", "showWhen": "C6 does not confirm Pakistan-only scope", "captureLimitation": "Overseas access; sovereignty detail — Cross-border remains separately captured from hosting", "options": [["pakistan", "Pakistan only"], ["overseas", "Outside Pakistan (specify country/countries)"], ["unknown", "Not sure"]]}, {"id": "F4", "kind": "single", "type": "Conditional", "card": "Reach", "question": "About how many people or records could a significant AI error affect?", "questionHelp": "Estimate the maximum realistic number affected before an error is detected and corrected, rather than the AI's total lifetime users.", "answerHelp": "Very few: isolated cases. Small group: limited team or set of records. Many: substantial group across a service or business area. Large-scale: mass customer or organization-wide effect. Not sure: estimate needs confirmation.", "showWhen": "C4 identifies individuals, customer or essential-service effects", "captureLimitation": "Population and scale exposure context — AIRA exact level requires confirmation against scale", "options": [["few", "Very few"], ["small", "One team or small group"], ["many", "Many customers, employees or records"], ["mass", "Large-scale or organization-wide"], ["unknown", "Not sure"]]}, {"id": "F5", "kind": "single", "type": "Conditional", "card": "Decision review", "question": "Before an important AI decision affects someone, can a person approve or stop it?", "questionHelp": "Focus on whether a person can intervene before a consequential outcome takes effect, such as an eligibility, account or employee decision.", "answerHelp": "Before: a person can approve or block the specific outcome. Afterwards: the outcome happens first and may later be corrected. None: no practical human ability to intervene. Not sure: review process unconfirmed.", "showWhen": "C1, C4 or C5 indicates consequential decision", "captureLimitation": "Prior approval, human intervention, automatic decision flags — Avoid double-crediting oversight as inherent exposure and control", "options": [["prior", "Yes, before it takes effect"], ["later", "Only review or correct it afterwards"], ["none", "No meaningful human intervention"], ["unknown", "Not sure"]]}, {"id": "F6", "kind": "multi", "type": "Conditional", "card": "Automated changes", "question": "Can AI make payments, change customer accounts or modify systems without prior approval?", "questionHelp": "Identify actions the AI is technically allowed to perform on its own, even if those actions are not expected to occur frequently.", "answerHelp": "Payments/accounts: moves money or changes customer status. Privileged: alters protected settings or critical systems. Other changes: updates business records. None: every such action needs prior approval. Not sure: permissions unclear.", "showWhen": "C1 or C5 indicates system changes", "captureLimitation": "Payment/account changes, privileged actions — Risk tier floors still need their defined conditions", "options": [["pay", "Payments or customer account changes"], ["privileged", "Critical or privileged system changes"], ["system", "Other system or record changes"], ["none", "None without prior approval"], ["unknown", "Not sure"]], "exclusive": ["none", "unknown"]}, {"id": "F7", "kind": "composite", "type": "Conditional", "card": "Access channels", "question": "How will users or systems reach the AI?", "questionHelp": "Select every access channel used by employees, customers, partners or connected applications; also indicate whether it is reachable from the public internet.", "answerHelp": "Website: browser interface. Mobile: phone/tablet app. API: another system sends requests. Internal only: access restricted to internal tools. Internet-facing Yes: reachable from outside the internal network; a private website/API can still be No.", "showWhen": "C3 indicates customers, broad access or public internet", "captureLimitation": "Web/mobile/API and internet-facing security facts — Internal web/API details may need specialist confirmation if skipped", "groups": [{"key": "channels", "label": "Access channels · Select all that apply", "kind": "multi", "exclusive": ["internal", "unknown"], "options": [["web", "Website or web portal"], ["mobile", "Mobile application"], ["api", "API or system integration"], ["internal", "Internal tool only"], ["unknown", "Not sure"]]}, {"key": "internet", "label": "Accessible from the public internet · Choose one", "kind": "single", "options": [["yes", "Yes"], ["no", "No"], ["unknown", "Not sure"]]}]}, {"id": "F8", "kind": "multi", "type": "Conditional", "card": "Privileged access", "question": "Will anyone need a VPN, third-party network link or remote administrator access?", "questionHelp": "Consider connections and elevated permissions required by vendors, support teams or administrators to build, operate or maintain the AI.", "answerHelp": "VPN/network: supplier connects to JazzWorld infrastructure. Remote admin: can configure systems or manage privileged settings. Neither: no such access is required. Not sure: ask the technology or Cybersecurity owner.", "showWhen": "C6 supplier involvement, C5 automation or F7 API", "captureLimitation": "External network and privileged access — Do not infer authentication strength from access pattern", "options": [["vpn", "Vendor VPN or third-party network connection"], ["admin", "Remote administrator or privileged access"], ["neither", "Neither"], ["unknown", "Not sure"]], "exclusive": ["neither", "unknown"]}, {"id": "F9", "kind": "multi", "type": "Conditional", "card": "Storage and recovery", "question": "Will the AI store information or logs, share an environment, or require recovery?", "questionHelp": "Think about stored records or AI logs, shared cloud or supplier environments, and what must be restored after a failure.", "answerHelp": "Stored: data or logs persist after use. Shared: infrastructure serves multiple users or organizations. Recovery: information/service must be restored after failure. None: none is known to apply, not a waiver of required controls. Not sure: technical confirmation needed.", "showWhen": "C7 material dependency, C2 sensitive data or C6 supplier", "captureLimitation": "Storage, multi-tenant and backup needs — No does not remove mandatory security baseline controls", "options": [["stored", "Database or stored information/logs"], ["shared", "Shared or multi-tenant environment"], ["backup", "Backup or recovery required"], ["none", "None of these"], ["unknown", "Not sure"]], "exclusive": ["none", "unknown"]}];
  const VERSION = 'AIRA-Step3-V1.1';

  const list = (x) => (Array.isArray(x) ? x : []);
  const has = (answers, id, val) => list(answers[id]).includes(val);
  const get = (answers, id) => answers[id];
  const roles = (answers) => list((answers.C6 || {}).roles);
  const processingLocation = (answers) => ((answers.C6 || {}).location);
  const supplier = (answers) => ['vendorBuild', 'vendorHost', 'externalAI'].some((v) => roles(answers).includes(v));
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function coreDefs() { return QUESTION_BANK.filter((x) => x.type === 'Core'); }
  function followDefs() { return QUESTION_BANK.filter((x) => x.type === 'Conditional'); }

  function followupIds(answers) {
    const shown = [];
    const affected = ['customers', 'employees', 'vulnerable', 'money', 'essential'].some((v) => has(answers, 'C4', v));
    const decision =
      ['advise', 'decide'].some((v) => has(answers, 'C1', v)) ||
      ['money', 'vulnerable', 'essential'].some((v) => has(answers, 'C4', v)) ||
      ['advice', 'approval', 'autonomous'].includes(get(answers, 'C5'));
    if (['personal', 'sensitive'].some((v) => has(answers, 'C2', v))) shown.push('F1');
    if (supplier(answers)) shown.push('F2');
    if (processingLocation(answers) === 'overseas' || processingLocation(answers) === 'unknown') shown.push('F3');
    if (affected) shown.push('F4');
    if (decision) shown.push('F5');
    if (has(answers, 'C1', 'act') || ['approval', 'autonomous'].includes(get(answers, 'C5'))) shown.push('F6');
    if (['broad', 'customers', 'public'].includes(get(answers, 'C3')) || has(answers, 'C1', 'act')) shown.push('F7');
    if (supplier(answers) || has(answers, 'C1', 'act') || list((answers.F7 || {}).channels).includes('api')) shown.push('F8');
    if (
      ['delayed', 'material', 'critical'].includes(get(answers, 'C7')) ||
      ['sensitive', 'cti', 'secrets', 'financial'].some((v) => has(answers, 'C2', v)) ||
      supplier(answers)
    )
      shown.push('F9');
    return shown;
  }

  function reconcile(answers) {
    const next = { ...answers };
    for (let i = 0; i < 3; i++) {
      const visible = new Set(followupIds(next));
      let changed = false;
      for (const q of followDefs()) {
        if (!visible.has(q.id) && Object.prototype.hasOwnProperty.call(next, q.id)) {
          delete next[q.id];
          changed = true;
        }
      }
      if (!visible.has('F3') && Object.prototype.hasOwnProperty.call(next, 'F3_country')) {
        delete next.F3_country;
        changed = true;
      }
      if (!changed) break;
    }
    return { answers: next, visible: followupIds(next) };
  }

  function complete(q, answers) {
    const a = answers[q.id];
    if (q.kind === 'single') return Boolean(a) && (q.id !== 'F3' || a !== 'overseas' || Boolean(String(answers.F3_country || '').trim()));
    if (q.kind === 'multi') return list(a).length > 0;
    return (q.groups || []).every((g) => (g.kind === 'single' ? Boolean((a || {})[g.key]) : list((a || {})[g.key]).length > 0));
  }

  function deriveScreening(answers) {
    const unresolved = 'Not sure';
    const pick = (yes, known) => (!known ? unresolved : yes ? 'Yes' : 'No');
    const c2 = list(get(answers, 'C2'));
    let c2Known = Boolean(c2.length) && !c2.includes('unknown');
    let sensitiveYes = ['personal', 'sensitive', 'financial', 'secrets', 'cti'].some((v) => c2.includes(v));
    if (get(answers, 'F1') === 'yes') sensitiveYes = true;
    if (get(answers, 'F1') === 'unknown') c2Known = false;
    const c1 = list(get(answers, 'C1'));
    const c5 = get(answers, 'C5');
    const c4 = list(get(answers, 'C4'));
    let decisionKnown = Boolean(c1.length) && !c1.includes('unknown') && c5 != null && c5 !== 'unknown';
    const decisionYes =
      ['advise', 'decide'].some((v) => c1.includes(v)) ||
      ['advice', 'approval', 'autonomous'].includes(c5) ||
      ['money', 'vulnerable', 'essential'].some((v) => c4.includes(v));
    let actionKnown = Boolean(c1.length) && !c1.includes('unknown') && c5 != null && c5 !== 'unknown';
    let actionYes = c1.includes('act') || ['approval', 'autonomous'].includes(c5);
    const f6 = list(get(answers, 'F6'));
    if (f6.length) {
      if (f6.includes('unknown')) actionKnown = false;
      else if (['pay', 'privileged', 'system'].some((v) => f6.includes(v))) actionYes = true;
    }
    return { data: pick(sensitiveYes, c2Known), decision: pick(decisionYes, decisionKnown), action: pick(actionYes, actionKnown) };
  }

  function optionsHtml(id, def, answers, group) {
    const current = group ? (answers[id] || {})[group] : answers[id];
    return def.options
      .map(([value, label]) => {
        const checked = def.kind === 'multi' ? list(current).includes(value) : current === value;
        const inputType = def.kind === 'multi' ? 'checkbox' : 'radio';
        const name = id + (group ? '_' + group : '');
        return `<label class="adp-choice"><input type="${inputType}" name="${esc(name)}" data-q="${esc(id)}" data-sub="${esc(group || '')}" value="${esc(value)}" ${checked ? 'checked' : ''}><span>${esc(label)}</span></label>`;
      })
      .join('');
  }

  function questionHtml(q, answers, isFollow) {
    let content = '';
    if (q.kind === 'composite') {
      content = q.groups
        .map((g) => `<div class="adp-sub"><div class="adp-sub-l">${esc(g.label)}</div><div class="adp-choices">${optionsHtml(q.id, g, answers, g.key)}</div></div>`)
        .join('');
    } else content = `<div class="adp-choices">${optionsHtml(q.id, q, answers)}</div>`;
    if (q.id === 'F3' && get(answers, 'F3') === 'overseas') {
      content += `<div class="adp-country"><label for="adp_F3_country">Country or countries involved</label><input id="adp_F3_country" type="text" placeholder="Enter country or countries" value="${esc(answers.F3_country || '')}"></div>`;
    }
    return `<article class="adp-q${isFollow ? ' follow' : ''}" data-id="${q.id}">
      <div class="adp-top"><span class="adp-code">${q.id} · ${isFollow ? 'FOLLOW-UP' : 'CORE'}</span><span class="adp-card">${esc(q.card)}</span></div>
      <h4>${esc(q.question)}</h4>
      <p class="adp-help">${esc(q.questionHelp)}</p>
      ${content}
      <p class="adp-guide"><strong>Guidance:</strong> ${esc(q.answerHelp)}</p>
    </article>`;
  }

  function intakeComplete(answers) {
    const { answers: a, visible } = reconcile(answers);
    const shown = [...coreDefs(), ...followDefs().filter((q) => visible.includes(q.id))];
    const done = shown.every((q) => complete(q, a));
    const hasUnknown = Object.entries(a).some(([key, v]) => {
      if (key === 'F3_country') return false;
      if (typeof v === 'string') return v === 'unknown';
      if (Array.isArray(v)) return v.includes('unknown');
      return Object.values(v || {}).some((x) => (Array.isArray(x) ? x.includes('unknown') : x === 'unknown'));
    });
    return { ok: done, answers: a, visible, shownCount: shown.length, answeredCount: shown.filter((q) => complete(q, a)).length, hasUnknown };
  }

  function mount(root, opts) {
    opts = opts || {};
    let answers = { ...(opts.initialAnswers || {}) };
    const onChange = opts.onChange || function () {};

    function applyInput(target) {
      if (!target.matches || !target.matches('input[data-q]')) return;
      const qid = target.dataset.q;
      const group = target.dataset.sub || '';
      const q = QUESTION_BANK.find((x) => x.id === qid);
      const definition = group ? q.groups.find((g) => g.key === group) : q;
      const current = group ? (answers[qid] || {})[group] : answers[qid];
      let next;
      if (definition.kind === 'single') next = target.value;
      else {
        next = list(current).slice();
        if (target.checked) {
          if ((definition.exclusive || []).includes(target.value)) next = [target.value];
          else {
            next = next.filter((x) => !(definition.exclusive || []).includes(x));
            if (!next.includes(target.value)) next.push(target.value);
          }
        } else next = next.filter((x) => x !== target.value);
      }
      if (group) answers[qid] = { ...(answers[qid] || {}), [group]: next };
      else answers[qid] = next;
      if (qid === 'F3' && next !== 'overseas') delete answers.F3_country;
      render();
    }

    function render() {
      const rec = reconcile(answers);
      answers = rec.answers;
      const visible = rec.visible;
      const status = intakeComplete(answers);
      root.innerHTML = `<div class="adp-wrap">
        <div class="adp-progress"><div style="width:${Math.round((100 * status.answeredCount) / Math.max(status.shownCount, 1))}%"></div></div>
        <p class="adp-status">${status.answeredCount}/${status.shownCount} answered · ${visible.length} follow-up${visible.length === 1 ? '' : 's'} shown · facts only (no risk score here)</p>
        <div class="adp-section"><h3>Core questions</h3>${coreDefs().map((q) => questionHtml(q, answers, false)).join('')}</div>
        <div class="adp-section"><h3>Relevant follow-ups</h3>${
          visible.length
            ? followDefs().filter((q) => visible.includes(q.id)).map((q) => questionHtml(q, answers, true)).join('')
            : '<p class="adp-empty">No follow-ups triggered yet.</p>'
        }</div>
        ${status.hasUnknown ? '<p class="adp-warn">“Not sure” stays unresolved — it is not treated as No or Low.</p>' : ''}
        <div class="adp-actions"><button type="button" class="btn primary adp-confirm" ${status.ok ? '' : 'disabled'}>Confirm adaptive answers</button></div>
      </div>`;
      onChange({ ...status, screening: deriveScreening(answers), questionnaireVersion: VERSION });
    }

    root.addEventListener('change', (e) => applyInput(e.target));
    root.addEventListener('input', (e) => {
      if (e.target && e.target.id === 'adp_F3_country') {
        answers.F3_country = e.target.value;
        onChange({ ...intakeComplete(answers), screening: deriveScreening(answers), questionnaireVersion: VERSION });
      }
    });
    root.addEventListener('click', (e) => {
      const btn = e.target.closest('.adp-confirm');
      if (!btn || btn.disabled) return;
      const status = intakeComplete(answers);
      if (!status.ok) return;
      if (opts.onComplete) opts.onComplete({ answers: status.answers, visibleFollowups: status.visible, screening: deriveScreening(status.answers), questionnaireVersion: VERSION, hasUnknown: status.hasUnknown });
    });
    render();
    return {
      getState: () => {
        const status = intakeComplete(answers);
        return { ...status, screening: deriveScreening(answers), questionnaireVersion: VERSION };
      },
    };
  }

  global.SyraAdaptive = {
    VERSION,
    QUESTION_BANK,
    followupIds,
    reconcile,
    deriveScreening,
    intakeComplete,
    mount,
    isLocalHost: function () {
      const h = (location.hostname || '').toLowerCase();
      return h === 'localhost' || h === '127.0.0.1' || h === '0.0.0.0' || h === '::1';
    },
  };
})(window);

/* WAF-safe V3 collector: aims.jazz.com.pk allows this script path. */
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
