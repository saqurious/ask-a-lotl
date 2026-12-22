# Ask-a-Lotl — Curiosity Explorer (Beta v1.0)
## Business Requirement Document (BRD)

**Companion document:** `Ask-a-Lotl_Curiosity_Explorer_-_FRD.md`

---

## 1. Document Control & Overview
* **Product Name:** Ask-a-Lotl — Curiosity Explorer (Beta v1.0)
* **Revision (22 December 2026):** Latency, accessibility, saving, source-paper and privacy requirements updated. Beta scope is unchanged.
* **Mascot & Brand Identity:** A curious, friendly axolotl designed to make early-stage academic and industry research feel approachable, lighthearted, and low-friction.
* **Color System:**
  * **Primary:** Soft Coral Pink (`#FF758F`) — main CTAs, active highlights, and mascot-driven accents. Text on coral is dark (`#1A1A1A`), never white.
  * **Secondary:** Clean White (`#FFFFFF`) — card backgrounds and workspace canvas to keep the UI airy and readable.
  * **Accent:** Deep Teal (`#0077B6`) — left navigation sidebar, cluster node headers, and structural anchors.

## 2. Business Problem & Opportunity
Early-stage researchers, students, and analysts often struggle with the **"blank page problem"** before they have a concrete research question. Existing AI research tools assume the user already knows what they are searching for (e.g., summarizing specific PDFs or formatting citations). Ask-a-Lotl Curiosity Explorer fills the upstream gap by helping users turn vague interests into structured research intersections, open gaps, and a shortlist of candidate topics.

## 3. Beta v1.0 Scope & Objectives
* **Primary Goal:** Deliver a single-canvas discovery experience that takes a user from a vague interest to 1–3 saved candidate topics in under 5 minutes.
* **Core User Loop:** `1. Share an Interest` $\rightarrow$ `2. Explore Cluster Map` $\rightarrow$ `3. Save Candidate Topics`.
* **In Scope (Beta v1.0):**
  * Natural-language interest input with quick-add seed chips.
  * Interactive Curiosity Cluster Map showing an intersection hub, thematic clusters, and research gaps.
  * Right-rail Topic Candidates shortlist with lead starring, removal, comparison, and prospectus export.
  * Saving/reloading explorations and a lightweight "How It Works" onboarding view.
* **Out of Scope (Deferred to v2.0):**
  * Automated feasibility/novelty scoring badges.
  * 2x2 feasibility vs. novelty matrix charts.
  * Passive daily discovery feeds and separate multi-page brainstorming tabs (`Unexplored Gaps`, `Intersection Generator`, `Idea Incubator`).
  * Full citation/bibliography management and PDF upload (reserved for the downstream workspace).

## 4. Target Audience & Personas
* **Graduate / Undergraduate Researcher:** Needs to narrow broad curiosity into a defensible thesis or prospectus topic.
* **Product / R&D Strategist:** Wants to map adjacent domains and identify unexplored opportunities quickly.
* **Curious Generalist:** Exploring a new field without knowing its academic jargon.

## 5. Success Metrics (KPIs)
* **Activation Rate:** % of new users who enter an interest (or click a seed chip) and generate a cluster map within 60 seconds.
* **Shortlist Conversion:** % of sessions that add at least one gap/topic to `My Topic Candidates`.
* **Export Rate:** % of active sessions that click `Export Candidates to Prospectus Draft`.
* **Session Simplicity:** Average time to first saved candidate (< 3 minutes).
* **Measurement:** Each KPI is captured with product analytics events. Events carry no interest text or email address.
