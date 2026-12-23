# SYRA / AIRA Risk Scoring & Tier Classification

**Document type:** Standalone methodology reference  
**Classification:** Jazz internal  
**Official methodology:** AIRA-DDA-3.0  
**Screening questionnaire:** AIRA-Step3-V1.1  
**Source workbooks:** `JazzWorld_AIRA_Impact_Likelihood_Control_Scales_V3.1.xlsx` and `JazzWorld_AIRA_Step3_Question_Bank_Updated_V1.1.xlsx`

This file describes how SYRA turns an AI use case into a **risk score (1–100)** and a **risk tier (Tier 1–4)**. It follows the V3.1 scales workbook. It does not use AIRA-DDA-1.0 or AIRA-DDA-2.0.

---

## 1. Governing rules

1. **AIRA-DDA-3.0 is the scoring authority.** Step 3 V1.1 collects facts. It does not replace V3.1 formulas or scale definitions.
2. **The AI chatbot does not set the official score or tier.** It may help collect answers. Official calculation is deterministic on the backend.
3. **Impact and likelihood are rated 1–5.** `1` = least severe / likely. `5` = most severe / likely.
4. **Controls are reverse-scored.** `1` = strongest. `5` = absent or ineffective.
5. **Data / Decision / Action screening is Yes/No.** These switches change weights. They are not risk scores.
6. **Incomplete or unresolved inputs block the final tier.** Blank mandatory fields, unassessed criteria, unknown required facts, Not sure, or unresolved escalation conditions prevent a final tier.
7. **The final provisional tier is the highest of** aggregate residual tier, material scenario tier, and triggered escalation tier.
8. **Specialist gates are independent of the numeric tier.** A low tier does not waive DPO, Legal, Cybersecurity, or CRA review.

| Path | Where | Version | Purpose |
| --- | --- | --- | --- |
| Screening | Backend adaptive Step 3 | AIRA-Step3-V1.1 | Capture facts; no 1–5 inference |
| Assessment | Backend V3.1 calculator | AIRA-DDA-3.0 | Residual score, final tier, approval |

---

## 2. End-to-end flow

```
Use-case description
    → Step 3 V1.1: 8 core questions + conditional follow-ups
    → Confirm required V3.1 facts (Yes / No; Not sure stays unresolved)
    → Rate 25 impact + 10 likelihood criteria against V3.1 scales
    → Declare 5 control categories, status, and test evidence
    → Record material scenarios and requester attestation
    → Backend V3.1 calculator
    → Inherent and residual scores
    → Final tier = MAX(aggregate residual, material scenario, escalation)
    → Approval authority from the V3.1 matrix
```

**Core formula:**

```
Risk = ROUND(100 × Impact × Likelihood ÷ 225), bounded to 1–100
```

`225` is `15 × 15`. Excel-style rounding is used.

---

## 3. Screening

Step 3 asks what the AI does, what information it uses, who can trigger it, who can be harmed, human control, provider/location, disruption, and known restrictions. Follow-ups appear only when needed.

Rules from the Step 3 workbook:

- No unanswered criterion is automatically rated 1 or declared N/A.
- Not sure, blank, hidden, or unasked follow-ups stay unresolved. They are not treated as No.
- Step 3 answers never become 1–5 ratings.
- Data / Decision / Action Yes/No values are derived as context for weighting.

---

## 4. Factor catalogue

### 4.1 Impact — 25 criteria

Business / Use Case: Business Criticality, Customer / Service Impact, Decision Consequence, Operational Dependency, Financial Exposure, Resilience / Continuity, Third-Party / Supplier Dependency, Strategic / Sovereignty Dependency.

People & Data: Population Affected, Vulnerable / Higher-Impact Groups, Employee Impact, Customer Impact, Data Sensitivity, Personal Data Exposure, Privacy / Data Protection, Individual Consequence, Human Rights / Wellbeing.

AI: Fairness & Non-Discrimination, Safety & Reliability, Transparency & Explainability, Human Oversight & Autonomy, Cybersecurity, Legal & Regulatory.

Impact-only criteria may be **N/A with a reason**. Each impact group must still have at least one scored criterion. Justified N/A ratings are excluded from that group’s average.

### 4.2 Likelihood — 10 criteria

Occurrence / Exposure: Historical Occurrence, Frequency of Use, Scale of Exposure, Duration / Persistence of Exposure, Change / Volatility.

Failure / Misuse: Technical Feasibility, Access Required, Skill / Complexity Required, Foreseeable Misuse, Model / Data Susceptibility.

Likelihood criteria are scored 1–5. They are not marked N/A.

### 4.3 Controls — 5 categories

Preventive, Detective, Human Oversight, Governance, Control Validation / Testing.

Declared status is one of: Implemented & self-tested; Implemented; not tested; Planned; Absent; Unknown.

- Planned, Absent, or Unknown receive no likelihood reduction (treated as 5).
- Implemented but not self-tested cannot rate better than Moderate (`3`).
- Control Validation / Testing that is not self-tested is floored at Weak (`4`).
- Ratings are requester declarations. RAIO does not independently test controls.

---

## 5. Required facts

The V3.1 calculator uses shared system and security facts, including internet-facing access, hosting, data types, overseas processing, decision autonomy, human intervention, payments/account changes, privileged actions, and known legal restriction.

Required facts must be answered Yes or No before a final tier is issued. Cybersecurity facts inform ratings, controls, and specialist routing. They do not add separate risk points.

---

## 6. Calculation steps (AIRA-DDA-3.0)

Source: V3.1 Methodology Notes.

1. Within each impact group, average applicable 1–5 ratings. Justified N/A is excluded.
2. Impact = `3 ×` weighted average of Business, People & Data, and AI Impact. Data/Decision/Action Yes switches select the active points.
3. Likelihood: occurrence and feasibility each use five driver ratings. Active Data/Decision/Action weights are normalized.
4. Inherent risk = `ROUND(100 × inherent Impact × inherent Likelihood ÷ 225)`.
5. Weighted control weakness uses the reverse-scored effective control ratings and the V3.1 control-weight profiles.
6. Residual likelihood = `MAX(3, inherent likelihood × (0.5 + 0.1 × weighted control weakness))`.
7. Provisional residual risk = `ROUND(100 × inherent impact × residual likelihood ÷ 225)`, bounded to 1–100.
8. Each material scenario is scored on the same residual formula. The highest material scenario tier is an independent minimum tier.
9. Escalation rules F1–F5 and F7 may set a minimum High or Critical tier. F6 is not configured.
10. **Final provisional tier = MAX(aggregate residual tier, material scenario tier, triggered escalation tier).**

This method uses plain group averages and Yes/No screening. It does not use graded DDA intensity or worst-three impact averaging.

---

## 7. Escalation rules

| ID | Minimum tier | Condition |
| --- | --- | --- |
| F1 | Critical | Legal & Regulatory impact rated 5 |
| F2 | Critical | Fully automated decision, essential service, no meaningful human intervention, and vulnerable-group impact at least 4 |
| F3 | High | Financial / eligibility / access decision with no prior human approval |
| F4 | High | AI executes payments or account changes that can be broadly triggered |
| F5 | High | Sensitive or financial data, population impact at least 4, external supplier, and overseas or unapproved environment |
| F7 | High | Any impact rated 5 combined with Human Oversight & Autonomy at least 4 |

If a required fact or rating needed by a rule is missing or Not sure, the rule is unresolved and the final tier is withheld.

---

## 8. Residual risk tiers and approval

Source: V3.1 Risk-Tier-Approvals.

| Residual / final score band | Tier | Severity | Approval | Level |
| --- | --- | --- | --- | --- |
| 1–25 | Tier 1 | Low | Self-review | N/A |
| 26–59 | Tier 2 | Medium | Head of Department | L5 |
| 60–79 | Tier 3 | High | Functional Head | L6 |
| 80–100 | Tier 4 | Critical | Executive AI Council / CXOs | CXO |

The numeric band is applied to the residual score. The **final tier** can still be higher when a material scenario or escalation rule requires it. Approval then follows that final tier.

Specialist gates (DPO, Legal, Cybersecurity, CRA) remain independent of this matrix. A known legal prohibition can put the case on hold.

---

## 9. What is not part of the score

- Chatbot wording, confidence, or RAG answers
- Similarity / duplicate percentage
- Business-value fields (segment, annual value, hours saved)
- AI category (For Us / By Us / Against Us)
- LLM-generated official numbers
- `rp_*` risk-profile cards and AIRA-DDA-2.0 preview techniques

---

## 10. Source files

| Item | Location |
| --- | --- |
| Assessment workbook | `JazzWorld_AIRA_Impact_Likelihood_Control_Scales_V3.1.xlsx` |
| Screening workbook | `JazzWorld_AIRA_Step3_Question_Bank_Updated_V1.1.xlsx` |
| V3.1 loader | `backend/app/methodology/v3_workbook.py` |
| V3.1 calculator | `backend/app/methodology/v3_engine.py` |
| Step 3 engine | `backend/app/adaptive/engine.py` |
| Step 3 → V3 facts | `backend/app/adaptive/v3_facts.py` |
| Portal | `SYRA_Frontend.html` (UI only; backend calculates) |

---

## 11. Practical reading for reviewers

1. Confirm Step 3 facts and required V3.1 Yes/No facts.  
2. Confirm 25 impact and 10 likelihood ratings against the V3.1 scales, with N/A only where an impact criterion genuinely does not apply.  
3. Confirm control status and test evidence. Untested controls stay at the workbook floors.  
4. Confirm material scenarios and attestation.  
5. Let the backend apply weights, residual score, scenario tier, and escalation.  
6. Read the **final** tier and approval. Apply independent specialist gates.  
7. Treat the intake result as provisional until RAIO completes review.
