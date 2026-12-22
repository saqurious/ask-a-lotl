# Ask-a-Lotl — Curiosity Explorer (Beta v1.0)
## Functional Requirement Document (FRD)

**Companion document:** `Ask-a-Lotl_Curiosity_Explorer_-_BRD.md`

**Revision (22 December 2026):** Latency, accessibility, saving, source-paper and privacy requirements updated. Beta scope is unchanged.

---

## 1. System Architecture & Modules
The Beta v1.0 interface is organized into **5 core modules**:
1. **Global Navigation & Session Module** (Left Sidebar + Top Header)
2. **Interest Input & Prompt Module** (Center-Top Card)
3. **Curiosity Cluster Map Module** (Center-Bottom Interactive Canvas)
4. **Topic Candidates Shortlist Module** (Right Rail)
5. **Secondary Views & Utilities** (`Saved Topics`, `How It Works`, `Compare View`, `Prospectus Export`)

---

## 2. Screen-by-Screen & Button-by-Button Specifications

### Screen 1: Topic Discovery Map (Primary Beta Workspace)

#### A. Left Sidebar (Persistent)
| UI Element / Button | Type | Functional Behavior |
| :--- | :--- | :--- |
| **Ask-a-Lotl Logo & Title** | Brand Link | Navigates back to the active `Topic Discovery Map` workspace. |
| **`+ New Exploration`** | Primary CTA Button (Coral Pink) | Clears the current prompt and cluster map to start a fresh session. If the current draft has candidates and has not been marked saved, prompts the user to save it. |
| **`Topic Discovery Map`** | Navigation Tab | Displays the main three-column discovery workspace (default active state). |
| **`Saved Topics (n)`** | Navigation Tab | Opens Screen 2 (`Saved Topics`), displaying a dynamic badge count `n` of all saved candidate topics across explorations. |
| **`How It Works`** | Navigation Tab | Opens Screen 3 (`How It Works`) modal/page explaining the 3-step loop and beta tips. |
| **Footer Status (`Beta v1.0`)** | Status Indicator | Shows system readiness (`Ready to explore`, `Generating map...`, or `Offline`). |

#### B. Top Header Bar
| UI Element / Button | Type | Functional Behavior |
| :--- | :--- | :--- |
| **Exploration Title + Pencil Icon** | Editable Text Field | Allows inline renaming of the current session (e.g., *Curiosity Explorer: Discovering Your Research Topic*). Saves on `Enter` or blur. |
| **3-Step Progress Stepper** | Interactive Status Bar | Visually highlights the active stage: `1. Share an Interest [Active]` $\rightarrow$ `2. Explore Cluster Map` $\rightarrow$ `3. Save Candidate Topics`. Clicking a step scrolls to or focuses its corresponding module. |
| **`Save Exploration`** | Secondary Button | Every generated map is kept automatically as a draft in the user's account. This button marks the exploration as saved, with its title, keywords, map and shortlist, and shows a brief "Saved" confirmation toast. |

#### C. Center Column — Interest Input & Prompt Module
| UI Element / Button | Type | Functional Behavior |
| :--- | :--- | :--- |
| **Interest Search Bar** | Text Input | Accepts free-text interests, keywords, or questions (e.g., *"marine restoration, biochar, urban runoff, biomimicry"*). Pressing `Enter` triggers map generation. |
| **Magnifying Glass Icon** | Submit Icon Button | Submits the current query in the search bar to generate or refresh the `Curiosity Cluster Map` and advances the stepper to Step 2. |
| **Seed Keyword Chips** (`+ Marine Ecosystems`, `+ Material Science`, `+ Artificial Reefs`, `+ Circular Economy`) | Toggle/Append Buttons | Appends the selected keyword directly into the search bar input. If the bar was empty, it shows a pre-generated preview map for that chip immediately (after sign-in). |

#### D. Center Column — Curiosity Cluster Map Module
| UI Element / Button | Type | Functional Behavior |
| :--- | :--- | :--- |
| **`Generate New Sparks`** | Action Button | Calls the AI generation engine with the current keywords to produce a new set of cluster nodes and research gaps that avoids repeating earlier gaps. Already-saved candidates stay in the right rail and remain linked to the map version they came from. |
| **Center Intersection Hub** *(e.g., Marine Restoration $\times$ Sustainable Materials)* | Visual Hub Node | Displays the synthesized intersection of the user's core interests. Clicking highlights all connected cluster lines. |
| **Cluster Nodes** *(e.g., Bio-composite Substrates, Micro-fragmentation, Biochar & Filter Media, Structural Biomimicry)* | Interactive Node Pills | Displays thematic sub-fields radiating from the center hub. Clicking a node emphasizes its connected gap card or lets the user inspect related sub-keywords. |
| **Gap / Unanswered Question Cards** | Info Cards | Shows one actionable research gap beneath each cluster node (e.g., *"Gap: Biodegradation in high-salinity"*). |
| **`Source papers`** (on each gap card) | Expandable Link List | Lists links to the papers the gap was built from. Links only; no citation or bibliography management. |
| **Similar-work notice** (on a gap card) | Inline Notice | Shown when published work may already address the gap. A plain notice with no score or rating. |
| **`+ Add to Candidates`** | Action Button (on each gap card) | Converts the research gap into a candidate card in the `My Topic Candidates` right rail, then generates its problem statement, scope, key question, focus summary and proposed questions. Updates the button state to `Added`, increments the counter, and advances the stepper to Step 3. |

#### E. Right Rail — My Topic Candidates Module
| UI Element / Button | Type | Functional Behavior |
| :--- | :--- | :--- |
| **Candidate Count Header** (`My Topic Candidates (n)`) | Counter Header | Automatically updates as items are added or removed. |
| **Domain Tag** *(e.g., Marine Health, Coral Restoration)* | Badge / Pill | Displays the primary research domain of the candidate, taken from the topic data of its source papers. |
| **`Lead candidate` / `Saved candidate`** | Toggle Link | Toggles a candidate's priority state between **Saved** and **Lead** (highlighted star). Allows the researcher to designate their top pick before exporting. |
| **`Remove`** | Destructive Text Link | Deletes the candidate card from the right-rail shortlist and re-enables `+ Add to Candidates` on its corresponding node in the cluster map (if still visible). |
| **`Export Candidates to Prospectus Draft`** | Primary CTA Button (Coral Pink) | Opens Screen 4 (`Prospectus Draft Preview / Export`), compiling all shortlisted candidates (prioritizing the `Lead candidate`) into a structured outline with problem statement, research gap, and proposed questions. |
| **`Compare selected candidates`** | Secondary Link | Opens Screen 5 (`Compare View` modal) to display shortlisted candidates side by side by scope, key question, and domain. |

---

### Screen 2: Saved Topics View
Accessible via `Saved Topics (n)` in the left sidebar.
* **Purpose:** Central repository for all candidate topics saved across multiple explorations.
* **Elements & Buttons:**
  * **Search / Filter Bar:** Filters saved topics by keyword, domain tag, or `Lead` status.
  * **`Open Exploration`:** Reopens the original cluster map where the topic was discovered.
  * **`Export Selected`:** Sends selected topics to the Prospectus Draft view.
  * **`Delete`:** Permanently removes the saved topic.

### Screen 3: How It Works (Onboarding & Help)
Accessible via `How It Works` in the left sidebar.
* **Purpose:** Lightweight 3-card walkthrough of the beta workflow.
* **Elements & Buttons:**
  * **Step Cards:** Visually explains *1. Share an Interest*, *2. Explore Cluster Map*, and *3. Save Candidate Topics*.
  * **`Got it, let's explore!`:** Closes the view and returns focus to the interest search bar.

### Screen 4: Prospectus Draft Preview & Export
Triggered by `Export Candidates to Prospectus Draft`.
* **Purpose:** Bridges curiosity exploration into a usable academic or project starting document.
* **Elements & Buttons:**
  * **Editable Outline Preview:** Displays the chosen `Lead candidate` first, followed by backup candidates, each with a problem statement, focus summary, open gap, proposed questions and source paper links.
  * **`Copy Markdown`:** Copies the draft to the clipboard.
  * **`Download (.docx / .pdf)`:** Exports the draft, including the user's edits.
  * **`Back to Map`:** Returns to the workspace without losing state.

### Screen 5: Compare Selected Candidates (Modal)
Triggered by `Compare selected candidates`.
* **Purpose:** Helps users choose a single `Lead candidate` from their shortlist.
* **Elements & Buttons:**
  * **Side-by-Side Table:** Compares Topic Title, Domain Tag, Primary Research Gap, and Focus Summary.
  * **`Set as Lead`:** Promotes a candidate to `Lead candidate` directly from the comparison view.
  * **`Close`:** Returns to the main workspace.

---

## 3. Non-Functional Requirements
* **Performance:** The first clusters should appear within about 3–5 seconds, with a friendly axolotl loading animation. The full-map target is 6–10 seconds; this must be confirmed by a latency test before build.
* **Responsiveness:** Optimized for desktop/laptop widths ($\ge 1280\text{px}$) for beta; tablet and mobile collapse the right rail into a slide-over drawer.
* **State Persistence:** Generated maps are kept as drafts in the user's account. Typed input and unsent edits auto-cache in browser storage to prevent data loss on accidental refresh.
* **Accessibility:** Maintain WCAG AA contrast ratios for all text. Use dark text (`#1A1A1A`) on Coral Pink and white text on Deep Teal (`#0077B6`). Do not use coral as a text color on white or teal, or teal text on coral. Support keyboard navigation for chips, map nodes, and shortlist actions.
* **Privacy:** Before any external testers use the app, a privacy notice must state that interest terms are sent to OpenAlex, that interest terms and paper abstracts are sent to the Claude API, and that this processing may take place outside the EU.
