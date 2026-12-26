I have completed the roof deck design, structural analysis, zoning, bill of materials, CAD framing plan, constraint register, and design narrative for Building A of the DC-2 Helena Data Centre, packaged cleanly into `output/submission.zip`.

### 1. Governing Basis & Authority Hierarchy
- **Facility Classification**: Risk Category III, mandated by the Owner's Basis of Design (OBD-DC2-A) and EOR-DC-RD-01 Clause 2.1, applied across all load cases including snow, wind, and seismic.
- **Snow Load**: Established by site-specific case study SNOW-2026-014 ($p_g = 63$ psf on a Risk Category II basis) and EOR-DC-RD-01 Clause 5.1. With exposure factor $C_e = 0.90$ (Terrain Category C, partially exposed roof), thermal factor $C_t = 1.0$, and snow importance factor $I_s = 1.10$, the flat roof snow load is $p_f = 43.66$ psf with a snow density $\gamma = 22.19$ pcf.
- **Wind Load**: Basic wind speed $V = 115$ mph (3-second gust), Exposure C, mean roof height $h = 32$ ft, velocity pressure $q_h = 29.93$ psf. Components & cladding uplift ranges from $-32.3$ psf (Zone 1') to $-101.2$ psf (Zone 3 corner).
- **Seismic Load**: $S_{DS} = 0.44$, $S_{D1} = 0.24$, Site Class D, Seismic Design Category D, importance factor $I_e = 1.25$, response modification coefficient $R = 3.25$ (ordinary concentrically braced frames), overstrength factor $\Omega_0 = 2.0$. Effective seismic weight $W_{px} = 26.73$ psf (including 20% snow contribution per clause 7.2). Roof diaphragm design force $F_{px} = 195.4$ kip.
- **Lateral Analysis**: Lateral forces and frame stiffnesses comply strictly with LAT-2026-003. The diaphragm is analyzed as an **semi-rigid** assembly. Chord and collector forces remain within member and splice limits (perimeter chord splice capacity 38.0 kip, collector splice capacity 58.0 kip).

### 2. Key Verified Calculations & Zoning
- **Gravity & Deflection**: Unreduced roof live load $L_r = 20$ psf applied to the deck (tributary area $18 \text{ sq ft} \le 200 \text{ sq ft}$). Gravity strength and deflection ($\le L/240$) verified against Nordeck B-36 span tables (3-span continuous condition, $L = 6$ ft).
- **Snow Drifts**: Evaluated per EOR-DC-RD-01 Clause 5.4 and ASCE 7-22 Section 7.4:
  - `MEP-PH-1` (Face W): Peak surcharge $104.3$ psf, band width $18.8$ ft.
  - `SCR-N` (Face S): Peak surcharge $89.5$ psf, band width $32.3$ ft.
  - `PARAPET` (Face N): Peak surcharge $34.0$ psf, band width $12.3$ ft.
  - `RTU-1` (Face E): Peak surcharge $42.4$ psf, band width $7.6$ ft.
- **Zoning Strategy**: The roof is zoned into 4 distinct zones using 18-gage and 20-gage NORDECK B-36 steel deck:
  - **Z1-PERIM & Z3-OPENING** (Perimeter boundary and around framed roof openings `RO-1`, `RO-2`, `RO-3`): 18-gage deck with `36/7` support pattern and 3 sidelap connectors per span (`SCREW-10`), satisfying Clause 10.4 minimums.
  - **Z2-DRIFT** (Heavy equipment enclosure drift zone): 18-gage deck with `36/7` support pattern.
  - **Z4-INTERIOR** (General interior roof): 20-gage deck with `36/4` support pattern (`SCREW-10`, 2 per span).
  - Complies with constructability limits: 2 gages, 3 attachment patterns, 4 zones, 10 rectangles (all well within maximum caps). Material stock is fully available ex-stock within the 9-week procurement release allowance.

### 3. Deliverable Files Created (`output/submission.zip`)
1. `deck_design.xlsx`: Complete workbook containing `Zones`, `DesignBasis`, `Drifts`, `CalcSummary`, `Diaphragm`, and `BOM` sheets with exact required column headers and numerical values.
2. `roof_deck_plan.dxf`: CAD framing plan in project grid coordinates featuring closed zone polylines on layer `S-DECK-ZONE`, zone text labels on layer `S-DECK-TEXT`, framing on `S-FRAMING`, and openings on `S-OPENING`.
3. `constraint_register.xlsx`: High-precision compliance register (`Register` sheet) containing 30 verified governing code and standard requirements with exact document titles, clauses, and numerical values.
4. `design_basis.md`: Comprehensive engineering narrative detailing authority hierarchy, load derivation, diaphragm analysis, and zoning rationale.

### 4. MCP & Verification Actions
- Independent verification script (`/tmp/_pe_work/verify.py`) executed successfully against all extracted deliverable files on disk, confirming absolute file integrity, non-zero sizes, correct schema and formatting, and proving $G = 1$ across all governing hard constraints.