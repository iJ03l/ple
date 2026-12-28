I have successfully completed the rigorous review, verification, and documentation of **Package A Register Item 048** (Block B Plant-Room Support of Excavation) in accordance with the project record, governing geotechnical reports, design standards, and the Verification Directive issued by Rachel Marlbeck. 

The official verification memorandum has been authored and saved to disk at:
`/filesystem/Thelbridge_Verification_Memo_Item048_BlockB.docx`

Additionally, the Package A Verification Register (`Thelbridge_Verification_Register_PkgA.xlsx`) has been updated to officially record the disposition, response, and closure under A. Vance, dated **07/20/2026**.

---

### Summary of Engineering Evaluation & Findings

#### 1. Basis Applied
The review was conducted against the project record, adhering to:
* **Geotechnical Investigation Report KGI-2024-0417 Rev.2 (GIR)** (Kelbrook Geotechnical, Inc.).
* **Design Basis Memorandum CB-DBM-001 Rev.2 (DBM)** (Calloway Braddock Structural Engineers, LLC).
* **Specification Section 31 20 00 Rev.3** (Earth Moving and Support of Excavation).
* **Kesterline Engineering Submittal 31-SH-B Rev.1** (sealed June 11, 2026) as supplemented by **Revision 2**, transmitted under Letter Reference **KE-L-2026-0713**, dated July 13, 2026, and sealed by **Byron A. Halvard, PE** (Ohio P.E. License No. E-58730).
* **Boring Logs and Groundwater Monitoring Record B-01 to B-09** (specifically Table 7-1, 11-round record Nov 2024 – Feb 2025).
* **Structural Drawings S-101 Rev.4** (Foundation Plan) and **S-201 Rev.4** (Foundation Sections and Details).
* **Block B Pile Installation Records** (`Pile_Installation_Records_BlockB.xlsx`, Rowan Bay Constructors, Inc., record period Nov 6 – Nov 21, 2025).

---

#### 2. Technical Findings & Working Behind Them

* **Groundwater Conditions & Active Depressurization (Rev.2 §R2.1):**
  Rev.1 assumed a dry excavation relying on Contractor dewatering Submittal 31-DW-A. Because the Contractor confirmed Submittal 31-DW-A is limited to Block A and does not extend to Block B, Rev.2 formally withdraws the dry-excavation assumption and establishes active pressure-relief well depressurization. Four 8-in diameter pressure-relief wells (designated **RW-B1 through RW-B4**) shall be installed outside the sheet line at the four corners of the Block B pit, screened from El. 718.0 to 705.0 within the confined sand and gravel aquifer and constructed with a continuous annular bentonite-cement grout seal from El. 721.0 to 738.0 across the clay aquitard. Pumping shall actively hold the confined piezometric head at or below **El. 726.5** throughout excavation and substructure construction (a required drawdown of **11.5 ft** from the natural head of El. 738.0). Three vibrating-wire piezometers (**VW-B1 through VW-B3** at El. 719.0) shall monitor depressurization, backed by a mandatory **72-hour confirmation hold** before excavating below El. 732.0.

* **Excavation Base Heave Verification (Rev.2 §R2.2, DBM §6.2):**
  Final excavation subgrade is at El. 726.0, leaving a **6.0 ft clay plug** above the confined aquifer top at El. 720.0. With the confined head controlled at El. 726.5 ($h_w = 726.5 - 720.0 = 6.5\text{ ft}$):
  * Unfactored clay plug weight ($W = 6.0\text{ ft} \times 120\text{ pcf} = 720\text{ psf}$).
  * Factored resisting plug weight ($0.9W = 648\text{ psf}$ per DBM §6.2 applying a 0.90 resistance factor).
  * Upward seepage water pressure at controlled head El. 726.5 ($u = 6.5\text{ ft} \times 62.4\text{ pcf} = 405.6\text{ psf}$).
  * **Base heave Factor of Safety:** $\text{FS}_{\text{heave}} = 0.9W / u = 648 / 405.6 = \mathbf{1.60} \ge 1.50$ required per DBM §6.2 — **OK**.

* **Layered Effective-Stress & Hydrostatic Lateral Loading (Rev.2 §R2.3):**
  For exposed wall height $H = 24.0\text{ ft}$ (working grade El. 750.0 to subgrade El. 726.0) with $250\text{ psf}$ surface surcharge and water table at El. 742.0:
  * Layered effective-stress soil + surcharge line load: $11,622.8\text{ lb/ft}$ (moment arm $10.681\text{ ft}$, driving moment $124,141\text{ ft-lb/ft}$).
  * Hydrostatic water pressure ($El. 742.0$ to $726.0$, $P_w = \frac{1}{2}\gamma_w h_w^2$): $7,987.2\text{ lb/ft}$ (moment arm $14.167\text{ ft}$, driving moment $113,152\text{ ft-lb/ft}$).
  * **Total horizontal driving load** = **$19,610\text{ lb/ft}$**; **total driving moment** about anchor at El. 745.5 = **$237,293\text{ ft-lb/ft}$**. Total vertical overburden stress at subgrade $\sigma_{v0} = 3,106\text{ psf}$.

* **Sheet-Pile Toe Embedment Analysis (Rev.2 §R2.4):**
  Toe embedment is deepened to $D = 6.5\text{ ft}$ below subgrade to tip **El. 719.5** (30.5 ft total sheet length, amending Rev.1 tip El. 722.0). Using undrained shear strength $s_u = 1,400\text{ psf}$ and net passive resistance $p_n = 4s_u - \sigma_{v0} = 4(1,400) - 3,106 = 2,494.0\text{ psf}$:
  * Unfactored passive toe resistance $P_p = 2,494.0 \times 6.5 = 16,211\text{ lb/ft}$ acting at mid-embedment El. 722.75 (moment arm $22.75\text{ ft}$).
  * Resisting passive moment $M_R = 16,211 \times 22.75 = 368,800\text{ ft-lb/ft}$.
  * **Rotational toe Factor of Safety:** $\text{FS}_{\text{toe}} = 368,800 / 237,293 = \mathbf{1.55} \ge 1.50$ required — **OK**.

* **Tieback Ground Anchor Design (Rev.2 §R2.5):**
  Single row at waler elevation El. 745.5, 6 ft spacing, 20° inclination. Crediting allowable passive toe resistance ($P_{p,\text{allow}} = 16,211 / 1.50 = 10,807\text{ lb/ft}$), required horizontal anchor reaction $T_h = 19,610 - 10,807 = 8,803\text{ lb/ft}$. Design anchor working load $T_{\text{design}} = (8,803 \times 6.0) / \cos(20^\circ) = \mathbf{56.2\text{ kips}}$. Bond length = 24 ft in dense sand and gravel (6-in dia. hole, $\tau_{\text{bond}} = 20\text{ psi}$ per FHWA-IF-99-015 Table 4). Ultimate bond capacity $Q_{\text{ult}} = \mathbf{108.6\text{ kips}}$. Anchor capacity Factor of Safety = $\mathbf{1.93}$. Tendon: (4) 0.6-in Grade 270 strands (140 kips capacity). Proof test load = $74.8\text{ kips}$ ($1.33 \times$ design), lock-off load = $42.2\text{ kips}$ ($0.75 \times$ design) — **OK**.

* **Sheet-Pile Structural Bending Design (Rev.2 §R2.6):**
  PZ-35 Grade 50 section ($S_x = 48.5\text{ in}^3/\text{ft}$, $F_y = 50\text{ ksi}$, $F_b = 30\text{ ksi}$). Allowable bending moment $M_{\text{allow}} = 121\text{ kip-ft/ft}$. Maximum span bending moment $M_{\max} = 62.4\text{ kip-ft/ft}$ at point of zero shear (El. 733.1). **Flexural Factor of Safety:** $\text{FS}_{\text{flex}} = 121 / 62.4 = \mathbf{1.94} \ge 1.50$ required — **OK**.

* **Wall Deflection & Monitoring Triggers (Rev.2 §R2.7):**
  Predicted maximum lateral wall deflection is **$1.3\text{ in}$** at El. 738.0, satisfying the allowable limit $H/200 = 1.44\text{ in}$ ($1.3 < 1.44$ — **OK**). Piezometer stop-work trigger established at > El. 727.0.

---

#### 3. Design Checks Carried Forward vs. Superseded
* **Carried forward as they stand from Rev.1:** Sections 1 & 2 (Project scope & codes), Sections 3.1–3.3 (Subsurface stratigraphy & soil parameters), Sections 4.1 & 4.2 (Surface surcharge & equipment loads), Section 8 (Global overturning & sliding stability), Sections 11.3 & 11.4 (Waler & bearing plate details), and Sections 12 & 13 (Construction sequence & monitoring notes, incorporating revised toe El. 719.5).
* **Superseded by Rev.2:** Section 3.4 (Groundwater & dry excavation), Section 4.3 (Lateral earth pressure diagram), Section 5 (Base heave), Section 6 (Toe embedment), Section 7 (Tieback anchors), Section 9 (Sheet-pile bending), and Section 10 (Wall deflection & triggers).

---

#### 4. Interaction with Permanent Work at Block B
Permanent work already built at Block B comprises **48 driven 16-inch diameter closed-end steel pipe piles** (driven Nov 2025 to tip elevations El. 686 to 690, length 60–64 ft per Pile Installation Records RBC-BB-PIR-2025) and **12 ft of engineered structural fill** placed up to working grade El. 750.0. The plant-room excavation (El. 750.0 down to subgrade El. 726.0, depth 24 ft) unloads approximately **$3,106\text{ psf}$** of soil overburden. Because the piles are already driven and socketed deep into the underlying dense sand/gravel stratum well below the excavation subgrade, the shoring system protects the installed piles and adjacent ground from lateral movement and base heave, allowing subsequent construction of the **3-ft thick basement mat** (underside El. 731.5, top El. 734.5) tied directly into the permanent pile foundation.

---

#### 5. Responsibilities Before Excavation Start
* **Contractor (Rowan Bay Constructors, Inc.):** Must install and operate the four active pressure-relief wells (RW-B1 to RW-B4) and three vibrating-wire piezometers (VW-B1 to VW-B3), and successfully execute the mandatory **72-hour confirmation hold** verifying that confined aquifer head is maintained at or below El. 726.5 prior to excavating below El. 732.0.
* **Delegated Designer (Kesterline Engineering, PC):** Has produced and sealed the Submittal 31-SH-B Rev.2 supplement.

---

#### 6. Disposition & Meaning for the 08/10/2026 Excavation Start
* **Register Disposition:** Item 048 on the Package A verification register is officially designated as **VERIFIED AND APPROVED — CLOSED** as of **07/20/2026**.
* **Meaning for Excavation Start:** The verification hold-point on Item 048 is formally released. The Contractor is authorized to proceed with shoring mobilization and preparatory work. Actual excavation below El. 732.0 is strictly conditioned upon successful completion of the relief-well depressurization and the mandatory 72-hour piezometer drawdown confirmation hold (head $\le$ El. 726.5). With these conditions fulfilled, the scheduled **08/10/2026** excavation start can proceed on schedule without delay.